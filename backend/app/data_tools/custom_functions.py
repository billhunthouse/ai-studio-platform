"""自定义变量函数：用户写 Python 片段，经 AST 白名单校验后以 ``${函数名(参数)}`` 调用。

安全边界（与 change design.md 一致）：这里是 **AST + 导入白名单 + 执行时限**，
不是 OS 级沙箱。禁止文件/网络/进程/动态导入，但仍应视为内部功能，不要粘贴来源不明的代码。
"""
from __future__ import annotations

import ast
import sys
import time
from typing import Any

from fastapi import HTTPException

from ..logic import now_label
from ..store import store

FUNCTIONS = "dataVariableFunctions"

ALLOWED_MODULES = {"re", "json", "random", "hashlib", "base64", "string", "uuid", "math", "datetime", "time"}
FORBIDDEN_CALLS = {
    "open", "eval", "exec", "compile", "__import__", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "memoryview",
    "system", "popen", "spawn", "fork", "kill",
}
MAX_SECONDS = 2.0
MAX_OUTPUT = 8000


def _next_id() -> str:
    numbers = []
    for item in store.all(FUNCTIONS):
        raw = str(item.get("id", ""))
        if raw.startswith("DVF-") and raw[4:].isdigit():
            numbers.append(int(raw[4:]))
    return f"DVF-{max(numbers) + 1 if numbers else 1}"


def validate_source(source: str, params: list[str]) -> str | None:
    """返回错误信息；通过时返回 None。"""
    if not source.strip():
        return "函数实现不能为空"
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return f"语法错误：第 {exc.lineno} 行 {exc.msg}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [alias.name.split(".")[0] for alias in node.names] if isinstance(node, ast.Import) \
                else [(node.module or "").split(".")[0]]
            bad = [m for m in modules if m not in ALLOWED_MODULES]
            if bad:
                return f"第 {node.lineno} 行：不允许导入模块 {'、'.join(bad)}"
        if isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if name in FORBIDDEN_CALLS:
                return f"第 {node.lineno} 行：不允许调用 {name}"
        if isinstance(node, ast.Attribute) and "__" in node.attr:
            return f"第 {node.lineno} 行：不允许访问 {node.attr}"
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            return f"第 {node.lineno} 行：不允许使用 {node.id}"
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            return f"第 {node.lineno} 行：不允许使用 {type(node).__name__}"
    if not any(isinstance(node, ast.Return) for node in ast.walk(tree)):
        return "函数实现需要用 return 返回结果"
    if len(params) > 8:
        return "参数最多 8 个"
    return None


def _build_callable(source: str, params: list[str]):
    """把脚本包装成带参数的函数；参数不足时给默认空串。"""
    arg_list = ", ".join(f"{name}=None" for name in params)
    wrapped = f"def __custom({arg_list}):\n" + "\n".join(
        "    " + line for line in source.splitlines()
    ) + "\n"
    scope: dict[str, Any] = {}
    exec(compile(wrapped, "<custom-function>", "exec"), scope)  # noqa: S102 —— 已做 AST 白名单校验
    return scope["__custom"]


def _run_with_deadline(fn, kwargs: dict[str, Any]) -> Any:
    """用 trace 钩子限制执行时长与行数，避免死循环拖垮服务。"""
    deadline = time.monotonic() + MAX_SECONDS
    steps = {"count": 0}

    def tracer(frame, event, arg):  # noqa: ANN001
        if event == "line":
            steps["count"] += 1
            if steps["count"] > 200000 or time.monotonic() > deadline:
                raise TimeoutError("执行超时")
        return tracer

    sys.settrace(tracer)
    try:
        return fn(**kwargs)
    finally:
        sys.settrace(None)


def _call(spec: dict[str, Any], args: dict[str, Any]) -> Any:
    # DSL 支撑的函数：直接执行造数 DSL，不经过代码沙箱
    if spec.get("dsl"):
        from .ai import execute_dsl

        rows, _columns = execute_dsl(spec["dsl"], count=1)
        row = rows[0] if rows else {}
        return row if isinstance(row, dict) else row
    names = [param.get("name") for param in spec.get("params") or [] if param.get("name")]
    kwargs = {name: args.get(name) for name in names}
    fn = _build_callable(spec.get("script", ""), names)
    value = _run_with_deadline(fn, kwargs)
    text = str(value)
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + "…（已截断）"


def list_functions(pid: str) -> list[dict[str, Any]]:
    return list(reversed(store.all(FUNCTIONS, pid)))


def _must(pid: str, function_id: str) -> dict[str, Any]:
    doc = store.get(FUNCTIONS, function_id, pid)
    if not doc:
        raise HTTPException(404, "自定义函数不存在")
    return doc


