"""真实单测运行与行覆盖率 API（对照代码分析手册 4.2）。默认关闭，需项目负责人开启。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import repos as repos_service, task_runner, tasks as task_service, test_runner
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok

router = APIRouter(prefix="/trace/tests")


class ConfigBody(BaseModel):
    enabled: bool
    runner: str = "pytest"
    timeoutSeconds: int = 180


class RunBody(BaseModel):
    repoId: str


@router.get("/config")
def get_config(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(test_runner.get_config(pid))


@router.put("/config")
def save_config(
    body: ConfigBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """开关由项目负责人决定：运行测试会执行仓库里的代码，默认关闭。"""
    return ok(test_runner.save_config(pid, body.model_dump(), user.name))


@router.post("/run")
def start_run(
    body: RunBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    config = test_runner.get_config(pid)
    if not config["enabled"]:
        raise HTTPException(400, "真实单测运行未开启：请先在「测试覆盖（真实）」中打开开关")
    repo = repos_service.get_repo(pid, body.repoId)
    if repo.get("status") != "已就绪":
        raise HTTPException(400, "该仓库未就绪：请先在「仓库接入」完成克隆")
    task = task_runner.dispatch(pid, f"运行单测 · {repo['name']}", "单测", user.name,
                                kind="test_run", payload={"repoId": body.repoId})
    return ok(task)


@router.get("/latest")
def latest(repoId: str = "", pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = test_runner.latest(pid, repoId)
    return ok({"ready": bool(doc), **(doc or {})})


@router.get("/runs")
def list_runs(repoId: str = "", limit: int = 20, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(test_runner.list_runs(pid, repoId, max(1, min(limit, 50))))


@router.get("/runs/{run_id}")
def run_detail(run_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    doc = test_runner.get_run(pid, run_id)
    if not doc:
        raise HTTPException(404, f"单测运行记录不存在：{run_id}")
    return ok(doc)


def _rerun(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
    return task_runner.dispatch(pid, src.get("name") or "运行单测", src.get("type") or "单测",
                                user_name, kind="test_run", payload=payload)


task_service.register_rerunnable("test_run", _rerun)
