"""缺陷管理 API（地基二）。全部为 defect_service 的薄壳——状态机/统计/草稿逻辑都在 service 层。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import defect_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok

router = APIRouter()


class DefectCreate(BaseModel):
    title: str
    severity: str
    assignee: str = ""
    caseId: str = ""
    requirementId: str = ""
    environment: str = ""
    detail: str = ""
    origin: str = "测试发现"


class DraftCreate(BaseModel):
    title: str
    detail: str = ""
    caseId: str = ""
    requirementId: str = ""


class DraftConfirm(BaseModel):
    severity: str
    assignee: str = ""


class Transition(BaseModel):
    to: str
    comment: str = ""


class Comment(BaseModel):
    text: str


# ---------------- 缺陷 ----------------
@router.get("/defects/stats")
def defect_stats(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(defect_service.stats(pid))


@router.get("/defects/overdue")
def defect_overdue(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(defect_service.overdue(pid))


@router.get("/defects")
def list_defects(
    status: str | None = None,
    severity: str | None = None,
    caseId: str | None = None,
    requirementId: str | None = None,
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    return ok(defect_service.query(pid, status=status, severity=severity, case_id=caseId, requirement_id=requirementId))


@router.post("/defects")
def create_defect(
    body: DefectCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.create_defect(
        pid, title=body.title, severity=body.severity, reporter=user.name,
        assignee=body.assignee, case_id=body.caseId, requirement_id=body.requirementId,
        environment=body.environment, detail=body.detail, origin=body.origin, source="手工",
    ))


@router.get("/defects/{defect_id}")
def get_defect(defect_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(defect_service._must(defect_service.DEFECTS, defect_id, pid))


@router.post("/defects/{defect_id}/transition")
def transition_defect(
    defect_id: str,
    body: Transition,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.transition(pid, defect_id, body.to, operator=user.name, comment=body.comment))


@router.post("/defects/{defect_id}/comments")
def comment_defect(
    defect_id: str,
    body: Comment,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.add_comment(pid, defect_id, author=user.name, text=body.text))


# ---------------- 草稿（两阶段第一阶段） ----------------
@router.get("/defect-drafts")
def list_drafts(status: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(defect_service.list_drafts(pid, status))


@router.post("/defect-drafts")
def create_draft(
    body: DraftCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.create_draft(
        pid, title=body.title, source="手工", trigger=user.name,
        case_id=body.caseId, requirement_id=body.requirementId, detail=body.detail, dedupe=False,
        auto_push=False,
    ))


@router.post("/defect-drafts/{draft_id}/confirm")
def confirm_draft(
    draft_id: str,
    body: DraftConfirm,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.confirm_draft(pid, draft_id, severity=body.severity, assignee=body.assignee, reviewer=user.name))


@router.post("/defect-drafts/{draft_id}/cancel")
def cancel_draft(
    draft_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(defect_service.cancel_draft(pid, draft_id, reviewer=user.name))


# ---------------- 禅道集成（row46/47/48 G 列要求） ----------------
# 「在测试平台中，增加和禅道的关联，缺陷管理模块，只展示概览信息，
#   点击 bug 详情，跳转到禅道系统中」
class ZentaoSync(BaseModel):
    productId: str = ""


@router.get("/zentao/status")
def zentao_status(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """禅道连接探测：先看实例健康，再用账号密码换 token。"""
    from .. import zentao

    return ok(zentao.status())


@router.get("/zentao/browse-url")
def zentao_browse_url(_: User = Depends(get_current_user)) -> dict[str, Any]:
    """缺陷列表页跳转地址（概览拿不到时的兜底入口）。"""
    from .. import zentao

    return ok({"url": zentao.browse_url()})


@router.get("/zentao/overview")
def zentao_overview(
    productId: str = "",
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """缺陷概览：按状态 / 严重级别 / 指派人聚合，每条带跳转 URL。

    这是 row46「按状态和维度查看缺陷总体情况」的数据源。
    只返回概览字段，不返回缺陷正文。
    """
    from .. import zentao

    return ok(zentao.overview(productId))


@router.get("/zentao/bugs")
def zentao_bugs(
    productId: str = "",
    limit: int = 200,
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """禅道缺陷列表（概览字段 + zentaoUrl）。"""
    from .. import zentao

    try:
        return ok(zentao.list_bugs(productId, limit))
    except zentao.ZentaoError as exc:
        return ok({"bugs": [], "error": str(exc)})


@router.post("/zentao/sync")
def zentao_sync(
    body: ZentaoSync,
    pid: str = Depends(project_scope),
    _: User = Depends(get_current_user),
) -> dict[str, Any]:
    """把禅道缺陷概览同步进本平台，供看板离线展示（只存概览 + 跳转坐标）。"""
    from .. import zentao

    return ok(zentao.sync_into_platform(pid, body.productId))
