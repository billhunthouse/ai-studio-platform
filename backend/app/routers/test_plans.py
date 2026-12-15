"""row30 独立测试计划：CRUD + 状态流转 + 进度 + 版本聚合。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok
from .. import test_plan as plans

router = APIRouter(prefix="/test-plans")


class PlanBody(BaseModel):
    name: str | None = None
    description: str = ""
    version: str = ""
    suite: str = ""
    status: str = "草稿"
    cases: list[str] = Field(default_factory=list)
    assignees: list[str] = Field(default_factory=list)
    startDate: str = ""
    dueDate: str = ""
    tags: list[str] = Field(default_factory=list)


class StatusBody(BaseModel):
    status: str


@router.get("")
def list_plans(
    status: str = Query("", description="按状态过滤"),
    version: str = Query("", description="按版本过滤"),
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    return ok(plans.list_plans(pid, status=status, version=version))


@router.post("")
def create_plan(
    body: PlanBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    payload = body.model_dump()
    payload["createdBy"] = getattr(user, "email", "") or ""
    return ok(plans.create_plan(pid, payload))


@router.get("/versions")
def version_summary(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok({"versions": plans.version_summary(pid)})


@router.get("/{plan_id}")
def get_plan(plan_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(plans.get_plan(pid, plan_id))


@router.put("/{plan_id}")
def update_plan(
    plan_id: str,
    body: PlanBody,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    payload = body.model_dump(exclude={"status"})
    return ok(plans.update_plan(pid, plan_id, payload))


@router.delete("/{plan_id}")
def remove_plan(plan_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if not plans.remove_plan(pid, plan_id):
        raise HTTPException(404, "测试计划不存在")
    return ok({"deleted": plan_id})


@router.post("/{plan_id}/status")
def transition_plan(
    plan_id: str,
    body: StatusBody,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    return ok(plans.transition(pid, plan_id, body.status))


@router.get("/{plan_id}/progress")
def plan_progress(plan_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    """按关联用例的真实执行结果现算进度。"""
    return ok(plans.progress(pid, plan_id))
