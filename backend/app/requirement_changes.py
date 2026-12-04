"""需求变更轻量记录（E3）：需求字段变更时留痕，为变更影响引擎留扩展口。

决策（已确认）：先轻量记录，不自动触发完整雷达。
- 落 store 集合 requirement_changes（不建新表），每条记录 变更字段 before/after 摘要；
- 雷达报告附带「近期需求变更」块（只读上下文），后续可扩展为触发源：
  需求文本变更 → 语义 diff → 关联功能点/接口 → 回归建议。
"""
from __future__ import annotations

import uuid
from typing import Any

from .logic import now_label
from .store import store

COLLECTION = "requirement_changes"

# 跟踪的字段（与 update_requirement 的可变字段对齐）
TRACKED_FIELDS = ("title", "priority", "status", "owner_name", "description")


def record(pid: str, requirement_id: str, before: dict[str, Any],
           after: dict[str, Any], actor: str = "") -> dict[str, Any] | None:
    """比对 before/after，有实质变化才记录；返回记录（无变化返回 None）。"""
    diff: dict[str, dict[str, str]] = {}
    for f in TRACKED_FIELDS:
        old, new = str(before.get(f) or ""), str(after.get(f) or "")
        if old != new:
            # 长文本只留摘要，全文在需求本体可查
            clip = lambda s: s if len(s) <= 120 else s[:117] + "…"  # noqa: E731
            diff[f] = {"before": clip(old), "after": clip(new)}
    if not diff:
        return None
    entry = {
        "id": f"RC-{uuid.uuid4().hex[:10]}",
        "projectId": pid,
        "requirementId": requirement_id,
        "fields": diff,
        "at": now_label(),
        "by": actor,
        "source": "manual_edit",
    }
    store.put(COLLECTION, entry["id"], entry)
    return entry


def list_changes(pid: str, requirement_id: str = "", limit: int = 20) -> list[dict[str, Any]]:
    items = [c for c in store.all(COLLECTION, pid)
             if not requirement_id or c.get("requirementId") == requirement_id]
    items.sort(key=lambda x: x.get("at", ""), reverse=True)
    return items[:limit]
