"""平台自身请求性能采集（row37 请求性能监控）。

与 ``perf/metrics.py`` 的区别：
- ``perf/metrics.py`` 聚合的是 k6 压测输出，回答「压测跑得怎么样」；
- 本模块采集平台自身每个 HTTP 请求的耗时/状态，回答「平台自己慢在哪」。

采集方式是 ASGI 中间件：只记录经过 ``/api/`` 的请求，按路由模板（而非原始 URL，
避免 ID 打散聚合）落 ``requestMetrics`` 集合，滚动保留最近 N 条，并按窗口现算
P50/P95/错误率，供前端「请求性能监控」页消费。

设计约束：
1. 中间件不能拖慢主链路 —— 采集异常一律吞掉，绝不影响响应；
2. 不能让 store 无限增长 —— 每写一条就裁剪到 ``MAX_SAMPLES``；
3. 不记录健康检查与静态资源，避免噪声淹没真实接口。
"""
from __future__ import annotations

import math
import time
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .logic import now_label, uid
from .store import store

COLLECTION = "requestMetrics"
MAX_SAMPLES = 2000
SLOW_THRESHOLD_MS = 800
# 不采集的路径前缀：探活、文档、静态资源
SKIP_PREFIXES = (
    "/healthz", "/health", "/docs", "/redoc", "/openapi.json",
    "/assets", "/static", "/favicon",
)
# 只在 /api 下采集（平台业务接口都在这里）
COLLECT_PREFIX = "/api"


def _route_template(scope: Scope) -> str:
    """取路由模板（``/api/v1/defects/{defect_id}``）而不是原始路径，避免 ID 打散聚合。

    坑：FastAPI 的 ``include_router(prefix="/api/v1")`` 不会写进 ``scope['root_path']``，
    ``route.path`` 只有子路由那一段（如 ``/admin/providers``）。所以要用原始请求路径
    反推前缀：``raw[: len(raw) - len(匹配到的后缀)]``。

    例：raw=``/api/v1/admin/audits/AUD-1``，route.path=``/admin/audits/{audit_id}``
    → 模板的静态前缀 ``/admin/audits/`` 在 raw 里出现的位置就是前缀长度。
    """
    route_path = getattr(scope.get("route"), "path", None)
    raw = str(scope.get("path") or "")
    if not route_path:
        return raw
    route_path = str(route_path)
    root = str(scope.get("root_path") or "")
    if root and route_path.startswith(root):
        return route_path
    # 用 route_path 里第一个路径参数之前的静态段，去 raw 里定位前缀
    static_head = route_path.split("{", 1)[0]
    if static_head and static_head in raw:
        prefix = raw[: raw.index(static_head)]
        return f"{prefix}{route_path}"
    # 兜底：无静态段可比时按路径段数对齐
    segments = route_path.strip("/").split("/")
    raw_segments = raw.strip("/").split("/")
    if len(raw_segments) >= len(segments):
        prefix = "/" + "/".join(raw_segments[: len(raw_segments) - len(segments)])
        return f"{prefix.rstrip('/')}{route_path}" if prefix != "/" else route_path
    return route_path


def _should_collect(path: str) -> bool:
    if not path.startswith(COLLECT_PREFIX):
        return False
    return not any(path.startswith(p) for p in SKIP_PREFIXES)


def record(sample: dict[str, Any]) -> None:
    """写入一条采样并裁剪。任何异常都吞掉——采集不能影响主流程。"""
    try:
        store.put(COLLECTION, sample["id"], sample)
        rows = store.all(COLLECTION)
        if len(rows) > MAX_SAMPLES:
            for old in rows[: len(rows) - MAX_SAMPLES]:
                store.delete(COLLECTION, old["id"])
    except Exception:  # noqa: BLE001
        pass


