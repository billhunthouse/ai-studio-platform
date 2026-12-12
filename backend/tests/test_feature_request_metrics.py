"""row37 请求性能监控：真实采集、路由模板聚合、分位数、慢请求、窗口过滤。"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import request_metrics
from app.main import app


@pytest.fixture()
def client(admin_headers):
    request_metrics.clear()
    return TestClient(app, headers=admin_headers)


@pytest.fixture(autouse=True)
def _clean():
    request_metrics.clear()
    yield
    request_metrics.clear()


# ---------------- 窗口解析 ----------------

@pytest.mark.parametrize("raw,expected", [
    ("1h", 3600),
    ("30m", 1800),
    ("24h", 86400),
    ("7d", 7 * 86400),
    ("90s", 90),
    ("", 3600),
    ("abc", 3600),
    ("0m", 60),          # 下限 60 秒
    ("99d", 7 * 86400),  # 上限 7 天
])
def test_window_seconds_parsing(raw, expected):
    assert request_metrics._window_seconds(raw) == expected


# ---------------- 分位数 ----------------

def test_percentile_basic():
    values = list(range(1, 101))  # 1..100
    assert request_metrics._percentile(values, 50) == 51
    assert request_metrics._percentile(values, 95) == 95
    assert request_metrics._percentile(values, 99) == 99


def test_percentile_edge_cases():
    assert request_metrics._percentile([], 50) == 0
    assert request_metrics._percentile([7], 95) == 7
    assert request_metrics._percentile([10, 20], 50) == 15


# ---------------- 采集过滤 ----------------

@pytest.mark.parametrize("path,expected", [
    ("/api/v1/defects", True),
    ("/api/v1/defects/D-1", True),
    ("/healthz", False),
    ("/docs", False),
    ("/openapi.json", False),
    ("/assets/app.js", False),
    ("/", False),
])
def test_should_collect_filters_noise(path, expected):
    assert request_metrics._should_collect(path) is expected


# ---------------- 真实采集 ----------------

def test_middleware_records_real_request(client):
    """打一个真实接口，应产生一条采样。"""
    request_metrics.clear()
    client.get("/api/v1/admin/providers")
    rows = request_metrics.recent(10)
    assert rows, "中间件未记录任何请求"
    sample = rows[-1] if len(rows) > 1 else rows[0]
    assert sample["method"] == "GET"
    assert sample["status"] == 200
    assert sample["ms"] >= 0
    assert sample["route"].startswith("/api")


def test_healthz_is_not_collected(client):
    request_metrics.clear()
    client.get("/healthz")
    assert request_metrics.recent(10) == []


def test_middleware_records_route_template_not_raw_id(client):
    """同一接口不同 ID 应聚合成一条路由模板，而不是被打散。"""
    request_metrics.clear()
    for i in range(3):
        client.get(f"/api/v1/admin/audits/AUD-{i}")
    rows = request_metrics.recent(20)
    routes = {r["route"] for r in rows if r["route"].startswith("/api/v1/admin/audits")}
    assert len(routes) == 1, f"路由被 ID 打散：{routes}"
    assert "{audit_id}" in routes.pop()


# ---------------- 聚合 ----------------

def _seed(samples: list[dict]) -> None:
    for s in samples:
        request_metrics.record({
            "id": s["id"], "route": s["route"], "rawPath": s["route"],
            "method": s.get("method", "GET"), "status": s.get("status", 200),
            "ms": s["ms"], "at": s.get("at") or time.strftime("%Y/%m/%d %H:%M:%S"),
            "slow": s["ms"] >= request_metrics.SLOW_THRESHOLD_MS,
            "error": s.get("status", 200) >= 400,
        })


def test_summary_aggregates_by_route():
    _seed([
        {"id": "RM-1", "route": "/api/v1/a", "ms": 10},
        {"id": "RM-2", "route": "/api/v1/a", "ms": 20},
        {"id": "RM-3", "route": "/api/v1/a", "ms": 30},
        {"id": "RM-4", "route": "/api/v1/b", "ms": 500},
    ])
    data = request_metrics.summary("1h")
    assert data["total"] == 4
    routes = {r["route"]: r for r in data["routes"]}
    assert routes["/api/v1/a"]["count"] == 3
    assert routes["/api/v1/a"]["p50"] == 20
    assert routes["/api/v1/b"]["p95"] == 500
    # 按 p95 倒序，b 在前
    assert data["routes"][0]["route"] == "/api/v1/b"


def test_summary_counts_errors_and_slow():
    _seed([
        {"id": "RM-1", "route": "/api/v1/x", "ms": 10, "status": 200},
        {"id": "RM-2", "route": "/api/v1/x", "ms": 20, "status": 500},
        {"id": "RM-3", "route": "/api/v1/x", "ms": 2000, "status": 200},
    ])
    data = request_metrics.summary("1h")
    route = next(r for r in data["routes"] if r["route"] == "/api/v1/x")
    assert route["errorRate"] == pytest.approx(33.3, abs=0.1)
    assert route["slowCount"] == 1
    assert data["overall"]["slowCount"] == 1
    assert data["overall"]["slowThresholdMs"] == request_metrics.SLOW_THRESHOLD_MS


def test_summary_empty_returns_zero_not_error():
    data = request_metrics.summary("1h")
    assert data["total"] == 0
    assert data["routes"] == []
    assert data["overall"]["p95"] == 0


def test_summary_window_excludes_old_samples():
    old = time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(time.time() - 7200))
    _seed([
        {"id": "RM-OLD", "route": "/api/v1/old", "ms": 999, "at": old},
        {"id": "RM-NEW", "route": "/api/v1/new", "ms": 5},
    ])
    data = request_metrics.summary("1h")
    routes = {r["route"] for r in data["routes"]}
    assert "/api/v1/new" in routes
    assert "/api/v1/old" not in routes


# ---------------- 裁剪 ----------------

def test_store_is_capped(monkeypatch):
    """采样不能无限增长。"""
    monkeypatch.setattr(request_metrics, "MAX_SAMPLES", 5)
    for i in range(12):
        request_metrics.record({
            "id": f"RM-{i}", "route": "/api/v1/x", "rawPath": "/api/v1/x",
            "method": "GET", "status": 200, "ms": i,
            "at": time.strftime("%Y/%m/%d %H:%M:%S"), "slow": False, "error": False,
        })
    assert len(request_metrics.recent(100)) <= 5


# ---------------- 慢请求 ----------------

def test_slow_requests_sorted_desc():
    _seed([
        {"id": "RM-1", "route": "/api/v1/a", "ms": 900},
        {"id": "RM-2", "route": "/api/v1/b", "ms": 3000},
        {"id": "RM-3", "route": "/api/v1/c", "ms": 100},
    ])
    items = request_metrics.slow_requests(10)
    assert len(items) == 2
    assert items[0]["ms"] == 3000
    assert items[1]["ms"] == 900


# ---------------- 路由 ----------------

def test_summary_endpoint(client):
    _seed([{"id": "RM-1", "route": "/api/v1/x", "ms": 42}])
    r = client.get("/api/v1/metrics/requests/summary?window=1h")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["window"] == "1h"
    assert data["total"] == 1
    assert data["routes"][0]["p95"] == 42


def test_slow_endpoint(client):
    _seed([{"id": "RM-1", "route": "/api/v1/x", "ms": 1500}])
    r = client.get("/api/v1/metrics/requests/slow?limit=10")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["count"] == 1
    assert data["thresholdMs"] == request_metrics.SLOW_THRESHOLD_MS


def test_recent_endpoint(client):
    _seed([{"id": "RM-1", "route": "/api/v1/x", "ms": 5}])
    r = client.get("/api/v1/metrics/requests/recent?limit=10")
    assert r.status_code == 200
    assert len(r.json()["data"]["items"]) == 1


def test_clear_endpoint(client):
    _seed([{"id": "RM-1", "route": "/api/v1/x", "ms": 5}])
    r = client.post("/api/v1/metrics/requests/clear")
    assert r.status_code == 200
    assert r.json()["data"]["cleared"] >= 1
    # clear 请求自身也会被中间件采集（这是预期行为），所以只看旧数据是否清掉
    remaining = {s["id"] for s in request_metrics.recent(20)}
    assert "RM-1" not in remaining


def test_limit_is_clamped(client):
    """limit 超范围应被 422 拦掉，而不是拖垮查询。"""
    assert client.get("/api/v1/metrics/requests/slow?limit=9999").status_code == 422
    assert client.get("/api/v1/metrics/requests/slow?limit=0").status_code == 422


def test_endpoints_require_admin():
    """性能数据属运维面，匿名访问必须被拦。"""
    anon = TestClient(app)
    for path in ("/api/v1/metrics/requests/summary", "/api/v1/metrics/requests/slow"):
        assert anon.get(path).status_code in (401, 403)
