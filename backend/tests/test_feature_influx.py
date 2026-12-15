"""row36 InfluxDB 实时性能报告：配置、写入、查询、聚合、降级。"""
from __future__ import annotations

import importlib
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.perf import influx


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """测试用独立的 influx 配置，避免依赖真实服务；真实链路在 verify 脚本里验。"""
    monkeypatch.setenv("INFLUXDB_URL", "http://127.0.0.1:8086")
    monkeypatch.setenv("INFLUXDB_TOKEN", "test-token")
    monkeypatch.setenv("INFLUXDB_ORG", "test-org")
    monkeypatch.setenv("INFLUXDB_BUCKET", "test-bucket")
    yield


@pytest.fixture()
def client(admin_headers):
    return TestClient(app_module().app, headers=admin_headers)


def app_module():
    import app.main as m
    importlib.reload(m)
    return m


# ---------------- 配置 ----------------

def test_enabled_with_all_config():
    assert influx.enabled() is True


def test_disabled_without_token(monkeypatch):
    monkeypatch.delenv("INFLUXDB_TOKEN", raising=False)
    monkeypatch.setattr(influx.settings, "influxdb_token", "")
    assert influx.enabled() is False


def test_config_env_overrides_settings(monkeypatch):
    monkeypatch.setenv("INFLUXDB_BUCKET", "custom")
    assert influx._config()["bucket"] == "custom"


# ---------------- Line Protocol ----------------

def test_lp_escape():
    assert influx._lp_escape("a b,c=d") == "a\\ b\\,c\\=d"


def test_num_formats_ints_and_floats():
    assert influx._num(42) == "42i"
    assert influx._num(42.5) == "42.5"
    assert influx._num("bad") == "0"


def test_write_builds_line_protocol(monkeypatch):
    captured: dict[str, object] = {}

    def fake_request(method, path, *, body=None, content_type=""):  # noqa: ANN001
        captured.update({"method": method, "path": path, "body": body,
                         "content_type": content_type})
        return 204, ""

    monkeypatch.setattr(influx, "_request", fake_request)
    result = influx.write_metrics(
        [{"route": "/api/v1/x", "method": "POST", "status": 500,
          "duration_ms": 120.5, "error": True, "ts": 1000}],
        scenario="冒烟", run_id="RUN-1")
    assert result["ok"] is True
    assert result["written"] == 1
    assert captured["method"] == "POST"
    assert "/api/v2/write" in str(captured["path"])
    assert "bucket=test-bucket" in str(captured["path"])
    line = captured["body"].decode()
    assert "perf_request," in line
    assert "scenario=冒烟" in line
    assert "status=500" in line
    assert "duration_ms=120.5" in line
    assert "error=1i" in line
    assert line.endswith(" 1000")


def test_write_disabled_returns_honest(monkeypatch):
    monkeypatch.setattr(influx, "enabled", lambda: False)
    result = influx.write_metrics([{"route": "/x"}])
    assert result["ok"] is False
    assert "未配置" in result["reason"]
    assert result["written"] == 0


def test_write_failure_is_swallowed(monkeypatch):
    monkeypatch.setattr(influx, "_request", lambda *a, **k: (500, "server error"))
    result = influx.write_metrics([{"route": "/x"}])
    assert result["ok"] is False
    assert result["status"] == 500
    assert "server error" in result["error"]


def test_write_empty_points(monkeypatch):
    monkeypatch.setattr(influx, "_request", lambda *a, **k: (204, ""))
    result = influx.write_metrics([])
    assert result["ok"] is True
    assert result["written"] == 0


# ---------------- 健康探测 ----------------

def test_health_reports_bucket(monkeypatch):
    def fake_request(method, path, *, body=None, content_type=""):  # noqa: ANN001
        if path == "/health":
            return 200, json.dumps({"status": "pass"})
        if "/buckets" in path:
            return 200, json.dumps({"buckets": [{"name": "test-bucket"}]})
        return 404, ""

    monkeypatch.setattr(influx, "_request", fake_request)
    result = influx.health()
    assert result["status"] == "pass"
    assert result["bucketExists"] is True
    assert result["enabled"] is True
    assert result["latencyMs"] >= 0


def test_health_reports_down(monkeypatch):
    monkeypatch.setattr(influx, "_request", lambda *a, **k: (0, "Connection refused"))
    result = influx.health()
    assert result["status"] == "down"
    assert result["bucketExists"] is False
    assert "Connection refused" in result["error"]


# ---------------- Flux CSV 解析 ----------------

def test_parse_flux_csv():
    csv_text = (
        "#datatype,string,long,dateTime:RFC3339,double,string,string\n"
        "#group,true,true,false,false,false,false\n"
        ",result,table,_time,_value,_field,route\n"
        ",_result,0,2026-12-12T00:00:00Z,42,duration_ms,/api/x\n"
        ",_result,0,2026-12-12T00:00:01Z,58,duration_ms,/api/y\n"
    )
    rows = influx._parse_flux_csv(csv_text)
    assert len(rows) == 2
    assert rows[0]["_value"] == "42"
    assert rows[1]["route"] == "/api/y"


