"""变量表达式解析：``${函数名(参数)}`` 与 ``${变量}``。

与既有 ``templating.substitute`` 的关系：
- ``${变量}``（无括号）沿用旧语义：从传入的变量表里取值，取不到原样保留；
- ``${函数名(参数)}`` 是本模块新增语义：调用工具箱里的函数，未知函数或参数不合法直接报错。

解析顺序固定为先 ``${}`` 后 ``{{}}``：前者是函数求值/变量替换，后者是环境变量替换。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from . import registry
from .executor import ToolError, execute

ENV_RE = re.compile(r"\{\{\s*([A-Za-z_][\w]*)\s*\}\}")


class VariableError(Exception):
    """表达式解析或求值失败；message 带位置信息，便于用户定位。"""


@dataclass(frozen=True)
class Arg:
    kind: str          # literal | expr | var
    value: Any
    name: str = ""     # 关键字参数名（name=value 形式）


@dataclass(frozen=True)
class Compiled:
    inner: str
    kind: str          # var | call
    name: str
    args: tuple[Arg, ...] = ()


_COMPILE_CACHE: dict[str, Compiled] = {}
COMPILE_STATS = {"compiles": 0}
MAX_DEPTH = 5


def _scan(text: str) -> list[tuple[int, int, str]]:
    """扫描出所有 ``${...}``，支持嵌套表达式（按花括号配对）。"""
    found: list[tuple[int, int, str]] = []
    index = 0
    while True:
        start = text.find("${", index)
        if start == -1:
            break
        depth = 0
        cursor = start + 1  # 指向 '{'
        while cursor < len(text):
            char = text[cursor]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    found.append((start, cursor + 1, text[start + 2:cursor]))
                    index = cursor + 1
                    break
            cursor += 1
        else:
            raise VariableError(f"第 {start + 1} 个字符起的 ${{ 没有闭合")
    return found


def _split_args(raw: str) -> list[str]:
    args: list[str] = []
    depth = 0
    current: list[str] = []
    quote = ""
    for char in raw:
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
            continue
        if char in "\"'":
            quote = char
            current.append(char)
        elif char == "(":
            depth += 1
            current.append(char)
        elif char == ")":
            depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if quote:
        raise VariableError("参数里的引号没有闭合")
    tail = "".join(current).strip()
    if tail or args:
        args.append(tail)
    return args


def _parse_arg(raw: str) -> Arg:
    token = raw.strip()
    if not token:
        return Arg("literal", "")
    # name=value 关键字参数（等号左侧必须是标识符，避免把 "a=b" 这类字面量误判）
    match = re.match(r"^([A-Za-z_][\w]*)\s*=\s*(.+)$", token, re.S)
    if match and not token.startswith(("${", "'", '"')):
        inner = _parse_arg(match.group(2))
        return Arg(inner.kind, inner.value, match.group(1))
    if token.startswith("${") and token.endswith("}"):
        return Arg("expr", token)
    if (token.startswith('"') and token.endswith('"')) or (token.startswith("'") and token.endswith("'")):
        return Arg("literal", token[1:-1])
    low = token.lower()
    if low in ("true", "false"):
        return Arg("literal", low == "true")
    try:
        return Arg("literal", int(token))
    except ValueError:
        pass
    try:
        return Arg("literal", float(token))
    except ValueError:
        pass
    # 未加引号的裸词按变量名处理，取不到再报错（避免把拼写错误当字面量静默放过）
    return Arg("var", token)


def compile_expr(inner: str) -> Compiled:
    cached = _COMPILE_CACHE.get(inner)
    if cached is not None:
        return cached
    COMPILE_STATS["compiles"] += 1
    text = inner.strip()
    result: Compiled
    if "(" in text and text.endswith(")"):
        head, raw_args = text.split("(", 1)
        name = head.strip()
        if not re.fullmatch(r"[A-Za-z_][\w]*", name):
            raise VariableError(f"函数名不合法：{name or '（空）'}")
        result = Compiled(inner=text, kind="call", name=name,
                          args=tuple(_parse_arg(arg) for arg in _split_args(raw_args[:-1])))
    else:
        if not re.fullmatch(r"[A-Za-z_][\w]*", text):
            raise VariableError(f"表达式不合法：${{{inner}}}")
        result = Compiled(inner=text, kind="var", name=text)
    _COMPILE_CACHE[inner] = result
    return result


def _eval_arg(arg: Arg, variables: dict[str, Any], depth: int, project_id: str | None) -> Any:
    if arg.kind == "literal":
        return arg.value
    if arg.kind == "var":
        if arg.value in variables:
            return variables[arg.value]
        raise VariableError(f"未定义的变量：${{{arg.value}}}（作为参数时请加引号表示字面量）")
    return _eval_text(str(arg.value), variables, depth + 1, project_id)


def _eval_text(text: str, variables: dict[str, Any], depth: int, project_id: str | None = None) -> str:
    if depth > MAX_DEPTH:
        raise VariableError("变量表达式嵌套过深")
    out: list[str] = []
    cursor = 0
    for start, end, inner in _scan(text):
        out.append(text[cursor:start])
        compiled = compile_expr(inner)
        if compiled.kind == "var":
            key = compiled.name
            out.append(str(variables[key]) if key in variables else text[start:end])
        else:
            spec = registry.get(compiled.name)
            if not spec:
                value = _eval_custom(compiled, variables, depth, project_id)
                out.append(str(value))
                cursor = end
                continue
            if not spec.supports_variable:
                raise VariableError(f"函数不支持在变量中使用：{compiled.name}")
            names = {param.name for param in spec.params}
            by_name = {param.name: param for param in spec.params}
            kwargs: dict[str, Any] = {}
            positional: list[Arg] = []
            for arg in compiled.args:
                if arg.name:
                    if arg.name not in names:
                        raise VariableError(f"函数 {compiled.name} 不支持参数：{arg.name}")
                    kwargs[arg.name] = _eval_arg(arg, variables, depth, project_id)
                else:
                    positional.append(arg)
            slot = 0
            for param in spec.params:
                if param.name in kwargs:
                    continue
                if slot < len(positional):
                    kwargs[param.name] = _eval_arg(positional[slot], variables, depth, project_id)
                    slot += 1
            if slot < len(positional):
                raise VariableError(f"函数 {compiled.name} 参数过多：最多 {len(spec.params)} 个")
            try:
                value = execute(compiled.name, kwargs)["value"]
            except ToolError as exc:
                raise VariableError(f"{compiled.name} 求值失败：{exc}") from exc
            out.append(str(value))
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


def _eval_custom(compiled: Compiled, variables: dict[str, Any], depth: int,
                 project_id: str | None) -> Any:
    from . import custom_functions

    if not project_id:
        raise VariableError(f"函数不存在：{compiled.name}")
    caller = custom_functions.lookup(project_id, compiled.name)
    if not caller:
        raise VariableError(f"函数不存在：{compiled.name}")
    names = getattr(caller, "_param_names", [])
    kwargs: dict[str, Any] = {}
    positional: list[Arg] = []
    for arg in compiled.args:
        if arg.name:
            if arg.name not in names:
                raise VariableError(f"函数 {compiled.name} 不支持参数：{arg.name}")
            kwargs[arg.name] = _eval_arg(arg, variables, depth, project_id)
        else:
            positional.append(arg)
    slot = 0
    for name in names:
        if name in kwargs:
            continue
        if slot < len(positional):
            kwargs[name] = _eval_arg(positional[slot], variables, depth, project_id)
            slot += 1
    return caller(**kwargs)


def resolve(text: str, variables: dict[str, Any] | None = None, project_id: str | None = None) -> str:
    """解析文本中的 ``${}`` 与 ``{{}}``；变量表用于 ``${变量}`` 与 ``{{变量}}``。"""
    variables = variables or {}
    result = _eval_text(text, variables, 0, project_id) if "${" in text else text
    if "{{" in result:
        result = ENV_RE.sub(lambda m: str(variables.get(m.group(1), m.group(0))), result)
    return result


def resolve_deep(value: Any, variables: dict[str, Any] | None = None,
                 project_id: str | None = None) -> Any:
    """递归解析 dict/list 里的字符串值（造数模板、请求体等场景）。"""
    if isinstance(value, str):
        return resolve(value, variables, project_id)
    if isinstance(value, dict):
        return {key: resolve_deep(item, variables, project_id) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve_deep(item, variables, project_id) for item in value]
    return value


def precheck(text: str) -> str | None:
    """语法预校验：返回错误信息或 None（前端提示用，不求值）。"""
    try:
        for _, _, inner in _scan(text):
            compile_expr(inner)
    except VariableError as exc:
        return str(exc)
    return None
