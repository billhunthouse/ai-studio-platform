"""工具执行：按参数声明校验、统一出参、批量生成与可读错误。

出参统一为 ``{"value": <任意 JSON 可序列化值>, "kind": ..., "download": ...}``：
- ``kind`` 让前端决定如何渲染（文本 / JSON 树 / 图片 / 列表）；
- ``download`` 仅在产物可下载时出现（二维码、条码、图片）。
"""
from __future__ import annotations

from typing import Any

from . import registry
from .registry import Param, ToolSpec

MAX_BATCH = 1000


class ToolError(Exception):
    """可读的工具执行错误（由路由转成 400/409）。"""


def _coerce(param: Param, raw: Any) -> Any:
    if raw is None or raw == "":
        if param.default is not None:
            return param.default
        if param.required:
            raise ToolError(f"缺少必填参数：{param.label}")
        return None
    if param.type == "int":
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ToolError(f"参数「{param.label}」应为整数") from None
    if param.type == "number":
        try:
            return float(raw)
        except (TypeError, ValueError):
            raise ToolError(f"参数「{param.label}」应为数字") from None
    if param.type == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("true", "1", "是", "yes"):
            return True
        if text in ("false", "0", "否", "no"):
            return False
        raise ToolError(f"参数「{param.label}」应为布尔值")
    if param.type in ("string", "text"):
        return str(raw)
    return raw


def build_kwargs(spec: ToolSpec, raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = raw or {}
    unknown = [name for name in raw if name not in {p.name for p in spec.params}]
    if unknown:
        raise ToolError(f"工具「{spec.name}」不支持参数：{'、'.join(unknown)}")
    kwargs: dict[str, Any] = {}
    for param in spec.params:
        value = _coerce(param, raw.get(param.name))
        if value is not None:
            kwargs[param.python_name] = value
    return kwargs


def _kind(value: Any) -> str:
    if isinstance(value, dict):
        if value.get("dataUrl"):
            return "image"
        return "json"
    if isinstance(value, list):
        return "list"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return "text"


def _download(value: Any) -> dict[str, str] | None:
    if isinstance(value, dict) and value.get("dataUrl"):
        return {
            "filename": str(value.get("filename") or "download.png"),
            "mime": str(value.get("mime") or "image/png"),
            "dataUrl": str(value["dataUrl"]),
        }
    return None


def execute(key: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = registry.get(key)
    if not spec:
        raise ToolError(f"工具不存在：{key}")
    ok, missing = registry.availability(spec)
    if not ok:
        raise ToolError(f"依赖未安装：{'、'.join(missing)}")
    kwargs = build_kwargs(spec, params)
    try:
        value = spec.fn(**kwargs)
    except ToolError:
        raise
    except Exception as exc:  # noqa: BLE001 —— 工具内部任何异常都转成可读错误
        raise ToolError(f"{spec.name}执行失败：{exc}") from exc
    return {"value": value, "kind": _kind(value), "download": _download(value)}


def batch(key: str, params: dict[str, Any] | None, count: int) -> list[Any]:
    try:
        count = int(count)
    except (TypeError, ValueError):
        raise ToolError("批量条数必须是整数") from None
    if count < 1 or count > MAX_BATCH:
        raise ToolError(f"单次最多生成 {MAX_BATCH} 条，最少 1 条")
    return [execute(key, params)["value"] for _ in range(count)]


def mask(value: Any) -> Any:
    """历史列表中的敏感值掩码：保留首尾，中间打星。"""
    text = str(value)
    if len(text) <= 6:
        return "*" * len(text)
    if len(text) <= 12:
        return text[:2] + "*" * (len(text) - 4) + text[-2:]
    return text[:3] + "*" * (len(text) - 7) + text[-4:]
