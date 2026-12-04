"""变更影响雷达报告（需求字段列 · 变更影响的结构化升级）。

在 impact.analyze 的结果之上叠加四块结论，回答「这次变更动了谁、要回归什么、通知谁」：

1. affectedFeatures 受影响功能点：受影响接口沿 confirmed 关系反向回溯需求与页面，
   功能点名从各需求 PRD 的 features[].relatedApis 反查；
2. changeGroups 技术变更清单：变更文件按 接口契约/DDL/代码/配置/前端/未匹配 分类；
3. regression 回归建议：推荐用例按 P0/SMOKE/FULL 分层，未覆盖接口转为补用例缺口；
4. notifications 通知清单：需求负责人、页面业务方、跨系统调用方（纯报告内容，不真实发送）。

只做读时组装，不落新表；报告随 impact_runs 的 run 记录持久化。
"""
from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .impact import api_key
from .store import store
from .trace_models import TraceCodeArtifact, TracePage

# 变更文件分类：扩展名/目录规则（先到先得）
_SQL_EXT = {".sql"}
_CONFIG_EXT = {".yml", ".yaml", ".properties", ".xml", ".json", ".toml", ".ini"}
_FRONTEND_EXT = {".tsx", ".jsx", ".vue", ".css", ".less", ".scss"}
_CODE_EXT = {".java", ".kt", ".py", ".go", ".rb", ".php", ".ts", ".js"}

GROUP_LABEL = {
    "apiContract": "接口契约",
    "ddl": "数据表 DDL",
    "code": "代码实现",
    "config": "配置",
    "frontend": "前端",
    "unmatched": "未匹配文件",
}


def _classify_change(path: str, artifact_files: set[str]) -> str:
    p = path.replace("\\", "/").lower()
    ext = os.path.splitext(p)[1]
    base = os.path.basename(p)
    if ext in _SQL_EXT or "migration" in p or "/ddl/" in p or base.startswith("v") and "migration" in p:
        return "ddl"
    if "openapi" in base or "swagger" in base or (ext in {".yaml", ".yml"} and "/api" in p):
        return "apiContract"
    if ext in _FRONTEND_EXT or "/web/" in p or "/frontend/" in p or "/ui/" in p:
        return "frontend"
    if ext in _CODE_EXT or path in artifact_files:
        return "code"
    if ext in _CONFIG_EXT:
        return "config"
    return "unmatched"


