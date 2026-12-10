"""运行时任务服务：任务记录的创建、推进与收尾（地基一 W1）。

任务集合为 ``tasks``（JSONB 文档存储），字段与前端 Task 类型对齐：
id / projectId / name / type / progress / status / trigger / startedAt / finishedAt / logs / result。

设计约定：
1. 状态口径沿用前端四态「进行中 / 已完成 / 失败 / 已暂停」；用户暂停记为「已暂停」。
2. 同步执行的动作用 ``record`` 包裹：先落任务记录（进行中），执行结束回写成功/失败，
   任务记录即真实执行轨迹，不再由前端模拟进度。
3. 带 kind + payload 的任务支持服务端重试：执行方在 ``RERUNNABLE`` 注册重放函数，
   未注册的类型重试返回 409（诚实拒绝，不假跑）。
4. 暂停是协作式的：`task_runner.request_cancel` 置位后，executor 在检查点感知并停止；
   ``pause()`` 只改状态与结果，不伪造进度，也不假装后台线程已被强杀。
"""
from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

from fastapi import HTTPException

from .store import store

COLLECTION = "tasks"
MAX_TASKS = 100  # 每个项目最多保留的任务条数（超出后清理最旧的已完成记录）

STATUS_RUNNING = "进行中"
STATUS_DONE = "已完成"
STATUS_FAILED = "失败"
STATUS_PAUSED = "已暂停"

T = TypeVar("T")

# kind → 重放函数(pid, payload, user_name, src_task) -> 新任务记录
RERUNNABLE: dict[str, Callable[..., dict[str, Any]]] = {}


def register_rerunnable(kind: str, runner: Callable[..., dict[str, Any]]) -> None:
    RERUNNABLE[kind] = runner


def _clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


def _stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _prune(pid: str) -> None:
    tasks = store.all(COLLECTION, pid)
    if len(tasks) <= MAX_TASKS:
        return
    finished = [t for t in tasks if t.get("status") != STATUS_RUNNING]
    for task in finished[: len(tasks) - MAX_TASKS]:
        store.delete(COLLECTION, task["id"])


def create(
    pid: str,
    name: str,
    type_: str,
    trigger: str,
    *,
    kind: str | None = None,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    task: dict[str, Any] = {
        "id": f"T-{int(time.time() * 1000)}-{secrets.token_hex(2)}",
        "projectId": pid,
        "name": name,
        "type": type_,
        "progress": 10,
        "status": STATUS_RUNNING,
        "trigger": trigger,
        "startedAt": _stamp(),
        "logs": [f"[{_clock()}] 任务已创建，开始执行"],
    }
    if kind:
        task["kind"] = kind
    if payload is not None:
        task["payload"] = payload
    store.put(COLLECTION, task["id"], task)
    _prune(pid)
    return task


def get(pid: str, task_id: str) -> dict[str, Any] | None:
    return store.get(COLLECTION, task_id, pid)


def list_tasks(pid: str) -> list[dict[str, Any]]:
    # store.all 按创建顺序（seq）升序；界面需要最新在前
    return list(reversed(store.all(COLLECTION, pid)))


def log(task: dict[str, Any], message: str) -> None:
    task["logs"] = [*task.get("logs", []), f"[{_clock()}] {message}"]
    store.put(COLLECTION, task["id"], task)


def set_progress(task: dict[str, Any], progress: int) -> None:
    task["progress"] = max(0, min(99, progress))
    store.put(COLLECTION, task["id"], task)


def set_runtime(task: dict[str, Any], fields: dict[str, Any]) -> None:
    """合并写入结构化运行时状态（如批量执行的 index/total/current），供轮询接口读取。"""
    task["runtime"] = {**task.get("runtime", {}), **fields}
    store.put(COLLECTION, task["id"], task)


def finish(task: dict[str, Any], success: bool, result: str | None = None) -> dict[str, Any]:
    task["status"] = STATUS_DONE if success else STATUS_FAILED
    task["progress"] = 100 if success else task.get("progress", 0)
    task["finishedAt"] = _stamp()
    if result:
        task["result"] = result
    task["logs"] = [
        *task.get("logs", []),
        f"[{_clock()}] {'任务完成' if success else '任务失败'}{('：' + result) if result else ''}",
    ]
    store.put(COLLECTION, task["id"], task)
    # 事件回调（批次 4）：任务完成/失败触发订阅的 Webhook，失败不影响主流程
    from . import webhooks

    webhooks.dispatch(
        task.get("projectId", ""),
        "任务完成" if success else "任务失败",
        {"taskId": task["id"], "name": task.get("name"), "type": task.get("type"), "result": result},
    )
    return task


def pause(task: dict[str, Any], reason: str = "用户已暂停") -> dict[str, Any]:
    """把进行中任务标记为「已暂停」：进度保留、不补 100，如实记录停止点。"""
    task["status"] = STATUS_PAUSED
    task["finishedAt"] = _stamp()
    task["result"] = reason
    task["logs"] = [
        *task.get("logs", []),
        f"[{_clock()}] 任务已暂停：{reason}",
    ]
    store.put(COLLECTION, task["id"], task)
    return task


def record_with_task(
    pid: str,
    name: str,
    type_: str,
    trigger: str,
    fn: Callable[[dict[str, Any]], T],
    *,
    kind: str | None = None,
    payload: dict[str, Any] | None = None,
    describe: Callable[[T], str | None] | None = None,
) -> tuple[T, dict[str, Any]]:
    """同步执行 fn 并把结果写回任务记录，返回 (结果, 任务记录)。

    fn 抛出的异常（含 HTTPException）在标记任务失败后原样抛出，调用方行为不变。
    """
    task = create(pid, name, type_, trigger, kind=kind, payload=payload)
    try:
        result = fn(task)
    except HTTPException as exc:
        finish(task, False, str(exc.detail))
        raise
    except Exception as exc:  # noqa: BLE001 —— 任何失败都要如实落记录再抛出
        finish(task, False, f"{type(exc).__name__}: {exc}")
        raise
    finish(task, True, describe(result) if describe else None)
    return result, task


def record(
    pid: str,
    name: str,
    type_: str,
    trigger: str,
    fn: Callable[[dict[str, Any]], T],
    *,
    kind: str | None = None,
    payload: dict[str, Any] | None = None,
    describe: Callable[[T], str | None] | None = None,
) -> T:
    """同 record_with_task，仅返回执行结果。"""
    result, _ = record_with_task(pid, name, type_, trigger, fn, kind=kind, payload=payload, describe=describe)
    return result


def clear_completed(pid: str) -> int:
    done = [t for t in store.all(COLLECTION, pid) if t.get("status") == STATUS_DONE]
    for task in done:
        store.delete(COLLECTION, task["id"])
    return len(done)