class RequestMetricsMiddleware:
    """ASGI 中间件：记录每个 /api 请求的耗时、状态码与路由模板。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path") or "")
        if not _should_collect(path):
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status_holder: dict[str, int] = {"status": 0}

        async def send_wrapper(message: Message) -> None:
            if message.get("type") == "http.response.start":
                status_holder["status"] = int(message.get("status", 0))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            try:
                record({
                    "id": uid("RM"),
                    "route": _route_template(scope),
                    "rawPath": path,
                    "method": str(scope.get("method") or ""),
                    "status": status_holder["status"],
                    "ms": elapsed_ms,
                    "at": now_label(),
                    "slow": elapsed_ms >= SLOW_THRESHOLD_MS,
                    "error": status_holder["status"] >= 400,
                })
            except Exception:  # noqa: BLE001
                pass


def _percentile(values: list[int], pct: float) -> int:
    """线性插值分位数（与 numpy.percentile 默认 linear 一致）。

    values 必须已排序。1..100 的 P50 = 50.5 → 51，P95 = 95.05 → 95。
    """
    if not values:
        return 0
    if len(values) == 1:
        return values[0]
    k = (len(values) - 1) * (pct / 100.0)
    low = int(math.floor(k))
    high = int(math.ceil(k))
    if low == high:
        return values[low]
    value = values[low] + (values[high] - values[low]) * (k - low)
    return int(math.floor(value + 0.5))


def _window_seconds(window: str) -> int:
    """把 '1h' / '30m' / '24h' / '7d' 解析成秒；非法值回落 1 小时。"""
    text = (window or "1h").strip().lower()
    unit = text[-1:]
    try:
        amount = int(text[:-1] or "1")
    except ValueError:
        return 3600
    factor = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit)
    if not factor:
        return 3600
    return max(60, min(amount * factor, 7 * 86400))


def _within(sample: dict[str, Any], since_ts: float) -> bool:
    """按 at 字段的秒级时间戳过滤。at 形如 '2026/12/11 23:45:10'。"""
    raw = str(sample.get("at") or "")
    try:
        from datetime import datetime
        return datetime.strptime(raw, "%Y/%m/%d %H:%M:%S").timestamp() >= since_ts
    except Exception:  # noqa: BLE001
        return True


def summary(window: str = "1h", pid: str | None = None) -> dict[str, Any]:
    """按路由聚合 P50/P95/错误率/慢请求数。"""
    seconds = _window_seconds(window)
    since = time.time() - seconds
    rows = [s for s in store.all(COLLECTION) if _within(s, since)]

    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        route = str(row.get("route") or row.get("rawPath") or "")
        method = str(row.get("method") or "")
        key = f"{method} {route}"
        bucket = buckets.setdefault(key, {
            "route": route, "method": method,
            "durations": [], "count": 0, "errors": 0, "slow": 0,
        })
        bucket["durations"].append(int(row.get("ms") or 0))
        bucket["count"] += 1
        if row.get("error"):
            bucket["errors"] += 1
        if row.get("slow"):
            bucket["slow"] += 1

    routes: list[dict[str, Any]] = []
    for bucket in buckets.values():
        durations = sorted(bucket["durations"])
        routes.append({
            "route": bucket["route"],
            "method": bucket["method"],
            "count": bucket["count"],
            "p50": _percentile(durations, 50),
            "p95": _percentile(durations, 95),
            "p99": _percentile(durations, 99),
            "avg": int(round(sum(durations) / len(durations))) if durations else 0,
            "max": durations[-1] if durations else 0,
            "errorRate": round(bucket["errors"] * 100 / bucket["count"], 1) if bucket["count"] else 0.0,
            "slowCount": bucket["slow"],
        })
    routes.sort(key=lambda r: r["p95"], reverse=True)

    total = len(rows)
    all_durations = sorted(int(r.get("ms") or 0) for r in rows)
    return {
        "window": window,
        "windowSeconds": seconds,
        "total": total,
        "routes": routes,
        "overall": {
            "p50": _percentile(all_durations, 50),
            "p95": _percentile(all_durations, 95),
            "p99": _percentile(all_durations, 99),
            "avg": int(round(sum(all_durations) / total)) if total else 0,
            "errorRate": round(sum(1 for r in rows if r.get("error")) * 100 / total, 1) if total else 0.0,
            "slowCount": sum(1 for r in rows if r.get("slow")),
            "slowThresholdMs": SLOW_THRESHOLD_MS,
        },
    }


def slow_requests(limit: int = 50) -> list[dict[str, Any]]:
    """最近的慢请求明细，按耗时倒序。"""
    rows = [s for s in store.all(COLLECTION) if int(s.get("ms") or 0) >= SLOW_THRESHOLD_MS]
    rows.sort(key=lambda s: int(s.get("ms") or 0), reverse=True)
    return rows[: max(1, min(limit, 200))]


def recent(limit: int = 50) -> list[dict[str, Any]]:
    """最近请求流水（按写入顺序倒序）。"""
    rows = store.all(COLLECTION)
    return list(reversed(rows))[: max(1, min(limit, 200))]


def clear() -> int:
    """清空采样（运维用）。"""
    rows = store.all(COLLECTION)
    for row in rows:
        store.delete(COLLECTION, row["id"])
    return len(rows)
