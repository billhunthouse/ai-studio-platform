"""仓库接入 API：登记仓库 → 克隆/同步（后台任务）→ 路径自动绑定到项目。

- GET    /repos                 仓库列表（含状态/提交/本地路径）
- POST   /repos                 登记仓库（不克隆）
- POST   /repos/{id}/clone      克隆到托管目录并绑定项目（后台任务）
- POST   /repos/{id}/sync       拉取最新提交（后台任务）
- DELETE /repos/{id}            移除记录；removeFiles=true 时删除托管目录
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import repos, task_runner, tasks as task_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import Project, User
from ..db import SessionLocal
from ..response import ok
from ..store import store

router = APIRouter()


class RepoCreate(BaseModel):
    name: str
    url: str
    branch: str = "main"
    role: str = "backend"
    system: str = ""


class RepoProfileUpdate(BaseModel):
    """扫描画像（全部可选，缺省保持默认画像）。"""
    database: str | None = None
    moduleServices: dict[str, str] | None = None
    moduleSchemas: dict[str, str] | None = None
    adminPrefix: str | None = None
    resourceCn: dict[str, str] | None = None
    pageAliases: dict[str, list[str]] | None = None


@router.get("/repos")
def list_repos(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(repos.list_repos(pid))


@router.post("/repos")
def create_repo(
    body: RepoCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(repos.create_repo(pid, name=body.name, url=body.url, branch=body.branch,
                                actor=user.name, role=body.role, system=body.system))


@router.put("/repos/{repo_id}/profile")
def update_repo_profile(
    repo_id: str,
    body: RepoProfileUpdate,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    """更新仓库的扫描画像（模块→服务映射、库名、鉴权前缀、资源词典等），
    下次扫描/同步重扫时生效。"""
    raw = {k: v for k, v in body.model_dump(exclude_none=True).items()}
    return ok(repos.update_profile(pid, repo_id, raw))


@router.post("/repos/{repo_id}/clone")
def clone_repo(
    repo_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    repo = repos.get_repo(pid, repo_id)
    if repo.get("status") == "克隆中":
        raise HTTPException(409, "该仓库正在克隆")
    task = task_runner.dispatch(
        pid, f"仓库克隆 · {repo['name']}", "仓库", user.name,
        kind="repo_clone", payload={"repoId": repo_id},
    )
    return ok(task)


@router.post("/repos/{repo_id}/sync")
def sync_repo(
    repo_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    repo = repos.get_repo(pid, repo_id)
    if repo.get("status") not in ("已就绪", "失败"):
        raise HTTPException(409, f"仓库当前状态为「{repo.get('status')}」，先克隆再同步")
    task = task_runner.dispatch(
        pid, f"仓库同步 · {repo['name']}", "仓库", user.name,
        kind="repo_sync", payload={"repoId": repo_id},
    )
    return ok(task)


class OnboardBody(BaseModel):
    generateCases: bool = True


@router.post("/repos/{repo_id}/onboard")
def onboard_repo(
    repo_id: str,
    body: OnboardBody,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """导入初始化流水线（后台任务）：克隆完成后一键产出资产。

    链：代码扫描 → 工程类型探测 → 需求挖掘 →（可选）同步生成用例
    → PRD 还原与质量评估 → 拓扑同步 → 汇总报告（import_runs）。
    """
    repo = repos.get_repo(pid, repo_id)
    if repo.get("status") != "已就绪":
        raise HTTPException(409, f"仓库当前状态为「{repo.get('status')}」，请先完成克隆")
    task = task_runner.dispatch(
        pid, f"导入初始化 · {repo['name']}", "仓库", user.name,
        kind="repo_onboard", payload={"repoId": repo_id, "generateCases": body.generateCases},
    )
    return ok(task)


@router.get("/repos/import-runs")
def list_import_runs(pid: str = Depends(project_scope)) -> dict[str, Any]:
    """导入初始化报告（可回看/对比）。"""
    from .. import import_pipeline
    return ok(import_pipeline.list_runs(pid))


@router.delete("/repos/{repo_id}")
def delete_repo(
    repo_id: str,
    removeFiles: bool = False,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    repo = repos.get_repo(pid, repo_id)
    if repo.get("status") == "克隆中":
        raise HTTPException(409, "克隆进行中，暂不能删除")
    if removeFiles:
        path = Path(repo.get("path") or "")
        root = repos.repo_root()
        # 只删除托管目录内的内容，防止路径被篡改后误删
        if path.exists() and root in path.resolve().parents:
            import shutil
            import stat

            def _force_remove(func, target, _exc):
                # git clone 出来的 .git 对象在 Windows 上是只读的，先清只读位再删
                try:
                    os.chmod(target, stat.S_IWRITE)
                except OSError:
                    pass
                func(target)

            shutil.rmtree(path, onexc=_force_remove, ignore_errors=False)
        with SessionLocal() as db:
            project = db.get(Project, pid)
            if project and (project.repo_path or "") == str(path):
                project.repo_path = ""
                db.commit()
    store.delete(repos.COLLECTION, repo_id)
    return ok(None)


def _rerun(kind: str):
    def runner(pid: str, payload: dict[str, Any], user_name: str, src: dict[str, Any]) -> dict[str, Any]:
        return task_runner.dispatch(
            pid, src.get("name") or "仓库任务", src.get("type") or "仓库", user_name,
            kind=kind, payload=payload,
        )

    return runner


task_service.register_rerunnable("repo_clone", _rerun("repo_clone"))
task_service.register_rerunnable("repo_sync", _rerun("repo_sync"))


def _onboard_executor(task: dict, report) -> str | None:
    from .. import import_pipeline
    payload = task.get("payload") or {}
    repo_id = str(payload.get("repoId") or "")
    report(10, "克隆完成，开始初始化")
    result = import_pipeline.run_onboard(task["projectId"], repo_id,
                                         generate_cases=bool(payload.get("generateCases", True)))
    done = sum(1 for s in result["steps"] if s["status"] == "成功")
    for i, s in enumerate(result["steps"]):
        report(10 + int(85 * (i + 1) / len(result["steps"])), f"{s['name']}：{s['status']}")
    return f"{result['status']}（{done}/{len(result['steps'])} 步）"


task_runner.register("repo_onboard", _onboard_executor)
task_service.register_rerunnable("repo_onboard", _rerun("repo_onboard"))