"""InfluxDB 2.x 实时性能报告（row36 补 InfluxDB 集成）。

平台原有 ``perf/metrics.py`` 聚合 k6 的 ``--out json`` 流式输出（进程内存），
结束即丢。本模块补上 InfluxDB 持久化：

- ``enabled()``      —— 配置是否齐全（url / token / org / bucket）；
- ``health()``       —— 真实探测 InfluxDB /health 与 bucket 是否存在；
- ``write_metrics()``—— 把 k6 实时采样点写进 InfluxDB Line Protocol；
- ``query_series()`` —— Flux 查询指定时间窗内的指标序列；
- ``query_summary()``—— 按 route/scenario 聚合 P50/P95/P99、错误率、TPS。

设计要点：
1. 不引入 influxdb-client 依赖 —— 用标准库 urllib 直连 HTTP API，
   避免给平台加重量级依赖；
2. 采集失败不影响主流程 —— 所有写操作吞异常，记 lastError；
3. 配置来自 Settings（pydantic-settings 已读 .env），不可用就如实报 disabled；
4. bucket/org 用环境变量覆盖，便于多环境部署。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any

from ..config import settings

MEASUREMENT = "perf_request"
DEFAULT_BUCKET = "perf-metrics"
DEFAULT_ORG = "ai-studio"


def _config() -> dict[str, str]:
    """配置优先级：环境变量 > Settings > 默认值。"""
    return {
        "url": (os.getenv("INFLUXDB_URL") or getattr(settings, "influxdb_url", "") or
                "http://127.0.0.1:8086").rstrip("/"),
        "token": os.getenv("INFLUXDB_TOKEN") or getattr(settings, "influxdb_token", "") or "",
        "org": os.getenv("INFLUXDB_ORG") or getattr(settings, "influxdb_org", "") or DEFAULT_ORG,
        "bucket": (os.getenv("INFLUXDB_BUCKET") or getattr(settings, "influxdb_bucket", "") or
                   DEFAULT_BUCKET),
    }


def _request(method: str, path: str, *, body: bytes | None = None,
             content_type: str = "application/json") -> tuple[int, str]:
    cfg = _config()
    headers = {"Accept": "application/json"}
    if cfg["token"]:
        headers["Authorization"] = f"Token {cfg['token']}"
    if body is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(
        cfg["url"] + path, data=body, headers=headers, method=method)
    # 显式绕代理：InfluxDB 通常是内网服务
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def enabled() -> bool:
    """配置齐全才算可用（url 有默认值，关键是 token）。"""
    cfg = _config()
    return bool(cfg["url"] and cfg["token"] and cfg["org"] and cfg["bucket"])


def health() -> dict[str, Any]:
    """真实探测 InfluxDB：/health + bucket 是否存在。"""
    cfg = _config()
    result: dict[str, Any] = {
        "enabled": enabled(),
        "url": cfg["url"],
        "org": cfg["org"],
        "bucket": cfg["bucket"],
        "status": "down",
        "bucketExists": False,
        "latencyMs": 0,
        "error": "",
    }
    started = time.perf_counter()
    code, body = _request("GET", "/health")
    result["latencyMs"] = int((time.perf_counter() - started) * 1000)
    if code != 200:
        result["error"] = f"health HTTP {code}: {body[:120]}"
        return result
    try:
        status = json.loads(body).get("status", "")
    except json.JSONDecodeError:
        status = ""
    result["status"] = status or ("pass" if code == 200 else "down")

    code, bucket_body = _request(
        "GET", f"/api/v2/buckets?org={urllib.parse.quote(cfg['org'])}")
    if code == 200:
        try:
            buckets = json.loads(bucket_body).get("buckets") or []
            result["bucketExists"] = any(
                b.get("name") == cfg["bucket"] for b in buckets)
        except json.JSONDecodeError:
            pass
    elif enabled():
        result["error"] = f"bucket 查询 HTTP {code}: {bucket_body[:120]}"
    return result


def write_metrics(points: list[dict[str, Any]], *, scenario: str = "",
                  run_id: str = "") -> dict[str, Any]:
    """把采样点写成 InfluxDB Line Protocol 并 POST 到 /api/v2/write。

    ``points`` 每项支持 ``route`` / ``method`` / ``status`` / ``duration_ms`` /
    ``error`` 字段。失败吞异常，如实返回 ok=false 与 error。
    """
    if not enabled():
        return {"ok": False, "reason": "InfluxDB 未配置（INFLUXDB_TOKEN 等）", "written": 0}
    cfg = _config()
    lines: list[str] = []
    now_ns = int(time.time() * 1e9)
    for index, point in enumerate(points):
        tags = [
            f"scenario={_lp_escape(scenario or 'unknown')}",
            f"run_id={_lp_escape(run_id or 'unknown')}",
            f"method={_lp_escape(str(point.get('method') or 'GET'))}",
            f"status={_lp_escape(str(point.get('status') or 200))}",
            f"route={_lp_escape(str(point.get('route') or ''))}",
        ]
        duration = _num(point.get("duration_ms") or point.get("ms") or 0)
        fields = [
            f"duration_ms={duration}",
            f"error={1 if point.get('error') else 0}i",
        ]
        ts = int(point.get("ts") or (now_ns + index))
        lines.append(f"{MEASUREMENT},{','.join(tags)} {','.join(fields)} {ts}")

    body = "\n".join(lines).encode("utf-8")
    path = (f"/api/v2/write?org={urllib.parse.quote(cfg['org'])}"
            f"&bucket={urllib.parse.quote(cfg['bucket'])}&precision=ns")
    code, text = _request("POST", path, body=body, content_type="text/plain; charset=utf-8")
    ok = 200 <= code < 300
    return {"ok": ok, "written": len(lines) if ok else 0,
            "status": code, "error": "" if ok else text[:200]}


def _lp_escape(text: str) -> str:
    """Line Protocol tag 值转义：空格 / 逗号 / 等号。"""
    return str(text).replace(" ", "\\ ").replace(",", "\\,").replace("=", "\\=")


def _num(value: Any) -> str:
    """字段数值：整数用 i 后缀，浮点原样。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "0"
    if number.is_integer():
        return f"{int(number)}i"
    return f"{number}"


