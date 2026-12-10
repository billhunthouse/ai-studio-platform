"""工具执行历史：落库、检索与敏感值掩码。"""
from __future__ import annotations

from typing import Any

from ..logic import now_label
from ..store import store
from . import registry
from .executor import mask

RECORDS = "dataToolRecords"


def _next_id() -> str:
    numbers = []
    for item in store.all(RECORDS):
        raw = str(item.get("id", ""))
        if raw.startswith("DTR-") and raw[4:].isdigit():
            numbers.append(int(raw[4:]))
    return f"DTR-{max(numbers) + 1 if numbers else 1}"


def _masked_value(spec, value: Any) -> Any:
    if not spec.sensitive:
        return value
    if isinstance(value, list):
        return [mask(item) for item in value]
    if isinstance(value, dict):
        return {key: (mask(item) if isinstance(item, (str, int)) else item) for key, item in value.items()}
    return mask(value)


def save(pid: str,
         tool_key: str,
         params: dict[str, Any],
         value: Any,
         tags: list[str] | None = None,
         created_by: str = "") -> dict[str, Any]:
    spec = registry.get(tool_key)
    record = {
        "id": _next_id(),
        "projectId": pid,
        "toolKey": tool_key,
        "toolName": spec.name if spec else tool_key,
        "category": spec.category if spec else "",
        # 入参里的密钥类字段不留原文
        "input": {k: (mask(v) if k in ("key", "password", "token") else v) for k, v in (params or {}).items()},
        "output": value,
        "tags": [str(tag)[:32] for tag in (tags or []) if str(tag).strip()][:10],
        "createdBy": created_by,
        "createdAt": now_label(),
    }
    store.put(RECORDS, record["id"], record)
    return record


def _public(record: dict[str, Any]) -> dict[str, Any]:
    spec = registry.get(record.get("toolKey", ""))
    view = dict(record)
    view["output"] = _masked_value(spec, record.get("output")) if spec else record.get("output")
    view["masked"] = bool(spec and spec.sensitive)
    return view


def list_records(pid: str, *, category: str = "", tool: str = "", tag: str = "", query: str = "",
                 limit: int = 100) -> list[dict[str, Any]]:
    items = list(reversed(store.all(RECORDS, pid)))
    result = []
    for item in items:
        if category and item.get("category") != category:
            continue
        if tool and item.get("toolKey") != tool:
            continue
        if tag and tag not in (item.get("tags") or []):
            continue
        if query:
            haystack = f"{item.get('toolName', '')} {item.get('toolKey', '')} {' '.join(item.get('tags') or [])}".lower()
            if query.lower() not in haystack:
                continue
        result.append(_public(item))
        if len(result) >= max(1, min(limit, 500)):
            break
    return result


def get_record(pid: str, record_id: str) -> dict[str, Any] | None:
    doc = store.get(RECORDS, record_id, pid)
    return doc


def remove(pid: str, record_id: str) -> bool:
    if not store.get(RECORDS, record_id, pid):
        return False
    store.delete(RECORDS, record_id)
    return True


def stats(pid: str) -> dict[str, Any]:
    items = store.all(RECORDS, pid)
    by_category: dict[str, int] = {}
    by_tool: dict[str, int] = {}
    for item in items:
        by_category[item.get("category", "")] = by_category.get(item.get("category", ""), 0) + 1
        by_tool[item.get("toolName", "")] = by_tool.get(item.get("toolName", ""), 0) + 1
    return {
        "total": len(items),
        "byCategory": by_category,
        "topTools": sorted(by_tool.items(), key=lambda pair: pair[1], reverse=True)[:10],
        "recent": [_public(item) for item in list(reversed(items))[:10]],
    }
