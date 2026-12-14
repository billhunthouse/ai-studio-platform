"""Read subscription windows from the signed-in local Codex app server."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

from .config import settings


class QuotaUnavailable(Exception):
    pass


async def read_limits() -> dict:
    process = await asyncio.create_subprocess_exec(
        settings.codex_quota_cli, "app-server", "--listen", "stdio://",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=1024 * 1024,
    )

    async def rpc(request_id: int, method: str, params: dict) -> dict:
        request = {"id": request_id, "method": method, "params": params}
        process.stdin.write((json.dumps(request) + "\n").encode())
        await process.stdin.drain()
        while line := await process.stdout.readline():
            message = json.loads(line)
            if message.get("id") == request_id:
                if isinstance(message.get("result"), dict):
                    return message["result"]
                break
        raise QuotaUnavailable("Codex 未返回订阅额度，请确认本机 Codex 已登录。")

    try:
        async with asyncio.timeout(15):
            await rpc(1, "initialize", {"clientInfo": {"name": "ai_studio_quota", "version": "1"}})
            process.stdin.write(b'{"method":"initialized"}\n')
            return await rpc(2, "account/rateLimits/read", {})
    finally:
        if process.returncode is None:
            try:
                process.terminate()
                await asyncio.wait_for(process.wait(), 2)
            except TimeoutError:
                process.kill()
            except ProcessLookupError:
                pass
        await process.wait()


def summarize(data: dict, account_id: str) -> dict:
    if not account_id or data.get("accountId") != account_id:
        raise QuotaUnavailable("本机 Codex 登录身份与绑定的订阅账号不一致。")
    buckets = data.get("rateLimitsByLimitId") or {"codex": data.get("rateLimits")}
    windows = []
    for key, bucket in buckets.items():
        if not isinstance(bucket, dict):
            continue
        for slot in ("primary", "secondary"):
            window = bucket.get(slot) or {}
            used = window.get("usedPercent")
            if type(used) not in (int, float) or not 0 <= used <= 100:
                continue
            windows.append({
                "bucket": bucket.get("limitName") or key, "slot": slot,
                "used": used, "remaining": 100 - used,
                "minutes": window.get("windowDurationMins"), "resetsAt": window.get("resetsAt"),
            })
    if not windows:
        raise QuotaUnavailable("当前订阅未返回可展示的额度窗口。")
    standard = buckets.get("codex") or data.get("rateLimits") or {}
    return {"windows": windows, "plan": standard.get("planType"), "checkedAt": datetime.now(UTC).isoformat()}


_lock = asyncio.Lock()
_cached: tuple[str, float, dict[str, Any]] | None = None


async def subscription_quota() -> dict:
    global _cached
    async with _lock:
        account = settings.codex_quota_account_id
        if _cached and _cached[0] == account and time.monotonic() < _cached[1]:
            return _cached[2]
        try:
            result = summarize(await read_limits(), account)
        except (OSError, TimeoutError, ValueError) as exc:
            raise QuotaUnavailable("暂时无法读取本机 Codex 额度，请稍后刷新。") from exc
        _cached = (account, time.monotonic() + 30, result)
        return result
