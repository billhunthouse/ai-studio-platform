"""需求评审专属只读工具集。

为「需求评审 Agent」在 ReAct 自主循环中提供**只读**上下文工具，
让评审不再只看需求正文本身，而是能按需查阅：
- 项目知识库/文档（查背景、术语、上游约定）；
- 已有需求列表（查相关需求、避免遗漏或重复）；
- 关联用例（查该需求是否已有测试覆盖、验收口径）。

安全边界：本模块**只暴露只读查询**，不含任何写操作（不建缺陷、不改需求、不改用例），
写操作一律不进入自主循环，避免 Agent 在无人确认的情况下改动数据。

工具 handler 统一签名为 (args: dict) -> Any，返回可 JSON 序列化的结构，
供 react_runtime.ToolRegistry 使用。
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from . import kb
from .db import SessionLocal
from .models import Requirement
from .react_runtime import ToolRegistry
from .store import store


def _str(args: dict[str, Any], key: str, default: str = "") -> str:
    value = args.get(key, default)
    return str(value).strip() if value is not None else default


def _int(args: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(args.get(key, default))
    except (TypeError, ValueError):
        value = default
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------

def _search_kb(pid: str) -> Any:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        query = _str(args, "query")
        if not query:
            return {"error": "缺少 query"}
        top_k = _int(args, "topK", 5, 1, 20)
        hits = kb.search(pid, query, top_k=top_k)
        return {"query": query, "total": len(hits), "items": hits}
    return handler


def _list_requirements(pid: str) -> Any:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        keyword = _str(args, "keyword")
        limit = _int(args, "limit", 20, 1, 100)
        with SessionLocal() as db:
            rows = db.scalars(
                select(Requirement)
                .where(Requirement.project_id == pid)
                .order_by(Requirement.id)
            ).all()
            items = []
            for r in rows:
                if keyword and keyword not in (r.title or "") and keyword not in (r.description or ""):
                    continue
                items.append({
                    "id": r.id,
                    "title": r.title,
                    "priority": r.priority,
                    "status": r.status,
                    "kind": r.kind,
                    "description": (r.description or "")[:300],
                })
                if len(items) >= limit:
                    break
        return {"total": len(items), "items": items}
    return handler


def _get_requirement_detail(pid: str) -> Any:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        rid = _str(args, "requirementId")
        if not rid:
            return {"error": "缺少 requirementId"}
        with SessionLocal() as db:
            r = db.get(Requirement, (rid,))
            if not r or r.project_id != pid:
                return {"error": "需求不存在"}
            return {
                "id": r.id,
                "title": r.title,
                "priority": r.priority,
                "status": r.status,
                "description": r.description or "",
                "points": r.points or [],
                "docName": r.doc_name or "",
            }
    return handler


def _list_related_cases(pid: str) -> Any:
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        rid = _str(args, "requirementId")
        limit = _int(args, "limit", 20, 1, 100)
        cases = [
            c for c in store.all("testCases", pid)
            if not c.get("archived") and (not rid or c.get("requirementId") == rid)
        ]
        items = []
        for c in cases[:limit]:
            items.append({
                "id": c.get("id"),
                "title": c.get("title"),
                "type": c.get("type"),
                "priority": c.get("priority"),
                "status": c.get("status"),
            })
        return {"total": len(cases), "items": items}
    return handler


def _list_defects(pid: str) -> Any:
    """查与需求相关的缺陷（只读，帮助评审判断风险点）。"""
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        rid = _str(args, "requirementId")
        limit = _int(args, "limit", 20, 1, 100)
        from . import defect_service
        items = defect_service.query(pid, requirement_id=rid or None)
        brief = []
        for d in items[:limit]:
            brief.append({
                "id": d.get("id"),
                "title": d.get("title"),
                "severity": d.get("severity"),
                "status": d.get("status"),
            })
        return {"total": len(items), "items": brief}
    return handler


def build_review_tools(pid: str) -> ToolRegistry:
    """构造需求评审 Agent 可用的只读工具注册表（按需选择）。"""
    registry = ToolRegistry()
    registry.register(
        "search_kb",
        "搜索项目知识库/文档，获取需求背景、业务术语、上游约定等上下文（只读）",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或问题"},
                "topK": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
        },
        _search_kb(pid),
    )
    registry.register(
        "list_requirements",
        "列出项目已有需求（可按关键词过滤），用于查相关需求、避免遗漏或重复（只读）",
        {
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "标题/描述关键词过滤，留空返回全部"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": [],
        },
        _list_requirements(pid),
    )
    registry.register(
        "get_requirement_detail",
        "查看某条需求的完整详情（标题/描述/验收点/来源文档）（只读）",
        {
            "type": "object",
            "properties": {
                "requirementId": {"type": "string", "description": "需求 id"},
            },
            "required": ["requirementId"],
        },
        _get_requirement_detail(pid),
    )
    registry.register(
        "list_related_cases",
        "列出某需求关联的测试用例，判断是否已有覆盖与验收口径（只读）",
        {
            "type": "object",
            "properties": {
                "requirementId": {"type": "string", "description": "需求 id，留空返回全部未归档用例"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": [],
        },
        _list_related_cases(pid),
    )
    registry.register(
        "list_related_defects",
        "列出某需求关联的缺陷，帮助评审识别风险点（只读）",
        {
            "type": "object",
            "properties": {
                "requirementId": {"type": "string", "description": "需求 id，留空返回全部缺陷"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": [],
        },
        _list_defects(pid),
    )
    return registry