def query_series(window: str = "-15m", limit: int = 1000) -> dict[str, Any]:
    """Flux 查询指定时间窗内的原始序列。

    ``window`` 是 Flux 的相对时间语法（``-15m`` / ``-1h`` / ``-24h``）。
    """
    if not enabled():
        return {"ok": False, "reason": "InfluxDB 未配置", "items": []}
    cfg = _config()
    flux = (
        f'from(bucket: "{cfg["bucket"]}") '
        f'|> range(start: {window}) '
        f'|> filter(fn: (r) => r._measurement == "{MEASUREMENT}") '
        f'|> limit(n: {max(1, min(limit, 10000))})'
    )
    code, csv = _query_flux(flux)
    if code != 200:
        return {"ok": False, "status": code, "error": csv[:200], "items": []}
    rows = _parse_flux_csv(csv)
    return {"ok": True, "items": rows, "count": len(rows), "window": window}


def query_summary(window: str = "-15m") -> dict[str, Any]:
    """按 route + status 聚合：P50/P95/P99、错误数、请求数。

    Flux 的 ``aggregateWindow`` 与 ``quantile`` 在 2.x 上稳定可用；为了不依赖
    具体版本行为，这里拉回原始点后在 Python 侧算分位数（与 request_metrics 一致）。
    """
    data = query_series(window, limit=10000)
    if not data.get("ok"):
        return {**data, "routes": [], "total": 0}
    items = data["items"]
    buckets: dict[str, dict[str, Any]] = {}
    for row in items:
        route = str(row.get("route") or "")
        status = str(row.get("status") or "")
        key = f"{route}|{status}"
        bucket = buckets.setdefault(key, {
            "route": route, "status": status, "durations": [], "errors": 0, "count": 0,
        })
        # 解析器已把 _field/_value 合并成 duration_ms / error 字段
        try:
            bucket["durations"].append(float(row.get("duration_ms") or 0))
        except (TypeError, ValueError):
            pass
        try:
            bucket["errors"] += int(float(row.get("error") or 0))
        except (TypeError, ValueError):
            bucket["errors"] += 1 if row.get("error") in (True, "true", "1") else 0
        bucket["count"] += 1

    routes: list[dict[str, Any]] = []
    for bucket in buckets.values():
        values = sorted(bucket["durations"])
        routes.append({
            "route": bucket["route"],
            "status": bucket["status"],
            "count": bucket["count"],
            "errors": bucket["errors"],
            "errorRate": round(bucket["errors"] * 100 / bucket["count"], 1) if bucket["count"] else 0.0,
            "p50": _percentile(values, 50),
            "p95": _percentile(values, 95),
            "p99": _percentile(values, 99),
            "max": int(values[-1]) if values else 0,
        })
    routes.sort(key=lambda r: r["count"], reverse=True)
    all_values = sorted(v for b in buckets.values() for v in b["durations"])
    return {
        "ok": True,
        "window": window,
        "total": len(items),
        "routes": routes,
        "overall": {
            "p50": _percentile(all_values, 50),
            "p95": _percentile(all_values, 95),
            "p99": _percentile(all_values, 99),
            "errorRate": round(sum(r["errors"] for r in routes) * 100 / len(items), 1)
                         if items else 0.0,
        },
    }


