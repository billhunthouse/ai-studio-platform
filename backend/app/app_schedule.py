"""App 用例定时回归：按 cron 把选中的用例依次提交到指定设备执行。

复用 scheduler.cron_matches（标准 5 段）。到点后在后台线程里逐条执行：等设备空闲 →
start_run → 等该 run 结束（或超时）→ 下一条，避免同一台设备并发冲突。
去重：lastScheduleAt 落库到分钟，同一分钟不重复触发（重启也不重发）。
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any

from . import scheduler
from .store import store

logger = logging.getLogger("ai-test-platform.app-schedule")

COLLECTION = "appSchedules"
_WAIT_DEVICE_SECONDS = 900
_WAIT_RUN_SECONDS = 600


def _device_idle(device_id: str) -> bool:
    dev = store.get("devices", device_id) or {}
    return dev.get("status") == "在线" and dev.get("occupancy") != "执行中"


def _wait_device(device_id: str, timeout: int = _WAIT_DEVICE_SECONDS) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _device_idle(device_id):
            return True
        time.sleep(3)
    return False


def _wait_run(run_id: str, timeout: int = _WAIT_RUN_SECONDS) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = store.get("appRuns", run_id) or {}
        status = run.get("status")
        if status in ("已完成", "失败"):
            return str(run.get("result") or status)
        time.sleep(2)
    return "超时"


def _run_schedule(sched_id: str) -> None:
    from .routers.app_runner import StartBody, start_run

    sched = store.get(COLLECTION, sched_id) or {}
    pid = str(sched.get("projectId") or "")
    device_id = str(sched.get("deviceId") or "")
    results: list[dict[str, Any]] = []
    for cid in sched.get("caseIds") or []:
        if not _wait_device(device_id):
            results.append({"caseId": cid, "result": "设备长时间不可用"})
            break
        try:
            res = start_run(StartBody(caseId=cid, deviceId=device_id, mode=sched.get("mode") or "auto",
                                      root=bool(sched.get("root")), resetAppData=bool(sched.get("resetAppData"))), pid)
            run_id = str((res.get("data") or {}).get("run", {}).get("id") or "")
            outcome = _wait_run(run_id) if run_id else "未创建执行记录"
            results.append({"caseId": cid, "runId": run_id, "result": outcome})
        except Exception as exc:  # noqa: BLE001 —— 单条失败继续下一条
            results.append({"caseId": cid, "result": f"{type(exc).__name__}: {exc}"})
    sched = store.get(COLLECTION, sched_id) or sched
    sched["lastFinishedAt"] = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
    sched["lastResults"] = results
    store.put(COLLECTION, sched_id, sched)


def tick(moment: datetime | None = None) -> list[str]:
    """扫描 appSchedules，到点且启用的触发一次后台执行。返回触发过的 schedule id。"""
    now = moment or datetime.now()
    minute_key = now.strftime("%Y%m%d%H%M")
    fired: list[str] = []
    for sched in store.all(COLLECTION):
        if not sched.get("enabled"):
            continue
        cron = str(sched.get("cron") or "").strip()
        if not cron or not scheduler.cron_matches(cron, now):
            continue
        if sched.get("lastScheduleAt") == minute_key:
            continue
        pid = str(sched.get("projectId") or "")
        device_id = str(sched.get("deviceId") or "")
        if not device_id:
            online = [d for d in store.all("devices", pid)
                      if d.get("status") == "在线" and d.get("occupancy") != "执行中" and not d.get("isDemo")]
            device_id = str(online[0]["id"]) if online else ""
        if not device_id:
            sched["lastError"] = "没有可用设备"
            sched["lastScheduleAt"] = minute_key
            store.put(COLLECTION, sched["id"], sched)
            continue
        sched["lastScheduleAt"] = minute_key
        sched["lastTriggeredAt"] = now.strftime("%Y/%m/%d %H:%M:%S")
        sched["deviceId"] = device_id
        store.put(COLLECTION, sched["id"], sched)
        threading.Thread(target=_run_schedule, args=(sched["id"],), daemon=True).start()
        fired.append(sched["id"])
        logger.info("App 定时回归 %s 已触发", sched["id"])
    return fired