def _normalize(body: dict[str, Any], pid: str, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    name = str(body.get("name") or (existing or {}).get("name") or "").strip()
    if not name.isidentifier():
        raise HTTPException(400, "函数名必须是合法标识符（字母、数字、下划线，不能以数字开头）")
    params = body.get("params") if "params" in body else (existing or {}).get("params") or []
    clean_params = []
    for param in params:
        if isinstance(param, str):
            param = {"name": param}
        param_name = str(param.get("name") or "").strip()
        if not param_name.isidentifier():
            raise HTTPException(400, f"参数名不合法：{param_name or '（空）'}")
        clean_params.append({
            "name": param_name,
            "label": str(param.get("label") or param_name)[:40],
            "example": str(param.get("example") or "")[:100],
            "description": str(param.get("description") or "")[:200],
        })
    source = str(body.get("script") if "script" in body else (existing or {}).get("script") or "")
    error = validate_source(source, [p["name"] for p in clean_params])
    if error:
        raise HTTPException(400, error)
    # 冲突检查：不能与内置工具重名（内置优先，避免覆盖平台能力）
    from . import registry

    if registry.get(name):
        raise HTTPException(409, f"函数名与内置工具重名：{name}")
    for other in store.all(FUNCTIONS, pid):
        if other.get("name") == name and (not existing or other["id"] != existing.get("id")):
            raise HTTPException(409, f"同名函数已存在：{name}")
    doc = {
        "id": (existing or {}).get("id") or _next_id(),
        "projectId": pid,
        "name": name,
        "category": str(body.get("category") or (existing or {}).get("category") or "自定义")[:20],
        "description": str(body.get("description") or (existing or {}).get("description") or "")[:300],
        "params": clean_params,
        "script": source,
        "enabled": bool(body.get("enabled", (existing or {}).get("enabled", True))),
        "createdBy": (existing or {}).get("createdBy") or str(body.get("createdBy") or ""),
        "createdAt": (existing or {}).get("createdAt") or now_label(),
        "updatedAt": now_label(),
    }
    return doc


def create(pid: str, body: dict[str, Any]) -> dict[str, Any]:
    doc = _normalize(body, pid)
    # 保存前试运行一次：参数用 example 或空串
    try:
        _call(doc, {p["name"]: (p["example"] or "") for p in doc["params"]})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"试运行失败：{exc}") from exc
    store.put(FUNCTIONS, doc["id"], doc)
    return doc


def update(pid: str, function_id: str, body: dict[str, Any]) -> dict[str, Any]:
    existing = _must(pid, function_id)
    doc = _normalize(body, pid, existing)
    if "script" in body or "params" in body:
        try:
            _call(doc, {p["name"]: (p["example"] or "") for p in doc["params"]})
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, f"试运行失败：{exc}") from exc
    store.put(FUNCTIONS, doc["id"], doc)
    return doc


def toggle(pid: str, function_id: str, enabled: bool) -> dict[str, Any]:
    doc = _must(pid, function_id)
    doc["enabled"] = bool(enabled)
    doc["updatedAt"] = now_label()
    store.put(FUNCTIONS, doc["id"], doc)
    return doc


def remove(pid: str, function_id: str) -> None:
    _must(pid, function_id)
    store.delete(FUNCTIONS, function_id)


def debug(pid: str, function_id: str, args: dict[str, Any]) -> dict[str, Any]:
    doc = _must(pid, function_id)
    started = time.monotonic()
    try:
        value = _call(doc, args)
        return {"ok": True, "value": value, "elapsedMs": int((time.monotonic() - started) * 1000)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "elapsedMs": int((time.monotonic() - started) * 1000)}


def create_from_dsl(pid: str, name: str, dsl: dict[str, Any], description: str = "") -> dict[str, Any]:
    """把 AI 造数 DSL 注册成可复用函数（``${函数名()}`` 返回一行数据）。"""
    from . import registry
    from .ai import validate_dsl

    name = str(name or "").strip()
    if not name.isidentifier():
        raise HTTPException(400, "函数名必须是合法标识符")
    if registry.get(name):
        raise HTTPException(409, f"函数名与内置工具重名：{name}")
    if any(item.get("name") == name for item in store.all(FUNCTIONS, pid)):
        raise HTTPException(409, f"同名函数已存在：{name}")
    errors = validate_dsl(dsl)
    if errors:
        raise HTTPException(400, "；".join(errors[:5]))
    doc = {
        "id": _next_id(),
        "projectId": pid,
        "name": name,
        "category": "AI 造数",
        "description": description or "由 AI 造数 DSL 生成",
        "params": [],
        "script": "",
        "dsl": dsl,
        "enabled": True,
        "createdBy": "",
        "createdAt": now_label(),
        "updatedAt": now_label(),
    }
    # 试运行一次，确认 DSL 能产出数据
    try:
        _call(doc, {})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"试运行失败：{exc}") from exc
    store.put(FUNCTIONS, doc["id"], doc)
    return doc


def lookup(pid: str, name: str):
    """供变量解析器使用：返回可调用对象或 None。"""
    for item in store.all(FUNCTIONS, pid):
        if item.get("name") == name and item.get("enabled", True):
            names = [p["name"] for p in item.get("params") or []]

            def caller(**kwargs):
                return _call(item, kwargs)

            caller.__name__ = name
            caller._param_names = names  # type: ignore[attr-defined]
            return caller
    return None