def test_parse_flux_csv_empty():
    assert influx._parse_flux_csv("") == []
    assert influx._parse_flux_csv("#datatype,string\n") == []


# ---------------- 聚合 ----------------

def test_percentile():
    values = [float(i) for i in range(1, 101)]
    assert influx._percentile(values, 50) == 51
    assert influx._percentile(values, 95) == 95
    assert influx._percentile([], 95) == 0
    assert influx._percentile([7.0], 95) == 7


def test_query_summary_aggregates(monkeypatch):
    rows = [
        {"route": "/api/x", "status": "200", "duration_ms": "100", "error": "0"},
        {"route": "/api/x", "status": "200", "duration_ms": "200", "error": "0"},
        {"route": "/api/x", "status": "500", "duration_ms": "300", "error": "1"},
    ]
    monkeypatch.setattr(influx, "query_series", lambda w, limit: {"ok": True, "items": rows})
    result = influx.query_summary("-15m")
    assert result["ok"] is True
    assert result["total"] == 3
    assert len(result["routes"]) == 2
    ok = next(r for r in result["routes"] if r["status"] == "200")
    err = next(r for r in result["routes"] if r["status"] == "500")
    assert ok["count"] == 2 and ok["p95"] >= 100
    assert err["errorRate"] == 100.0


def test_query_summary_disabled(monkeypatch):
    monkeypatch.setattr(influx, "enabled", lambda: False)
    result = influx.query_summary()
    assert result["ok"] is False
    assert result["routes"] == []


def test_query_series_uses_flux(monkeypatch):
    captured: dict[str, object] = {}

    def fake_query(flux):  # noqa: ANN001
        captured["flux"] = flux
        return 200, ("#datatype,string\n"
                     ",result,table,_time,_value,duration_ms,route\n"
                     ",_result,0,2026-12-12T00:00:00Z,12,42,/api/x\n")

    monkeypatch.setattr(influx, "_query_flux", fake_query)
    result = influx.query_series("-1h", 50)
    assert result["ok"] is True
    assert "range(start: -1h)" in str(captured["flux"])
    assert result["count"] == 1


def test_query_range_absolute(monkeypatch):
    captured: dict[str, object] = {}

    def fake_query(flux):  # noqa: ANN001
        captured["flux"] = flux
        return 200, ""

    monkeypatch.setattr(influx, "_query_flux", fake_query)
    start = datetime(2026, 12, 12, tzinfo=UTC)
    end = start + timedelta(hours=1)
    influx.query_range(start, end)
    assert "2026-12-12T00:00:00+00:00" in str(captured["flux"])


# ---------------- 路由 ----------------

def test_health_endpoint(client, monkeypatch):
    monkeypatch.setattr(influx, "health", lambda: {
        "enabled": True, "status": "pass", "bucketExists": True,
        "url": "http://x", "org": "o", "bucket": "b", "latencyMs": 1, "error": "",
    })
    r = client.get("/api/v1/perf/influx/health")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "pass"


def test_write_endpoint(client, monkeypatch):
    monkeypatch.setattr(influx, "write_metrics", lambda *a, **k: {"ok": True, "written": 2})
    r = client.post("/api/v1/perf/influx/write", json={
        "points": [{"route": "/x"}, {"route": "/y"}],
        "scenario": "s", "runId": "r"})
    assert r.status_code == 200
    assert r.json()["data"]["written"] == 2


def test_write_endpoint_rejects_empty(client):
    r = client.post("/api/v1/perf/influx/write", json={"points": []})
    assert r.status_code == 400


def test_summary_endpoint(client, monkeypatch):
    monkeypatch.setattr(influx, "query_summary", lambda w: {
        "ok": True, "window": w, "total": 1, "routes": [], "overall": {"p95": 0}})
    r = client.get("/api/v1/perf/influx/summary?window=-1h")
    assert r.status_code == 200
    assert r.json()["data"]["window"] == "-1h"


def test_series_endpoint(client, monkeypatch):
    monkeypatch.setattr(influx, "query_series", lambda w, limit: {
        "ok": True, "items": [], "count": 0, "window": w})
    r = client.get("/api/v1/perf/influx/series?window=-5m&limit=50")
    assert r.status_code == 200
    assert r.json()["data"]["window"] == "-5m"


def test_range_endpoint_rejects_bad_time(client):
    r = client.get("/api/v1/perf/influx/range?start=not-a-date")
    assert r.status_code == 400


def test_influx_endpoints_require_admin():
    anon = TestClient(app_module().app)
    for path in ("/api/v1/perf/influx/health", "/api/v1/perf/influx/summary"):
        assert anon.get(path).status_code in (401, 403)
