"""安全扫描 API（对照代码分析手册第 5 章）：扫描、结果、误报标记、转缺陷草稿。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import defect_service, repos as repos_service, security, task_runner, tasks as task_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter(prefix="/trace/security")


class ScanRequest(BaseModel):
    repoId: str


class IgnoreRequest(BaseModel):
    fingerprint: str
    reason: str = ""


@router.post("/scan")
def start_scan(
    body: ScanRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    repo = repos_service.get_repo(pid, body.repoId)
    if repo.get("status") != "已就绪":
        raise HTTPException(400, "该仓库未就绪：请先在「仓库接入」完成克隆")
    task = task_runner.dispatch(pid, f"安全扫描 · {repo['name']}", "安全扫描", user.name,
                                kind="security_scan", payload={"repoId": body.repoId})
    return ok(task)


@router.get("/latest")
def latest_scan(repoId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = security.latest(pid, repoId)
    if not doc:
        return ok({"ready": False})
    return ok({"ready": True, **doc})


@router.get("/ignores")
def list_ignores(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(list(reversed(store.all(security.IGNORES, pid))))


@router.post("/{scan_id}/ignore")
def ignore(
    scan_id: str,
    body: IgnoreRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """标为误报：按指纹持久化，之后的扫描不再提示、不计数（可随时在忽略清单里查看）。"""
    return ok(security.ignore_finding(pid, scan_id, body.fingerprint, actor=user.name, reason=body.reason))


@router.post("/{scan_id}/defect")
def to_defect(
    scan_id: str,
    body: IgnoreRequest,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """转成缺陷草稿（两阶段：人工确认后才成为正式缺陷）。"""
    scan = store.get(security.SCANS, scan_id, pid)
    if not scan:
        raise HTTPException(404, "扫描结果不存在")
    finding = next((f for f in scan.get("findings") or [] if f["fingerprint"] == body.fingerprint), None)
    if not finding:
        raise HTTPException(404, "该问题不存在")
    draft = defect_service.create_draft(
        pid,
        title=f"[安全] {finding['title']} @ {finding['file']}:{finding['line']}",
        source="评审发现",
        trigger=f"安全扫描（{user.name}）",
        detail=f"{finding['advice']}\n代码：{finding['snippet']}",
        evidence={
            "scanId": scan_id, "ruleId": finding["ruleId"], "severity": finding["severity"],
            "file": finding["file"], "line": finding["line"],
            "reachable": finding["reachable"], "testStatus": finding["testStatus"],
        },
    )
    return ok(draft)


def _rerun(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(pid, src.get("name") or "安全扫描", src.get("type") or "安全扫描",
                                user_name, kind="security_scan", payload=payload)


task_service.register_rerunnable("security_scan", _rerun)
