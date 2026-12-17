"""轻量定时调度（地基一 W4）：按套件 cron 表达式周期派发真实执行任务。

设计约束：
- 进程内守护线程，每 30s 唤醒一次；适用于当前单实例部署（多实例需外迁调度器）。
- cron 支持标准 5 段（分 时 日 月 周）：`*`、`*/n`、单值、列表 `a,b`、区间 `a-b`、`a-b/n`；
  周日可用 0 或 7；「日 + 周」同时受限时按 cron 惯例取并集。
- 去重：suite.lastScheduleAt 落库到分钟，同一分钟不重复派发，服务重启也不会重发。
- 并发保护：同一套件有进行中的执行任务时跳过本次；全局并发上限由 task_runner 槽位控制。
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime

from . import task_runner, tasks as task_service
from .store import store

logger = logging.getLogger("ai-test-platform.scheduler")

_INTERVAL_SECONDS = 30
_stop = threading.Event()


def _parse_field(field: str, lo: int, hi: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            part, step_raw = part.split("/", 1)
            step = max(1, int(step_raw))
        if part == "*":
            start, end = lo, hi
        elif "-" in part:
            start_raw, end_raw = part.split("-", 1)
            start, end = int(start_raw), int(end_raw)
        else:
            start = end = int(part)
        values.update(range(start, end + 1, step))
    return {v for v in values if lo <= v <= hi}


def cron_matches(expr: str, moment: datetime) -> bool:
    """标准 5 段 cron 匹配；表达式非法返回 False 并记日志。"""
    parts = expr.split()
    if len(parts) != 5:
        return False
    try:
        minutes = _parse_field(parts[0], 0, 59)
        hours = _parse_field(parts[1], 0, 23)
        dom = _parse_field(parts[2], 1, 31)
        months = _parse_field(parts[3], 1, 12)
        dow = _parse_field(parts[4].replace("7", "0"), 0, 6)
    except ValueError:
        logger.warning("套件 cron 表达式非法：%r", expr)
        return False
    if moment.minute not in minutes or moment.hour not in hours or moment.month not in months:
        return False
    dom_restricted = parts[2] != "*"
    dow_restricted = parts[4] != "*"
    cron_dow = (moment.weekday() + 1) % 7  # cron 周日=0
    if dom_restricted and dow_restricted:
        return moment.day in dom or cron_dow in dow
    return moment.day in dom and cron_dow in dow


def _suite_has_running_task(pid: str, suite_id: str) -> bool:
    return any(
        t.get("kind") == "api_suite_run"
        and (t.get("payload") or {}).get("suiteId") == suite_id
        and t.get("status") == task_service.STATUS_RUNNING
        for t in task_service.list_tasks(pid)
    )


def tick(moment: datetime | None = None) -> list[str]:
    """扫描全部套件，对到期的派发真实执行任务。返回派发的任务 ID 列表（可测）。"""
    now = moment or datetime.now()
    minute_key = now.strftime("%Y%m%d%H%M")
    dispatched: list[str] = []
    for suite in store.all("suites"):
        if suite.get("status") != "启用":
            continue
        cron = (suite.get("cron") or "").strip()
        if not cron or not cron_matches(cron, now):
            continue
        if suite.get("lastScheduleAt") == minute_key:
            continue
        pid = suite.get("projectId") or ""
        if _suite_has_running_task(pid, suite["id"]):
            logger.info("套件 %s 有进行中的执行，跳过本次调度", suite["id"])
            continue
        try:
            task = task_runner.dispatch(
                pid,
                f"套件定时执行 · {suite.get('name', suite['id'])}",
                "测试执行",
                "定时调度",
                kind="api_suite_run",
                payload={"suiteId": suite["id"]},
            )
        except Exception:  # noqa: BLE001 —— 单个套件失败不影响其他套件
            logger.exception("套件 %s 调度派发失败", suite["id"])
            continue
        suite["lastScheduleAt"] = minute_key
        store.put("suites", suite["id"], suite)
        dispatched.append(task["id"])
        logger.info("套件 %s 定时执行已派发任务 %s", suite["id"], task["id"])
    return dispatched


def _loop() -> None:
    while not _stop.is_set():
        try:
            tick()
        except Exception:  # noqa: BLE001 —— 调度循环永不退出
            logger.exception("调度 tick 异常")
        try:
            from . import app_schedule
            app_schedule.tick()
        except Exception:  # noqa: BLE001 —— App 定时回归失败不影响套件调度
            logger.exception("App 定时回归 tick 异常")
        _stop.wait(_INTERVAL_SECONDS)


def start() -> None:
    """在应用启动时调用（main.py lifespan）。"""
    threading.Thread(target=_loop, name="suite-scheduler", daemon=True).start()
