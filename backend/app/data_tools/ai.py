"""AI 造数：自然语言 / JSON 示例 / JSON Schema → 造数 DSL → 执行。

模型只产出 DSL，不直接产出数据：DSL 可重放、可编辑、可校验，也能注册成可复用函数。
工具名与参数名以注册表为准，模型自创的参数会在校验阶段被拦下。
"""
from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import HTTPException

from .. import llm
from ..logic import now_label
from ..store import store
from . import executor, registry

MAX_ROWS = 10000
MAX_DEPTH = 3
DSL_KINDS = ("tool", "enum", "template", "literal", "array")

SYSTEM = (
    "你是测试数据生成器。把用户的需求编译成一份 JSON 造数 DSL，只输出 JSON。\n"
    "DSL 结构：{\"version\":1,\"rootType\":\"array|object|scalar_array\",\"count\":行数,"
    "\"fields\":[{\"name\":字段名,\"kind\":\"tool|enum|template|literal|array\",...}],"
    "\"unique\":[需要唯一的字段名],\"note\":\"一句说明\"}\n"
    "字段 kind 说明：\n"
    "- tool：{\"kind\":\"tool\",\"tool\":\"工具key\",\"args\":{参数}}\n"
    "- enum：{\"kind\":\"enum\",\"values\":[...]} 从给定值里随机\n"
    "- template：{\"kind\":\"template\",\"value\":\"前缀-{index}\"}，{index} 会替换成行号\n"
    "- literal：{\"kind\":\"literal\",\"value\":固定值}\n"
    "- array：{\"kind\":\"array\",\"count\":n,\"of\":<另一个字段定义>}\n"
    "规则：只能使用下面清单里的 tool key 与其参数名，禁止自创；count 不超过 10000；"
    "嵌套 array 最多 3 层；不要输出解释文字。\n"
    "可用工具清单：\n"
)


def _tool_catalog_prompt() -> str:
    lines = []
    for spec in registry.all_tools():
        params = "、".join(f"{p.name}" + (f"(默认{p.default})" if p.default is not None else "")
                          for p in spec.params)
        lines.append(f"- {spec.key}（{spec.name}）：{spec.description}" + (f"；参数：{params}" if params else ""))
    return "\n".join(lines)


def _depth_of(field: dict[str, Any], depth: int = 1) -> int:
    if field.get("kind") != "array":
        return depth
    return _depth_of(field.get("of") or {}, depth + 1)


def validate_dsl(dsl: Any) -> list[str]:
    """返回错误列表；空列表表示通过。"""
    errors: list[str] = []
    if not isinstance(dsl, dict):
        return ["DSL 必须是 JSON 对象"]
    root = dsl.get("rootType", "array")
    if root not in ("array", "object", "scalar_array"):
        errors.append(f"rootType 不支持：{root}")
    count = dsl.get("count", 1)
    try:
        count = int(count)
    except (TypeError, ValueError):
        errors.append("count 必须是整数")
        count = 1
    if count < 1 or count > MAX_ROWS:
        errors.append(f"count 需在 1~{MAX_ROWS} 之间")
    fields = dsl.get("fields")
    if not isinstance(fields, list) or not fields:
        errors.append("fields 必须是非空数组")
        return errors
    names: set[str] = set()
    for index, field in enumerate(fields):
        prefix = f"第 {index + 1} 个字段"
        if not isinstance(field, dict):
            errors.append(f"{prefix}：必须是对象")
            continue
        name = str(field.get("name") or "").strip()
        if not name:
            errors.append(f"{prefix}：缺少 name")
        elif name in names:
            errors.append(f"{prefix}：字段名重复 {name}")
        else:
            names.add(name)
        kind = field.get("kind")
        if kind not in DSL_KINDS:
            errors.append(f"{prefix}：kind 不支持 {kind}")
            continue
        if kind == "tool":
            tool_key = field.get("tool")
            spec = registry.get(str(tool_key or ""))
            if not spec:
                errors.append(f"{prefix}：工具不存在 {tool_key}")
                continue
            allowed = {p.name for p in spec.params}
            for arg_name in (field.get("args") or {}):
                if arg_name not in allowed:
                    errors.append(f"{prefix}：工具 {tool_key} 不支持参数 {arg_name}")
        elif kind == "enum":
            if not isinstance(field.get("values"), list) or not field["values"]:
                errors.append(f"{prefix}：enum 需要非空 values")
        elif kind in ("template", "literal"):
            if "value" not in field:
                errors.append(f"{prefix}：{kind} 需要 value")
        elif kind == "array":
            if _depth_of(field) > MAX_DEPTH:
                errors.append(f"{prefix}：数组嵌套超过 {MAX_DEPTH} 层")
            nested = field.get("of")
            if not isinstance(nested, dict):
                errors.append(f"{prefix}：array 需要 of")
    for name in dsl.get("unique") or []:
        if name not in names:
            errors.append(f"unique 引用了不存在的字段：{name}")
    return errors


