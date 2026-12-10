"""质量门禁只读接口（批次 4）：CI 用 X-Api-Key 拉取项目质量数据。

口径立场：结果为回归范围线索，不直接作为门禁阻断；阻断阈值由项目自行在 CI 中配置。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import ROLE_ADMIN, get_user_or_apikey
from ..db import get_db
from ..defect_service import stats as defect_stats, OPEN_STATUSES
from ..models import Project, ProjectMember, User
from ..response import ok
from ..store import store

router = APIRouter()

GATE_DISCLAIMER = "结果为回归范围线索，不直接作为门禁阻断；阻断阈值由项目自行在 CI 中配置"


@router.get("/quality-gate")
def quality_gate(
    x_project_id: str | None = Header(default=None, alias="X-Project-Id"),
    user: User = Depends(get_user_or_apikey),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not x_project_id:
        raise HTTPException(400, "缺少 X-Project-Id")
    project = db.get(Project, x_project_id)
    if not project or project.status == "已归档":
        raise HTTPException(404, "项目不存在或已归档")
    if user.role != ROLE_ADMIN:
        member = db.scalar(
            select(ProjectMember).where(
                ProjectMember.project_id == x_project_id, ProjectMember.user_id == user.id
            )
        )
        if not member:
            raise HTTPException(403, "不是该项目成员")

    pid = x_project_id
    # 最近执行通过率（通过 ÷ 实际执行，跳过不计；与执行报告页一致）
    reports = store.all("reports", pid)
    latest = max(reports, key=lambda r: str(r.get("finishedAt") or r.get("startedAt") or ""), default=None)
    defects = defect_stats(pid)
    open_p0p1 = sum(
        1 for d in store.all("defects", pid)
        if d.get("status") in OPEN_STATUSES and d.get("severity") in ("P0", "P1")
    )
    return ok({
        "projectId": pid,
        "passRate": round(latest["passed"] / latest["total"], 4) if latest and latest.get("total") else None,
        "passed": latest.get("passed") if latest else 0,
        "total": latest.get("total") if latest else 0,
        "lastExecutedAt": (latest.get("finishedAt") or latest.get("startedAt")) if latest else None,
        "openDefects": defects["open"],
        "openP0P1": open_p0p1,
        "disclaimer": GATE_DISCLAIMER,
    })
