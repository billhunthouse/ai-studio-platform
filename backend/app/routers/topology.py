"""系统拓扑 API（知识图谱第二层：系统/服务/前端应用间的拓扑关系）。

- GET    /trace/topology                    拓扑图（节点+边+统计，含接口/表负载聚合）
- GET    /trace/topology/neighbors          一跳上下游展开（节点详情 Drawer）
- GET    /trace/topology/data-lineage       跨服务表血缘（同表多服务读写）
- POST   /trace/topology/systems            手工登记节点（幂等 upsert，source=HUMAN）
- POST   /trace/topology/links              登记边（进 proposed，走确认流）
- GET    /trace/topology/links/pending      待确认边列表
- POST   /trace/topology/links/{id}/confirm 确认（reviewer）
- POST   /trace/topology/links/{id}/reject  驳回（reviewer）
- POST   /trace/topology/sync               从 repos/linkage/trace_apis 物化派生边（幂等）
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from .. import topology
from ..auth import get_current_user, project_editor_scope, project_reviewer_scope, project_scope
from ..db import get_db
from ..models import User
from ..response import ok
from ..trace_models import TraceAuditLog, TraceSystem, TraceSystemLink

router = APIRouter(prefix="/trace/topology")

KindT = Literal["system", "microservice", "frontend_app", "gateway"]
LinkT = Literal["http_call", "rpc", "mq_pub", "mq_sub", "event",
                "gateway_route", "config_key", "cross_db_read"]


class SystemCreate(BaseModel):
    kind: KindT
    name: str
    platform: str = ""
    owner: str = ""
    repo: str = ""
    module: str = ""
    description: str = ""


class LinkCreate(BaseModel):
    srcId: str
    dstId: str
    linkType: LinkT
    contract: str = ""
    topic: str = ""
    evidence: str = ""
    note: str = ""


class LinkReject(BaseModel):
    reason: str = ""


class PageApp(BaseModel):
    name: str
    platform: str = ""


class TopologyConfigBody(BaseModel):
    pageIdPattern: str = ""
    pageApps: dict[str, PageApp] = {}
    ignorePageTokens: list[str] = []


class ManifestImport(BaseModel):
    manifest: dict[str, Any]
    dryRun: bool = False
    status: Literal["proposed", "confirmed"] = "proposed"


def _schema_error() -> HTTPException:
    return HTTPException(503, "拓扑表未初始化：请执行 alembic upgrade head 后重试")


def _guard_schema(exc: ProgrammingError) -> None:
    text = str(exc)
    if "does not exist" in text or "UndefinedTable" in text:
        raise _schema_error() from None
    raise exc


def _audit(db: Session, pid: str, user: User, action: str,
           entity_id: str, after: dict | None = None, reason: str = "") -> None:
    """拓扑审计：entity_type 为空（实体枚举不含拓扑类型），action 带 topology 前缀。"""
    db.add(TraceAuditLog(
        project_id=pid, actor_id=user.id, actor_name=user.name,
        action=f"topology.{action}", entity_type=None, entity_id=entity_id,
        after_data=after or {}, reason=reason,
    ))


def _must_system(db: Session, pid: str, sid: str) -> TraceSystem:
    row = db.get(TraceSystem, sid)
    if not row or row.project_id != pid:
        raise HTTPException(404, f"拓扑节点不存在: {sid}")
    return row


@router.get("")
def topology_graph(include_pending: bool = True, kind: str = "", link_type: str = "",
                   pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    try:
        return ok(topology.graph(db, pid, include_pending=include_pending,
                                 kind=kind, link_type=link_type))
    except ProgrammingError as exc:
        _guard_schema(exc)


@router.get("/neighbors")
def topology_neighbors(system_id: str, pid: str = Depends(project_scope),
                       db: Session = Depends(get_db)):
    try:
        return ok(topology.neighbors(db, pid, system_id))
    except ProgrammingError as exc:
        _guard_schema(exc)


@router.get("/data-lineage")
def topology_data_lineage(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    try:
        return ok(topology.data_lineage(db, pid))
    except ProgrammingError as exc:
        _guard_schema(exc)


@router.get("/readiness")
def topology_readiness(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    return ok(topology.readiness(db))


@router.get("/config")
def get_topology_config(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(topology.config(pid))


@router.put("/config")
def put_topology_config(body: TopologyConfigBody, pid: str = Depends(project_editor_scope),
                        user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)) -> dict[str, Any]:
    pattern = body.pageIdPattern.strip()
    if pattern:
        import re
        try:
            re.compile(pattern)
        except re.error as exc:
            raise HTTPException(400, f"pageIdPattern 不是合法正则：{exc}") from None
        if re.compile(pattern).groups < 1:
            raise HTTPException(400, "pageIdPattern 必须包含一个捕获组作为应用标识")
    saved = topology.save_config(pid, body.model_dump())
    _audit(db, pid, user, "config", "", after=saved)
    db.commit()
    return ok(saved)


@router.get("/export")
def export_topology(pid: str = Depends(project_scope), db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return ok(topology.export_manifest(db, pid))
    except ProgrammingError as exc:
        _guard_schema(exc)


@router.post("/import")
def import_topology(body: ManifestImport, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        stats = topology.import_manifest(db, pid, body.manifest,
                                         dry_run=body.dryRun, default_status=body.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except ProgrammingError as exc:
        _guard_schema(exc)
    if not body.dryRun:
        _audit(db, pid, user, "import", "", after=stats)
        db.commit()
    return ok(stats)


@router.post("/systems")
def register_system(body: SystemCreate, pid: str = Depends(project_editor_scope),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """手工登记节点（幂等 upsert；已存在时不覆盖人工修改过的属性）。"""
    row = topology._upsert_node(db, pid, body.kind, body.name, "HUMAN",
                                platform=body.platform, repo=body.repo,
                                module=body.module, description=body.description)
    _audit(db, pid, user, "register", row.id, after={"kind": body.kind, "name": body.name})
    db.commit()
    return ok(topology._node_pub(row))


@router.post("/links")
def register_link(body: LinkCreate, pid: str = Depends(project_editor_scope),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """登记拓扑边：进 proposed，待 reviewer 确认后进入拓扑图。"""
    _must_system(db, pid, body.srcId)
    _must_system(db, pid, body.dstId)
    if body.srcId == body.dstId:
        raise HTTPException(400, "不允许自环边")
    created = topology._upsert_link(
        db, pid, body.srcId, body.dstId, body.linkType, body.contract,
        body.evidence, "HUMAN", "proposed", topic=body.topic, note=body.note)
    if not created:
        raise HTTPException(409, "相同的边已存在")
    _audit(db, pid, user, "register_link", f"{body.srcId}→{body.dstId}",
           after={"linkType": body.linkType, "contract": body.contract})
    db.commit()
    return ok({"status": "proposed", "message": "已登记，待审核确认"})


@router.get("/links/pending")
def pending_links(pid: str = Depends(project_scope), db: Session = Depends(get_db)):
    rows = db.scalars(select(TraceSystemLink).where(
        TraceSystemLink.project_id == pid,
        TraceSystemLink.status.in_(["proposed", "stale"]))).all()
    by_id = {s.id: s for s in db.scalars(
        select(TraceSystem).where(TraceSystem.project_id == pid)).all()}
    items = []
    for l in rows:
        item = topology._link_pub(l)
        item["srcName"] = by_id.get(l.src_id).name if by_id.get(l.src_id) else l.src_id
        item["dstName"] = by_id.get(l.dst_id).name if by_id.get(l.dst_id) else l.dst_id
        items.append(item)
    return ok({"total": len(items), "items": items})


def _transition_link(db: Session, pid: str, lid: str, to: str, user: User,
                     reason: str = "") -> dict[str, Any]:
    row = db.get(TraceSystemLink, lid)
    if not row or row.project_id != pid:
        raise HTTPException(404, "拓扑边不存在")
    row.status = to
    if to == "confirmed":
        row.confirmed_by = user.id
        row.confirmed_at = datetime.now(UTC).replace(tzinfo=None)
    _audit(db, pid, user, "confirm_link" if to == "confirmed" else "reject_link",
           str(row.id), after={"status": to}, reason=reason)
    db.commit()
    return {"status": to}


@router.post("/links/{lid}/confirm")
def confirm_link(lid: str, pid: str = Depends(project_reviewer_scope),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(_transition_link(db, pid, lid, "confirmed", user))


@router.post("/links/{lid}/reject")
def reject_link(lid: str, body: LinkReject, pid: str = Depends(project_reviewer_scope),
                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(_transition_link(db, pid, lid, "rejected", user, body.reason))


@router.post("/sync")
def sync_topology(pid: str = Depends(project_editor_scope),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """从 repos 登记 + linkage 字面量扫描 + trace_apis 服务归属物化派生拓扑（幂等）。"""
    try:
        stats = topology.sync(db, pid)
    except ProgrammingError as exc:
        _guard_schema(exc)
    _audit(db, pid, user, "sync", "", after=stats)
    db.commit()
    return ok(stats)