def _percentile(values: list[float], pct: float) -> int:
    if not values:
        return 0
    if len(values) == 1:
        return int(values[0])
    import math

    k = (len(values) - 1) * (pct / 100.0)
    low, high = int(math.floor(k)), int(math.ceil(k))
    if low == high:
        return int(values[low])
    value = values[low] + (values[high] - values[low]) * (k - low)
    return int(math.floor(value + 0.5))


def _query_flux(flux: str) -> tuple[int, str]:
    cfg = _config()
    org_id = _org_id(cfg["org"])
    payload = json.dumps({"query": flux, "type": "flux"}).encode("utf-8")
    path = f"/api/v2/query?orgID={urllib.parse.quote(org_id)}" if org_id else \
           f"/api/v2/query?org={urllib.parse.quote(cfg['org'])}"
    return _request("POST", path, body=payload)


def _org_id(org: str) -> str:
    """org 名 → id。Flux query 在某些版本要求 orgID。"""
    code, body = _request("GET", f"/api/v2/orgs?org={urllib.parse.quote(org)}")
    if code == 200:
        try:
            orgs = json.loads(body).get("orgs") or []
            for item in orgs:
                if item.get("name") == org:
                    return str(item.get("id") or "")
        except json.JSONDecodeError:
            pass
    return ""


def _parse_flux_csv(csv_text: str) -> list[dict[str, Any]]:
    """解析 InfluxDB Flux 的 annotated CSV。

    真实响应里会有**多张表**（不同 tag 组合的字段集合不同），每张表前有独立表头，
    表名以 ``,result,table`` 开头；同一个采样点会被拆成多行（如 duration_ms 一行、
    error 一行）。这里按 ``(table, _time, tags)`` 把多行合并成一条完整记录。
    """
    import csv
    import io

    lines = [ln for ln in csv_text.splitlines() if ln.strip()]
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    current_fields: list[str] = []

    for line in lines:
        if line.startswith(",result,table"):
            # 新表头：重新读列名
            current_fields = next(csv.reader([line]))
            continue
        if not current_fields:
            continue
        cells = next(csv.reader([line]))
        if len(cells) != len(current_fields):
            continue
        row = dict(zip(current_fields, cells))
        if row.get("result") in ("", "result"):
            continue
        # 用 table + _time + 主要 tag 作为同一采样点的键，合并 _field/_value
        key = (str(row.get("table") or ""), str(row.get("_time") or ""),
               str(row.get("route") or row.get("scenario") or ""))
        record = merged.setdefault(key, {})
        for k, v in row.items():
            if k and v not in (None, ""):
                record[k] = v
        field = str(row.get("_field") or "")
        if field:
            record[field] = row.get("_value")

    out = list(merged.values())
    # 归一化：duration_ms 是核心指标，缺失的丢掉（避免 error 单独成一条）
    return [r for r in out if "duration_ms" in r or "error" in r]


def query_range(start: datetime | None = None, end: datetime | None = None) -> dict[str, Any]:
    """按绝对时间范围查询（前端「实时性能报告」选时间段用）。"""
    now = datetime.now(UTC)
    start = start or (now - timedelta(minutes=15))
    end = end or now
    flux = (
        f'from(bucket: "{_config()["bucket"]}") '
        f'|> range(start: {start.isoformat()}, stop: {end.isoformat()}) '
        f'|> filter(fn: (r) => r._measurement == "{MEASUREMENT}") '
        f'|> limit(n: 10000)'
    )
    code, csv = _query_flux(flux)
    if code != 200:
        return {"ok": False, "status": code, "error": csv[:200], "items": []}
    rows = _parse_flux_csv(csv)
    return {"ok": True, "items": rows, "count": len(rows)}
