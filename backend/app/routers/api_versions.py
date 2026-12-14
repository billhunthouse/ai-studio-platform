"""接口版本历史、版本对比与影响分析 API。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import api_versions
from ..auth import project_scope
from ..db import get_db
from ..response import ok

router = APIRouter(tags=["api-versions"])


class VersionImpactBody(BaseModel):
    fromVersionId: str = ""
    toVersionId: str = ""
    withAi: bool = True


@router.get("/api-versions")
def list_api_versions(service: str = "", catalog: str = "", keyword: str = "",
                      pid: str = Depends(project_scope)) -> dict[str, Any]:
    items = api_versions.list_summaries(pid)
    if service:
        items = [item for item in items if item.get("service") == service]
    if catalog:
        items = [item for item in items if str(item.get("catalogPath") or "").startswith(catalog)]
    if keyword:
        low = keyword.lower()
        items = [item for item in items if low in str(item.get("path") or "").lower()
                 or low in str(item.get("summary") or "").lower()
                 or low in str(item.get("method") or "").lower()]
    return ok({"total": len(items), "items": items})


@router.get("/api-defs/{api_id}/versions")
def get_api_versions(api_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = api_versions.get_api(pid, api_id)
    if not doc:
        raise HTTPException(404, "接口不存在")
    versions = api_versions.ensure_initial(pid, doc)
    ordered = list(reversed(versions))
    return ok({
        "api": {
            "id": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
            "summary": doc.get("summary") or "", "service": doc.get("service") or doc.get("module") or "",
            "catalogPath": doc.get("catalogPath") or doc.get("module") or "",
            "status": doc.get("status") or "",
        },
        "versions": [api_versions.version_public(item) for item in ordered],
        "currentVersion": ordered[0].get("version") if ordered else 0,
    })


@router.get("/api-versions/{version_id}")
def get_api_version(version_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = api_versions.get_version(pid, version_id)
    if not doc:
        raise HTTPException(404, "版本不存在")
    return ok(api_versions.version_public(doc, include_snapshot=True))


@router.get("/api-defs/{api_id}/versions/diff")
def diff_api_versions(api_id: str, fromVersionId: str = "", toVersionId: str = "",
                      pid: str = Depends(project_scope)) -> dict[str, Any]:
    try:
        doc, from_, to, diff = api_versions.version_pair(pid, api_id, fromVersionId, toVersionId)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ok({
        "api": {"id": doc.get("id"), "method": doc.get("method"), "path": doc.get("path"),
                "summary": doc.get("summary") or ""},
        "from": api_versions.version_public(from_),
        "to": api_versions.version_public(to),
        "diff": diff["diff"],
        "counts": diff["diffCounts"],
    })


@router.post("/api-defs/{api_id}/versions/impact")
def api_version_impact(api_id: str, body: VersionImpactBody | None = None,
                       pid: str = Depends(project_scope),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = body or VersionImpactBody()
    try:
        result = api_versions.analyze_impact(
            pid, api_id, payload.fromVersionId, payload.toVersionId, db, with_ai=payload.withAi)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    return ok(result)

