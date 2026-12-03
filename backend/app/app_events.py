"""App 执行事件通道：线程安全的 SSE 发布/订阅（内存态，服务重启后不保留）。

执行器位于后台线程，SSE 端点位于事件循环；publish 用 call_soon_threadsafe 跨线程投递。
历史事件保留在内存，订阅时先回放，避免「先执行后打开页面」丢事件。
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import defaultdict
from typing import Any, AsyncIterator

_lock = threading.Lock()
_history: dict[str, list[dict[str, Any]]] = defaultdict(list)
_subs: dict[str, list[asyncio.Queue]] = defaultdict(list)
_loops: dict[str, asyncio.AbstractEventLoop] = {}
MAX_HISTORY = 500


def publish(run_id: str, event: dict[str, Any]) -> None:
    payload = {**event, "runId": run_id, "at": time.strftime("%H:%M:%S")}
    with _lock:
        bucket = _history[run_id]
        bucket.append(payload)
        if len(bucket) > MAX_HISTORY:
            del bucket[:-MAX_HISTORY]
        targets = list(_subs.get(run_id, []))
        loop = _loops.get(run_id)
    if loop and not loop.is_closed():
        for queue in targets:
            loop.call_soon_threadsafe(_put, queue, payload)


def _put(queue: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


def history(run_id: str) -> list[dict[str, Any]]:
    with _lock:
        return list(_history.get(run_id, []))


async def stream(run_id: str) -> AsyncIterator[dict[str, Any]]:
    queue: asyncio.Queue = asyncio.Queue(maxsize=500)
    loop = asyncio.get_running_loop()
    with _lock:
        _loops[run_id] = loop
        backlog = list(_history.get(run_id, []))
        _subs[run_id].append(queue)
    try:
        for event in backlog:
            yield event
            if event.get("type") in ("done", "error"):
                return
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield {"type": "heartbeat", "runId": run_id, "at": time.strftime("%H:%M:%S")}
                continue
            yield event
            if event.get("type") in ("done", "error"):
                return
    finally:
        with _lock:
            if queue in _subs.get(run_id, []):
                _subs[run_id].remove(queue)
