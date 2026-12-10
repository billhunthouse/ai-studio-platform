"""性能测试接口的端到端冒烟：场景 CRUD、数据集、就绪检查、导入、执行记录。"""
from __future__ import annotations

import pytest


def _scenario_payload(name="order-flow"):
    return {
        "name": name,
        "thread": {"vus": 10, "rampUpSeconds": 5, "durationSeconds": 60, "loops": 0},
        "variables": [{"name": "base", "value": "https://example.com"}],
        "sla": {"p95Ms": 500, "errorRatePercent": 1, "minTps": 0},
        "steps": [{
            "name": "健康检查", "method": "GET", "url": "${base}/healthz",
            "headers": [], "params": [], "bodyType": "none", "body": "", "thinkTime": 0,
            "extractors": [], "assertions": [{"type": "status", "expected": "200"}],
        }],
    }


def test_scenario_crud_and_duplicate(app_client, admin_headers) -> None:
    created = app_client.post("/api/v1/perf/scenarios", headers=admin_headers, json=_scenario_payload())
    assert created.status_code == 200, created.text
    scenario = created.json()["data"]
    assert scenario["id"].startswith("PFS-")

    listed = app_client.get("/api/v1/perf/scenarios", headers=admin_headers).json()["data"]
    row = next(item for item in listed if item["id"] == scenario["id"])
    assert row["stepCount"] == 1

    renamed = app_client.put(f"/api/v1/perf/scenarios/{scenario['id']}", headers=admin_headers,
                             json={"name": "order-flow-v2"})
    assert renamed.json()["data"]["name"] == "order-flow-v2"

    copy = app_client.post(f"/api/v1/perf/scenarios/{scenario['id']}/duplicate", headers=admin_headers)
    assert copy.status_code == 200
    assert copy.json()["data"]["name"].endswith("（副本）")
    assert copy.json()["data"]["status"] == "草稿"

    assert app_client.delete(f"/api/v1/perf/scenarios/{copy.json()['data']['id']}",
                             headers=admin_headers).status_code == 200


def test_scenario_validation_errors(app_client, admin_headers) -> None:
    empty = app_client.post("/api/v1/perf/scenarios", headers=admin_headers, json={"name": "  "})
    assert empty.status_code == 400

    bad_method = _scenario_payload("bad-method")
    bad_method["steps"][0]["method"] = "TRACE"
    assert app_client.post("/api/v1/perf/scenarios", headers=admin_headers, json=bad_method).status_code == 400

    long_ramp = _scenario_payload("long-ramp")
    long_ramp["thread"] = {"vus": 5, "rampUpSeconds": 90, "durationSeconds": 30}
    assert app_client.post("/api/v1/perf/scenarios", headers=admin_headers, json=long_ramp).status_code == 400


def test_dataset_upload_and_listing(app_client, admin_headers) -> None:
    body = {"name": "用户 ID", "fileName": "users.csv", "content": "user_id,name\n1,甲\n2,乙\n"}
    created = app_client.post("/api/v1/perf/datasets", headers=admin_headers, json=body)
    assert created.status_code == 200, created.text
    dataset = created.json()["data"]
    assert dataset["rowCount"] == 2
    assert dataset["columns"] == ["user_id", "name"]

    listed = app_client.get("/api/v1/perf/datasets", headers=admin_headers).json()["data"]
    row = next(item for item in listed if item["id"] == dataset["id"])
    assert "rows" not in row  # 列表不返回明细，避免大文件撑爆响应


def test_readiness_reports_k6_and_loopback(app_client, admin_headers, monkeypatch) -> None:
    from app.perf import engine

    monkeypatch.setattr(engine.PerfEngine, "available", lambda self: (True, "k6 v0.54.0"))
    scenario = app_client.post("/api/v1/perf/scenarios", headers=admin_headers,
                               json=_scenario_payload("readiness")).json()["data"]

    ok = app_client.post("/api/v1/perf/readiness", headers=admin_headers,
                         json={"scenarioId": scenario["id"]}).json()["data"]
    assert ok["ok"] is True

    loopback = _scenario_payload("loopback")
    loopback["steps"][0]["url"] = "http://127.0.0.1:8080/healthz"
    created = app_client.post("/api/v1/perf/scenarios", headers=admin_headers, json=loopback).json()["data"]
    blocked = app_client.post("/api/v1/perf/readiness", headers=admin_headers,
                              json={"scenarioId": created["id"]}).json()["data"]
    assert blocked["ok"] is False
    assert any(item["key"] == "loopback" for item in blocked["issues"])


def test_run_requires_authorization(app_client, admin_headers) -> None:
    scenario = app_client.post("/api/v1/perf/scenarios", headers=admin_headers,
                               json=_scenario_payload("authz")).json()["data"]
    denied = app_client.post("/api/v1/perf/executions", headers=admin_headers,
                             json={"scenarioId": scenario["id"], "authorized": False})
    assert denied.status_code == 400
    body = denied.json()
    message = body.get("message") or body.get("detail") or ""
    assert "授权" in message


def test_import_apis_creates_steps_and_skips_duplicates(app_client, admin_headers) -> None:
    api = app_client.post("/api/v1/api-defs", headers=admin_headers,
                          json={"method": "GET", "path": "/api/v1/demo/perf", "name": "演示接口", "module": "演示"})
    assert api.status_code == 200, api.text
    api_id = api.json()["data"]["id"]

    scenario = app_client.post("/api/v1/perf/scenarios", headers=admin_headers,
                               json=_scenario_payload("import-target")).json()["data"]

    first = app_client.post("/api/v1/perf/import-apis", headers=admin_headers,
                            json={"scenarioId": scenario["id"], "apiIds": [api_id]}).json()["data"]
    assert first["imported"] == 1

    second = app_client.post("/api/v1/perf/import-apis", headers=admin_headers,
                             json={"scenarioId": scenario["id"], "apiIds": [api_id]}).json()["data"]
    assert second["imported"] == 0 and second["skipped"] == 1


def test_dashboard_and_execution_metrics_empty(app_client, admin_headers) -> None:
    dashboard = app_client.get("/api/v1/perf/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200
    assert set(dashboard.json()["data"]) >= {"projects", "scenarios", "executions", "running", "recent"}

    missing = app_client.get("/api/v1/perf/executions/PFE-404/metrics", headers=admin_headers)
    assert missing.status_code == 404
