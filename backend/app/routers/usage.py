"""用量统计 API（批次 7）：管理员看平台整体，项目成员看本项目。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from ..auth import ROLE_ADMIN, User, get_current_user, project_scope
from ..response import ok
from ..usage import summary

router = APIRouter()


@router.get("/usage/summary")
def usage_summary(
    days: int = 30,
    projectId: str | None = None,
    user: User = Depends(get_current_user),
    pid: str = Depends(project_scope),
) -> dict[str, Any]:
    """用量汇总。管理员可跨项目（不传 projectId 时汇总全部），普通成员只看本项目。"""
    if user.role != ROLE_ADMIN:
        return ok(summary(days=max(1, min(days, 365)), pid=pid))
    return ok(summary(days=max(1, min(days, 365)), pid=projectId or None))
