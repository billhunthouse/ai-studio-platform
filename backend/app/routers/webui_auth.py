"""登录态 API：只对外暴露摘要，正文仅执行时内部读取。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok
from .. import webui_auth

router = APIRouter(prefix="/webui/auth-states")


class UploadBody(BaseModel):
    name: str = ""
    content: str


class PatchBody(BaseModel):
    name: str | None = None
    status: str | None = None


@router.get("")
def list_states(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(webui_auth.list_states(pid))


@router.post("")
def upload(body: UploadBody, pid: str = Depends(project_editor_scope),
           user: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(webui_auth.create(pid, body.name, body.content, user.name))


@router.patch("/{state_id}")
def patch(state_id: str, body: PatchBody, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    if body.status:
        return ok(webui_auth.set_status(pid, state_id, body.status))
    return ok(webui_auth.rename(pid, state_id, body.name or ""))


@router.delete("/{state_id}")
def remove(state_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    webui_auth.remove(pid, state_id)
    return ok(None)
