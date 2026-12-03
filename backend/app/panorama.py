"""全景追踪矩阵组装（需求字段列 · 全景矩阵页）。

从一条需求出发，把分散在多处的能力拼成一棵树：

    需求 → 功能点/业务规则（PRD doc）→ 页面 → 接口（契约字段）→ 代码 → 数据表（字段）
                                                      ↘ 用例（三通道聚合）

设计边界：
- 功能点/业务规则不是 trace 实体，从 requirement_prd 的 doc.sections 取，不动图模型；
- 字段只做展示（trace_apis 契约 params/bodyFields、trace_tables.columns），不建字段级关系；
- 用例不在 trace_relations 图里，按三通道聚合：relatedApi 字符串、codeLinks 方法级、requirementId 兜底；
- 树遍历只用 confirmed 关系，≤5 跳，重复实体标 ref 不再展开，防环防爆。
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .impact import api_key, related_key
from .models import Requirement
from .store import store
from .trace_models import TraceApi, TraceCodeArtifact, TracePage, TraceRelation, TraceTable

MAX_HOPS = 5

MODELS: dict[str, Any] = {
    "requirement": Requirement,
    "page": TracePage,
    "api": TraceApi,
    "code_artifact": TraceCodeArtifact,
    "table": TraceTable,
}

# 与 routers/trace.py 的 _entity_name/_entity_subtitle 保持同一口径
def _name(etype: str, obj: Any) -> str:
    for attr in ("title", "name", "entry_point", "summary", "path"):
        v = getattr(obj, attr, None)
        if v:
            return str(v)
    return getattr(obj, "id", "")


def _subtitle(etype: str, obj: Any) -> str:
    if obj is None:
        return ""
    if etype == "api":
        return f"{obj.method} {obj.path}"
    if etype == "table":
        return f"{obj.database_name}.{obj.schema_name}.{obj.name}"
    if etype == "code_artifact":
        return obj.file_path or ""
    if etype == "page":
        return obj.feature_domain or ""
    if etype == "requirement":
        return f"{obj.priority} · {obj.status}"
    return ""


def _load_prd(db: Session, pid: str, rid: str) -> dict[str, Any]:
    row = db.execute(
        text("SELECT doc FROM requirement_prd WHERE requirement_id=:rid AND project_id=:pid"),
        {"rid": rid, "pid": pid},
    ).fetchone()
    return (row[0] if row else None) or {}


def _case_brief(case: dict[str, Any], via: str) -> dict[str, Any]:
    return {
        "id": case.get("id"), "title": case.get("title", ""),
        "priority": case.get("priority", ""), "status": case.get("status", ""),
        "via": via,
    }


def _collect_cases(db: Session, pid: str, rid: str) -> tuple[dict[str, list[dict]], list[dict]]:
    """用例三通道聚合。返回 (api_id -> cases, 挂在需求根上的 cases)。"""
    api_rows = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    key_to_api = {api_key(r.method, r.path): r.id for r in api_rows}
    entry_to_api = {
        a.entry_point: a.api_id
        for a in db.scalars(select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all()
        if a.entry_point and a.api_id
    }

    api_cases: dict[str, list[dict[str, Any]]] = {}
    root_cases: list[dict[str, Any]] = []
    for case in store.all("testCases", pid):
        if case.get("archived"):
            continue
        hit_api = False
        key = related_key(str(case.get("relatedApi") or ""))
        if key and key in key_to_api:
            api_cases.setdefault(key_to_api[key], []).append(_case_brief(case, "接口关联"))
            hit_api = True
        for link in case.get("codeLinks") or []:
            api_id = entry_to_api.get(link.get("methodId") or "")
            if api_id:
                api_cases.setdefault(api_id, []).append(_case_brief(case, "代码关联"))
                hit_api = True
        if not hit_api and case.get("requirementId") == rid:
            root_cases.append(_case_brief(case, "需求关联"))
    # 同接口下同用例多通道命中时去重（保留先到的通道标注）
    for api_id, items in api_cases.items():
        seen: set[str] = set()
        api_cases[api_id] = [c for c in items if not (c["id"] in seen or seen.add(c["id"]))]
    return api_cases, root_cases


def build(db: Session, pid: str, requirement_id: str) -> dict[str, Any]:
    req = db.get(Requirement, requirement_id)
    if not req or req.project_id != pid:
        raise HTTPException(404, "需求不存在")

    prd = _load_prd(db, pid, requirement_id)
    sections = prd.get("sections") or {}

    # confirmed 关系邻接表（保留关系类型，树边上要用）
    rels = db.scalars(select(TraceRelation).where(
        TraceRelation.project_id == pid, TraceRelation.status == "confirmed")).all()
    adj: dict[tuple[str, str], list[tuple[str, str, str]]] = {}
    for rel in rels:
        adj.setdefault((rel.src_type, rel.src_id), []).append((rel.dst_type, rel.dst_id, rel.rel_type))

    models = MODELS
    api_cases, root_cases = _collect_cases(db, pid, requirement_id)

    stats = {"pages": 0, "apis": 0, "codeArtifacts": 0, "tables": 0, "cases": 0, "uncoveredApis": 0}
    counted: set[tuple[str, str]] = set()

    def make_node(etype: str, eid: str, rel_type: str, depth: int,
                  visited: set[tuple[str, str]]) -> dict[str, Any]:
        obj = db.get(models[etype], eid) if etype in models else None
        node: dict[str, Any] = {
            "type": etype, "id": eid, "relType": rel_type,
            "name": _name(etype, obj) if obj else eid,
            "subtitle": _subtitle(etype, obj),
            "missing": obj is None,
            "ref": False,
            "children": [],
        }
        if obj is None:
            return node
        if (etype, eid) not in counted:
            counted.add((etype, eid))
            if etype == "page":
                stats["pages"] += 1
            elif etype == "api":
                stats["apis"] += 1
            elif etype == "code_artifact":
                stats["codeArtifacts"] += 1
            elif etype == "table":
                stats["tables"] += 1

        if etype == "api":
            schema = obj.request_schema or {}
            node["contract"] = {
                "auth": obj.auth_requirement or "",
                "service": obj.service or "",
                "params": schema.get("params") or [],
                "bodyFields": schema.get("bodyFields") or [],
            }
            cases = api_cases.get(eid, [])
            node["cases"] = cases
            stats["cases"] += len(cases)
            if not cases:
                stats["uncoveredApis"] += 1
        elif etype == "table":
            node["columns"] = [
                {"name": c.get("name"), "type": c.get("type"),
                 "nullable": c.get("nullable"), "primaryKey": c.get("primaryKey"),
                 "comment": c.get("comment")}
                for c in (obj.columns or [])
                if isinstance(c, dict)
            ]

        if depth >= MAX_HOPS:
            return node
        for dst_type, dst_id, rt in adj.get((etype, eid), []):
            if dst_type not in models:
                continue
            if (dst_type, dst_id) in visited:
                # 重复实体：保留一个 ref 占位节点，让前端知道这里有回边，但不展开
                ref_obj = db.get(models[dst_type], dst_id)
                node["children"].append({
                    "type": dst_type, "id": dst_id, "relType": rt,
                    "name": _name(dst_type, ref_obj) if ref_obj else dst_id,
                    "subtitle": _subtitle(dst_type, ref_obj),
                    "missing": ref_obj is None, "ref": True, "children": [],
                })
                continue
            node["children"].append(make_node(dst_type, dst_id, rt, depth + 1, visited | {(dst_type, dst_id)}))
        return node

    tree = make_node("requirement", requirement_id, "", 1, {("requirement", requirement_id)})
    if root_cases:
        tree["cases"] = root_cases
        stats["cases"] += len(root_cases)

    # 子需求继承父级页面：页面是模块级资产，功能点（sub）不各自挂页面，
    # 全景矩阵对 kind=sub 沿 parent 的 confirmed SPLITS_INTO 补页面层（标记 inherited）
    if req.parent_id:
        visited_root = {("requirement", requirement_id), ("requirement", req.parent_id)}
        for dst_type, dst_id, rt in adj.get(("requirement", req.parent_id), []):
            if rt != "SPLITS_INTO" or dst_type != "page":
                continue
            if any(c["id"] == dst_id and c["type"] == "page" for c in tree["children"]):
                continue
            child = make_node(dst_type, dst_id, rt, 2,
                              visited_root | {("page", dst_id)})
            child["inherited"] = True
            tree["children"].append(child)

    # 页面缺口语义：无页面时区分「接口型模块」（无前端页面调用其接口，无页面属正常）与真缺口
    page_gap = ""
    if stats["pages"] == 0:
        tree_api_ids = {_id for (t, _id) in counted if t == "api"}
        if tree_api_ids:
            called = {r.dst_id for r in rels
                      if r.src_type == "page" and r.rel_type == "TRIGGERS"}
            page_gap = "missing" if tree_api_ids & called else "infra"
        else:
            page_gap = "infra"

    # 功能点 / 业务规则：来自 PRD doc，relatedApis 形如 "GET /api/xxx"，匹配回项目接口 id
    api_rows = db.scalars(select(TraceApi).where(TraceApi.project_id == pid)).all()
    label_to_id = {api_key(r.method, r.path): r.id for r in api_rows}
    features = []
    for f in sections.get("features") or []:
        labels = [str(x) for x in (f.get("relatedApis") or [])]
        matched = []
        for label in labels:
            key = related_key(label)
            if key and key in label_to_id:
                matched.append(label_to_id[key])
        features.append({
            "id": f.get("id", ""), "name": f.get("name", ""), "kind": f.get("kind", "functional"),
            "rules": f.get("rules") or [], "relatedApis": labels, "matchedApiIds": matched,
        })
    business_rules = [
        {"text": r.get("text", ""), "evidence": r.get("evidence", "")}
        for r in (sections.get("businessRules") or [])
    ]

    return {
        "requirement": {
            "id": req.id, "title": req.title, "priority": req.priority,
            "status": req.status, "owner": req.owner_name or "",
        },
        "hasPrd": bool(prd),
        "features": features,
        "businessRules": business_rules,
        "tree": tree,
        "stats": stats,
        # 页面缺口语义：""=有页面；infra=接口型模块（无页面属正常）；missing=真缺口（有页面调其接口但没建链）
        "pageGap": page_gap,
    }