def _change_groups(changed: list[dict[str, str]], unmatched: list[str],
                   artifact_files: set[str]) -> list[dict[str, Any]]:
    """按文件类型分组；是否命中已登记代码产物用 matched 标记区分（DDL/配置天然不匹配，不等于无信息）。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    unmatched_set = set(unmatched)
    for c in changed:
        path = c.get("path", "")
        kind = _classify_change(path, artifact_files)
        groups.setdefault(kind, []).append({
            "path": path, "status": c.get("status", "M"),
            "matched": path not in unmatched_set,
        })
    return [
        {"kind": kind, "label": GROUP_LABEL[kind], "files": groups[kind]}
        for kind in GROUP_LABEL if kind in groups
    ]


def _affected_features(db: Session, pid: str, api_ids: list[str],
                       label_map: dict[str, str]) -> dict[str, Any]:
    """受影响接口 → 反向回溯需求/页面 → 叠 PRD 功能点。"""
    from .routers.trace import _walk  # 延迟导入避免 app → routers 的环

    from .models import Requirement

    req_hits: dict[str, dict[str, Any]] = {}
    page_hits: dict[str, dict[str, Any]] = {}
    for aid in api_ids:
        for item in _walk(db, pid, "api", aid, 4, reverse=True):
            if item["type"] == "requirement":
                entry = req_hits.setdefault(item["id"], {
                    "id": item["id"], "title": item["name"], "owner": "",
                    "priority": "", "status": "", "apiIds": set(), "features": [],
                })
                entry["apiIds"].add(aid)
            elif item["type"] == "page":
                entry = page_hits.setdefault(item["id"], {
                    "id": item["id"], "name": item["name"], "owner": "", "apiIds": set(),
                })
                entry["apiIds"].add(aid)

    # 补齐负责人/优先级，并从 PRD features[].relatedApis 反查受影响功能点
    for rid, entry in req_hits.items():
        req = db.get(Requirement, rid)
        if req:
            entry["owner"] = req.owner_name or ""
            entry["priority"] = req.priority or ""
            entry["status"] = req.status or ""
        row = db.execute(
            text("SELECT doc FROM requirement_prd WHERE requirement_id=:rid AND project_id=:pid"),
            {"rid": rid, "pid": pid},
        ).fetchone()
        if not row:
            continue
        sections = (row[0] or {}).get("sections") or {}
        hit_labels = {label_map.get(aid, "") for aid in entry["apiIds"]}
        entry["features"] = [
            {"id": f.get("id", ""), "name": f.get("name", "")}
            for f in sections.get("features") or []
            if {str(x) for x in (f.get("relatedApis") or [])} & hit_labels
        ]

    for page_id, entry in page_hits.items():
        page = db.get(TracePage, page_id)
        if page:
            entry["owner"] = page.business_owner or ""

    def finalize(entry: dict[str, Any]) -> dict[str, Any]:
        return {**entry, "apiIds": sorted(entry["apiIds"])}

    return {
        "requirements": [finalize(e) for e in req_hits.values()],
        "pages": [finalize(e) for e in page_hits.values()],
    }


def _regression_advice(pid: str, result: dict[str, Any]) -> dict[str, Any]:
    """推荐用例按 P0 / SMOKE / FULL 分层；未覆盖接口转为补用例缺口。"""
    cases = {c["id"]: c for c in store.all("testCases", pid)}
    p0, smoke, full = [], [], []
    for rec in result.get("recommendedCases") or []:
        case = cases.get(rec.get("caseId") or "", {})
        item = {"caseId": rec.get("caseId"), "title": rec.get("title", ""),
                "priority": case.get("priority", ""), "reason": rec.get("reason", "")}
        if case.get("priority") == "P0":
            p0.append(item)
        elif case.get("priority") == "P1":
            smoke.append(item)
        else:
            full.append(item)
    gaps = [
        {"apiId": a["apiId"], "api": f"{a['method']} {a['path']}", "summary": a.get("summary", ""),
         "suggestion": "受影响但无用例覆盖，建议补充接口用例后再回归"}
        for a in result.get("uncoveredApis") or []
    ]
    return {
        "tiers": [
            {"tier": "P0 必跑", "cases": p0},
            {"tier": "SMOKE 冒烟", "cases": smoke},
            {"tier": "FULL 全量", "cases": full},
        ],
        "gaps": gaps,
        "planHint": "回归批次与执行请前往「需求管理 · 回归计划」",
    }


def _notifications(result: dict[str, Any], features: dict[str, Any]) -> list[dict[str, str]]:
    """通知清单（去重）：需求负责人 / 页面业务方 / 跨系统调用方。纯报告内容，不真实发送。"""
    items: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(target: str, role: str, matter: str, reason: str) -> None:
        if not target or (target, role) in seen:
            return
        seen.add((target, role))
        items.append({"target": target, "role": role, "matter": matter, "reason": reason})

    for req in features["requirements"]:
        add(req.get("owner", ""), "需求负责人",
            f"需求 {req['id']} {req['title']} 受本次变更影响",
            f"其下 {len(req['apiIds'])} 个接口被命中，需确认回归范围")
    for page in features["pages"]:
        add(page.get("owner", ""), "页面业务方",
            f"页面 {page['name']} 受本次变更影响",
            "页面调用的接口发生变更，需确认页面功能")
    for caller in result.get("crossSystemCallers") or []:
        target = caller.get("owner") or caller.get("fromSystem") or caller.get("fromRepo") or ""
        add(target, "跨系统调用方",
            f"下游调用了受影响接口 {caller.get('method', '')} {caller.get('path', '')}".strip(),
            "跨系统调用方需评估兼容性与联调（按服务归属定位）")
    # 系统拓扑来源：依赖受影响服务的上游系统（与字面量扫描来源互补，按 target+role 去重）
    for t in result.get("topologyImpacts") or []:
        if t.get("direction") != "upstream":
            continue  # 上游依赖方才需要被通知
        add(t.get("owner") or t.get("name", ""), "上下游系统",
            f"{t.get('name', '')} 经 {t.get('linkType', '')} 依赖受影响服务",
            f"契约 {t.get('contract') or '见系统拓扑图'}，需评估兼容性")
    return items


def build_report(db: Session, pid: str, result: dict[str, Any]) -> dict[str, Any]:
    """组装雷达报告。result 为 impact.analyze + 路由层补充（crossSystemCallers 等）的产物。"""
    affected = (result.get("affectedApis") or []) + (result.get("uncoveredApis") or [])
    api_ids = [a["apiId"] for a in affected]
    # apiId → "METHOD path" 标签，供功能点反查
    label_map = {a["apiId"]: f"{a['method']} {a['path']}" for a in affected}

    artifact_files = {
        a.file_path for a in db.scalars(select(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == pid, TraceCodeArtifact.status == "active")).all()
        if a.file_path
    }

    features = _affected_features(db, pid, api_ids, label_map)
    # 近期需求变更（E3 轻量留痕）：只读上下文，后续可扩展为变更触发源
    from . import requirement_changes
    return {
        "affectedFeatures": features,
        "changeGroups": _change_groups(
            result.get("changed") or [], result.get("unmatchedFiles") or [], artifact_files),
        "regression": _regression_advice(pid, result),
        "notifications": _notifications(result, features),
        "requirementChanges": requirement_changes.list_changes(pid, limit=10),
    }

