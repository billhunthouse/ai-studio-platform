"""row36 InfluxDB 实时性能报告：健康 / 写入 / 查询 / 聚合。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..auth import ROLE_ADMIN, require_roles
from ..perf import influx
from ..response import ok

router = APIRouter(prefix="/perf/influx", dependencies=[Depends(require_roles(ROLE_ADMIN))])


class InfluxPoint(BaseModel):
    route: str = ""
    method: str = "GET"
    status: int = 200
    duration_ms: float = 0
    error: bool = False
    ts: int | None = None


class InfluxWrite(BaseModel):
    points: list[InfluxPoint] = Field(default_factory=list)
    scenario: str = ""
    runId: str = ""


@router.get("/health")
def influx_health() -> dict[str, Any]:
    """真实探测 InfluxDB 与 bucket；未配置也如实返回（enabled=false）。"""
    return ok(influx.health())


@router.post("/write")
def influx_write(body: InfluxWrite) -> dict[str, Any]:
    """把采样点写入 InfluxDB（运维/集成用；平台正常链路在 runner 里自动写）。"""
    if not body.points:
        raise HTTPException(400, "points 不能为空")
    result = influx.write_metrics(
        [p.model_dump() for p in body.points],
        scenario=body.scenario,
        run_id=body.runId,
    )
    if not result.get("ok"):
        return ok(result)  # 不抛 500：如实返回 ok=false 与原因
    return ok(result)


@router.get("/series")
def influx_series(
    window: str = Query("-15m", description="Flux 相对时间，如 -15m / -1h / -24h"),
    limit: int = Query(1000, ge=1, le=10000),
) -> dict[str, Any]:
    """查原始指标序列。"""
    return ok(influx.query_series(window, limit))


@router.get("/summary")
def influx_summary(
    window: str = Query("-15m", description="Flux 相对时间，如 -15m / -1h / -24h"),
) -> dict[str, Any]:
    """按 route + status 聚合 P50/P95/P99、错误率、请求数。"""
    return ok(influx.query_summary(window))


@router.get("/range")
def influx_range(
    start: str | None = Query(None, description="ISO8601 起始时间"),
    end: str | None = Query(None, description="ISO8601 结束时间"),
) -> dict[str, Any]:
    """按绝对时间范围查（前端选时间段用）。"""
    def parse(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise HTTPException(400, f"时间格式不合法：{value}") from exc

    return ok(influx.query_range(parse(start), parse(end)))
