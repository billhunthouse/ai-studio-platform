"""运行时任务 API（地基一 W1）。

- GET  /tasks            当前项目的真实任务列表（新→旧）
- GET  /tasks/history    历史演示数据（taskHistory 种子，只读，将逐步退役）
- POST /tasks            登记一个任务记录（前端发起的动作由此创建真实记录）
- POST /tasks/{id}/finish    回写执行结果（前端跟踪的动作完成后调用）
- POST /tasks/{id}/cancel    取消：进行中 → 失败（result=已取消）；真正中断执行待 W2
- POST /tasks/{id}/retry     重试：仅支持登记了重放执行器的任务类型，否则 409
- DELETE /tasks/{id}         移除记录
- POST /tasks/clear-completed 清理全部已完成记录
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import tasks as task_service
from ..auth import get_current_user, project_editor_scope, project_scope
from ..models import User
from ..response import ok
from ..store import store

router = APIRouter()


class TaskCreate(BaseModel):
    name: str
    type: str = "生成"


class TaskFinish(BaseModel):
    ok: bool
    result: str | None = None


def must_task(task_id: str, pid: str) -> dict[str, Any]:
    task = task_service.get(pid, task_id)
    if not task:
        raise HTTPException(404, f"任务不存在: {task_id}")
    return task


@router.get("/tasks")
def list_runtime_tasks(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(task_service.list_tasks(pid))


@router.get("/tasks/history")
def list_task_history(pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(store.all("taskHistory", pid))


@router.post("/tasks/clear-completed")
def clear_completed(pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    return ok({"removed": task_service.clear_completed(pid)})


@router.get("/tasks/{task_id}")
def get_task(task_id: str, pid: str = Depends(project_scope)) -> dict[str, Any]:
    return ok(must_task(task_id, pid))


@router.post("/tasks")
def create_task(
    body: TaskCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return ok(task_service.create(pid, body.name, body.type, user.name))


@router.post("/tasks/{task_id}/finish")
def finish_task(
    task_id: str,
    body: TaskFinish,
    pid: str = Depends(project_editor_scope),
) -> dict[str, Any]:
    task = must_task(task_id, pid)
    if task.get("status") != task_service.STATUS_RUNNING:
        raise HTTPException(409, "任务已结束，无法重复回写")
    return ok(task_service.finish(task, body.ok, body.result))


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    task = must_task(task_id, pid)
    if task.get("status") != task_service.STATUS_RUNNING:
        raise HTTPException(409, "任务已结束")
    # W1 为同步执行，取消只能做状态标记；W2 执行器注册表落地后接入真实中断
    task_service.log(task, "用户取消")
    return ok(task_service.finish(task, False, "已取消"))


@router.post("/tasks/{task_id}/retry")
def retry_task(
    task_id: str,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    src = must_task(task_id, pid)
    runner = task_service.RERUNNABLE.get(src.get("kind") or "")
    if not runner or src.get("payload") is None:
        raise HTTPException(409, "该任务类型暂不支持重试（执行器接入后开放）")
    return ok(runner(pid, src["payload"], user.name, src))


@router.delete("/tasks/{task_id}")
def remove_task(task_id: str, pid: str = Depends(project_editor_scope)) -> dict[str, Any]:
    must_task(task_id, pid)
    store.delete(task_service.COLLECTION, task_id)
    return ok(None)
