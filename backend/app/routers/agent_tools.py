"""Agent 工具 API（地基二 §4.4）：工具发现与调用。

- GET  /agent/tools          列出内建工具（名称/描述/参数 schema/读写级别）
- POST /agent/tools/{name}   调用工具；写工具要求开发者及以上权限，全部经审计中间件留痕
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import agent_tools, code_tools  # noqa: F401 —— code_tools 注册「问代码」工具
from ..auth import ROLE_ADMIN, ROLE_DEVELOPER, get_current_user, project_role, project_scope
from ..db import get_db
from ..models import User
from ..response import ok
from sqlalchemy.orm import Session

router = APIRouter()


class ToolCall(BaseModel):
    args: dict[str, Any] | None = None


@router.get("/agent/tools")
def list_agent_tools(_: User = Depends(get_current_user)) -> dict[str, Any]:
    return ok(agent_tools.list_tools())


@router.post("/agent/tools/{name}")
def call_agent_tool(
    name: str,
    body: ToolCall,
    pid: str = Depends(project_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    tool = agent_tools.TOOLS.get(name)
    if not tool:
        raise HTTPException(404, f"工具不存在: {name}")
    if tool.scope == "write" and project_role(pid, user, db) not in {ROLE_ADMIN, ROLE_DEVELOPER}:
        raise HTTPException(403, "写操作工具需要开发者或管理员权限")
    result = agent_tools.execute(name, pid, user.name, body.args or {}, role=project_role(pid, user, db))
    return ok({"tool": name, "result": result})
