"""row37 请求性能监控：平台自身接口耗时聚合、慢请求、实时流水。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from .. import request_metrics
from ..auth import ROLE_ADMIN, require_roles
from ..response import ok

router = APIRouter(prefix="/metrics", dependencies=[Depends(require_roles(ROLE_ADMIN))])


@router.get("/requests/summary")
def requests_summary(
    window: str = Query("1h", description="时间窗口，如 30m / 1h / 24h / 7d"),
) -> dict[str, Any]:
    """按路由聚合 P50/P95/P99、错误率与慢请求数，按 p95 倒序。"""
    return ok(request_metrics.summary(window))


@router.get("/requests/slow")
def requests_slow(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    """超过慢请求阈值的明细，按耗时倒序。"""
    data = request_metrics.slow_requests(limit)
    return ok({"items": data, "thresholdMs": request_metrics.SLOW_THRESHOLD_MS, "count": len(data)})


@router.get("/requests/recent")
def requests_recent(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    """最近请求流水，便于排查「刚才那次为什么慢」。"""
    return ok({"items": request_metrics.recent(limit)})


@router.post("/requests/clear")
def requests_clear() -> dict[str, Any]:
    """清空采样（运维动作，走审计中间件会留痕）。"""
    return ok({"cleared": request_metrics.clear()})
