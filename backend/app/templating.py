"""模板变量工具（地基三）：JSONPath 取值与 ${var} 替换，供造数模板 / 参数化数据集共用。"""
from __future__ import annotations

import json
import re
from typing import Any

VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][\w]*)\}")


def json_path(body: str, path: str) -> Any:
    """从 JSON 文本按 $.a.b.0.c 取值（与 testing.json_value 同口径）。"""
    current: Any = json.loads(body)
    for part in path.removeprefix("$.").split("."):
        if not part:
            continue
        current = current[int(part)] if isinstance(current, list) else current[part]
    return current


def substitute(value: Any, variables: dict[str, Any]) -> Any:
    """递归替换字符串中的 ${var}。整串为单个引用时保留原值类型。"""
    if isinstance(value, str):
        whole = VAR_PATTERN.fullmatch(value.strip())
        if whole:
            return variables.get(whole.group(1), value)
        return VAR_PATTERN.sub(lambda m: str(variables.get(m.group(1), m.group(0))), value)
    if isinstance(value, dict):
        return {k: substitute(v, variables) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(item, variables) for item in value]
    return value