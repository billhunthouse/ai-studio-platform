"""执行器注册表与后台派发（地基一 W2）。

模型：
- 执行器按任务 kind 注册：``register(kind, fn)``，fn(task, report) -> 结果说明（str|None）。
- ``dispatch`` 创建任务记录后在后台线程执行，任务状态全程落库（tasks 集合），
  前端经轮询看到进度推进；执行结束回写成功/失败与结果说明。
- ``report`` 回调：执行器上报进度（progress 保留 10~99 区间，100 由完成时写入）并可选记日志。
- 服务重启时 ``mark_interrupted`` 把残留的「进行中」任务标记为失败（result=服务重启中断），
  进程内线程无法跨重启存活，如实标记而非假装仍在运行。
- 暂停（协作式）：``request_cancel`` 登记 task_id，执行器下次调用 ``report`` 时抛
  ``TaskCancelled``，runner 捕获后标记「已暂停」。Python 线程无法安全强杀，故在检查点
  停止而非中断系统调用；检查点粒度由执行器决定（批量评估为每条完成处）。
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from . import tasks as task_service
from .store import store

ExecutorFn = Callable[..., str | None]  # fn(task, report) -> 结果说明

EXECUTORS: dict[str, ExecutorFn] = {}


class TaskCancelled(Exception):
    """执行器在检查点感知到暂停请求时抛出，由 runner 标记为「已暂停」。"""


# 用户请求暂停的任务 id 集合（进程内；配合任务记录落库，重启后由 mark_interrupted 清理）
_cancelled: set[str] = set()
_cancel_lock = threading.Lock()


def request_cancel(task_id: str) -> None:
    """登记暂停请求；执行器下一次 report 检查点即停止推进。"""
    with _cancel_lock:
        _cancelled.add(task_id)


def is_cancelled(task_id: str) -> bool:
    with _cancel_lock:
        return task_id in _cancelled


def clear_cancel(task_id: str) -> None:
    with _cancel_lock:
        _cancelled.discard(task_id)

# 全局并发上限（地基一 W4）：UI 批量等重执行器共用槽位，防止浏览器/HTTP 并发打满本机。
# 槽位不足时任务排队等待（日志可见），不被拒绝。
MAX_CONCURRENT_TASKS = 2
_slots = threading.BoundedSemaphore(MAX_CONCURRENT_TASKS)


def register(kind: str, fn: ExecutorFn) -> None:
    EXECUTORS[kind] = fn


def has_executor(kind: str) -> bool:
    return kind in EXECUTORS


def dispatch(
    pid: str,
    name: str,
    type_: str,
    trigger: str,
    *,
    kind: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """创建任务记录并后台执行；返回任务记录（调用方应立即返回给前端）。"""
    executor = EXECUTORS.get(kind)
    if not executor:
        raise ValueError(f"执行器未注册: {kind}")
    task = task_service.create(pid, name, type_, trigger, kind=kind, payload=payload)

    def report(progress: int, message: str | None = None, runtime: dict[str, Any] | None = None) -> None:
        # 暂停检查点：用户请求暂停后，执行器下一次上报进度就中断推进
        if is_cancelled(task["id"]):
            raise TaskCancelled("用户请求暂停")
        latest = task_service.get(pid, task["id"])
        if not latest:  # 记录被用户移除，放弃推进
            return
        if runtime:
            task_service.set_runtime(latest, runtime)
        task_service.set_progress(latest, progress)
        if message:
            task_service.log(latest, message)

    def runner() -> None:
        latest = task_service.get(pid, task["id"])
        if not latest:
            return
        if not _slots.acquire(blocking=False):
            task_service.log(latest, f"等待执行槽位（全局并发上限 {MAX_CONCURRENT_TASKS}）")
            _slots.acquire()
        try:
            result = executor(latest, report)
            finished = task_service.get(pid, task["id"])
            if not finished:
                return
            # 执行器可提供最终output，runtime/logs必须使用逐步回调写入的最新记录。
            if "output" in latest:
                finished["output"] = latest["output"]
            if is_cancelled(task["id"]) or finished.get("status") == task_service.STATUS_PAUSED:
                task_service.pause(finished)
            else:
                task_service.finish(finished, True, result)
        except TaskCancelled:
            interrupted = task_service.get(pid, task["id"])
            if interrupted:
                task_service.pause(interrupted)
        except Exception as exc:  # noqa: BLE001 —— 任何失败保留最新步骤记录再收尾
            failed = task_service.get(pid, task["id"])
            if failed:
                task_service.finish(failed, False, f"{type(exc).__name__}: {exc}")
        finally:
            _slots.release()
            clear_cancel(task["id"])

    threading.Thread(target=runner, name=f"task-{task['id']}", daemon=True).start()
    return task


def mark_interrupted() -> int:
    """启动时清扫：仍处于「进行中」的任务标记为失败（进程重启即执行中断）。"""
    count = 0
    for task in store.all(task_service.COLLECTION):
        if task.get("status") == task_service.STATUS_RUNNING:
            task_service.log(task, "服务重启，执行中断")
            task_service.finish(task, False, "服务重启中断")
            count += 1
    return count
