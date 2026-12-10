"""审批队列 API（批次 5）。"""
from __future__ import annotations

from typing import Any

from fastapi import Depends
from pydantic import BaseModel

from .. import approvals
from ..auth import User, get_current_user, project_editor_scope, project_scope
from ..response import ok

from fastapi import APIRouter

router = APIRouter()


class RejectBody(BaseModel):
    reason: str


@router.get("/approvals")
def list_approvals(status: str | None = None, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(approvals.list_approvals(pid, status))


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, pid: str = Depends(project_editor_scope),
            user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(approvals.approve(approval_id, pid, user.name))


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: str, body: RejectBody, pid: str = Depends(project_editor_scope),
           user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(approvals.reject(approval_id, pid, user.name, body.reason))


@router.post("/approvals/{approval_id}/execute")
def execute(approval_id: str, pid: str = Depends(project_editor_scope),
            user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(approvals.execute(approval_id, pid, user.name))