def _gen_field(field: dict[str, Any], index: int, variables: dict[str, Any]) -> Any:
    kind = field.get("kind")
    if kind == "literal":
        return field.get("value")
    if kind == "enum":
        import random

        return random.choice(field["values"])
    if kind == "template":
        return str(field.get("value", "")).replace("{index}", str(index))
    if kind == "tool":
        args = dict(field.get("args") or {})
        return executor.execute(field["tool"], args)["value"]
    if kind == "array":
        import random

        size = max(1, min(int(field.get("count", 3)), 100))
        return [_gen_field(field["of"], random.randint(0, 10**6), variables) for _ in range(size)]
    raise ValueError(f"不支持的字段类型：{kind}")


def execute_dsl(dsl: dict[str, Any], count: int | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    errors = validate_dsl(dsl)
    if errors:
        raise HTTPException(400, "；".join(errors[:5]))
    fields = dsl["fields"]
    columns = [field["name"] for field in fields]
    total = int(count if count is not None else dsl.get("count", 1))
    total = max(1, min(total, MAX_ROWS))
    unique_fields = set(dsl.get("unique") or [])
    seen: dict[str, set[Any]] = {name: set() for name in unique_fields}
    rows: list[dict[str, Any]] = []
    for index in range(total):
        row: dict[str, Any] = {}
        for field in fields:
            name = field["name"]
            attempts = 0
            while True:
                value = _gen_field(field, index + 1, {})
                attempts += 1
                if name not in unique_fields or value not in seen[name] or attempts >= 50:
                    break
            if name in unique_fields:
                seen[name].add(value)
            row[name] = value
        rows.append(row)
    return rows, columns


def compile_dsl(pid: str, source_type: str, content: str, base_dsl: dict[str, Any] | None = None) -> dict[str, Any]:
    """调用模型把需求编译成 DSL；校验失败回传错误重试，最多 3 次请求。"""
    if source_type not in ("text", "json_example", "json_schema"):
        raise HTTPException(400, f"不支持的输入类型：{source_type}")
    base = f"\n已有 DSL（在此基础上增量修改）：\n{json.dumps(base_dsl, ensure_ascii=False)}\n" if base_dsl else ""
    user = f"输入类型：{source_type}\n需求：\n{content}\n{base}"
    last_error = ""
    for attempt in range(3):
        try:
            dsl = llm.chat_json(SYSTEM + _tool_catalog_prompt(), user + (
                f"\n上一版 DSL 校验失败，请修正后重新输出：{last_error}" if last_error else ""))
        except llm.LLMUnavailable as exc:
            raise HTTPException(400, str(exc)) from exc
        except llm.LLMError as exc:
            last_error = f"模型输出不是合法 JSON：{exc}"
            continue
        errors = validate_dsl(dsl)
        if not errors:
            dsl.setdefault("version", 1)
            return {"dsl": dsl, "attempts": attempt + 1, "log": []}
        last_error = "；".join(errors[:5])
    raise HTTPException(400, f"DSL 编译失败（已重试）：{last_error}")


def save_as_dataset(pid: str, rows: list[dict[str, Any]], columns: list[str], name: str) -> dict[str, Any]:
    """写入数据工厂的 dataSets 集合，可直接被接口用例按 ${列名} 引用。"""
    doc = {
        "id": _next_dataset_id(),
        "projectId": pid,
        "kind": "dataset",
        "name": name or "AI 造数数据集",
        "grade": "factory",
        "templateId": "",
        "runId": "",
        "taskId": "",
        "rowCount": len(rows),
        "columns": columns,
        "rows": rows,
        "createdAt": now_label(),
        "ttlAt": "",
        "source": "ai",
    }
    store.put("dataSets", doc["id"], doc)
    return doc


def save_as_perf_dataset(pid: str, rows: list[dict[str, Any]], columns: list[str],
                         name: str) -> dict[str, Any]:
    """写入性能测试的 perfDatasets，可被压测场景绑定为 CSV 数据集。"""
    numbers = []
    for item in store.all("perfDatasets"):
        raw = str(item.get("id", ""))
        if raw.startswith("PFD-") and raw[4:].isdigit():
            numbers.append(int(raw[4:]))
    doc = {
        "id": f"PFD-{max(numbers) + 1 if numbers else 1}",
        "projectId": pid,
        "name": name or "AI 造数数据集",
        "fileName": "", "delimiter": ",", "hasHeader": True,
        "columns": columns,
        "rowCount": len(rows),
        "rows": rows,
        "createdAt": now_label(),
        "source": "ai",
    }
    store.put("perfDatasets", doc["id"], doc)
    return doc


def _next_dataset_id() -> str:
    numbers = []
    for item in store.all("dataSets"):
        raw = str(item.get("id", ""))
        if raw.startswith("DS-") and raw[3:].isdigit():
            numbers.append(int(raw[3:]))
    return f"DS-{max(numbers) + 1 if numbers else 1}"


def export_csv(rows: list[dict[str, Any]], columns: list[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    return buffer.getvalue()
