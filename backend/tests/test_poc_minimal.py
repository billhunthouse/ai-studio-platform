"""最小 POC：需求→接口关联→用例→脚本→执行→报告。"""
from __future__ import annotations


def _seed_api(pid: str = "ecommerce") -> None:
    from app.db import SessionLocal
    from app.trace_models import TraceApi

    with SessionLocal() as db:
        db.merge(TraceApi(id="api:GET:/api/poc/demo", project_id=pid, method="GET",
                          path="/api/poc/demo", summary="POC 演示接口", service="poc-service",
                          status="active", source="CODE_SCAN"))
        db.commit()


def test_minimal_poc_closes_requirement_case_script_run(app_client, admin_headers, monkeypatch) -> None:
    _seed_api()

    def fake_run(case, schema_lookup=None, force=False, env=None, project_id=None):
        assert project_id == case["projectId"]
        return {
            "verdict": "通过", "detail": "POC 模拟通过",
            "request": {"method": "GET", "path": "/api/poc/demo", "query": "", "body": None,
                        "headers": {"Authorization": "Bearer ****"}},
            "response": {"http": 200, "code": 0, "msg": "success", "body": "{}"},
            "actual": {"http": 200, "code": 0, "msg": "success", "dataPreview": ""},
            "assertionResults": [
                {"type": "状态码", "expression": "", "expected": "200", "actual": "200", "pass": True},
                {"type": "JSONPath", "expression": "$.code", "expected": "0", "actual": "0", "pass": True},
            ],
            "execLog": ["→ GET /api/poc/demo", "← HTTP 200"], "traceId": "aitp-poc", "elapsedMs": 8,
            "review": {"verdict": "通过", "checkpoints": [], "needsAttention": False},
        }

    monkeypatch.setattr("app.poc_minimal.run_api_case", fake_run)
    response = app_client.post("/api/v1/poc/minimal", headers=admin_headers, json={
        "requirementTitle": "POC 最小需求：查询演示接口",
        "requirementDescription": "登录后可查询演示数据",
        "method": "GET", "path": "/api/poc/demo",
    })
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["requirement"]["id"].startswith("REQ-POC-")
    assert data["relation"]["status"] == "confirmed"
    assert data["case"]["requirementId"] == data["requirement"]["id"]
    assert data["case"]["relatedApi"] == "GET /api/poc/demo"
    assert data["script"]["syntaxOk"] is True and "def test_" in data["script"]["content"]
    assert data["script"]["sha256"] and len(data["script"]["sha256"]) == 64
    assert data["run"]["verdict"] == "通过"
    assert len(data["run"]["assertions"]) == 2
    assert data["reportId"].startswith("R-")

    cases = app_client.get("/api/v1/testcases", headers=admin_headers).json()["data"]
    case = next(c for c in cases if c["id"] == data["case"]["id"])
    assert case["requirementId"] == data["requirement"]["id"]
    assert case["status"] == "通过"
    assert case["lastRun"]["verdict"] == "通过"

    report = app_client.get(f"/api/v1/api-reports/{data['reportId']}", headers=admin_headers).json()["data"]
    assert report["filter"]["poc"] is True
    assert report["results"][0]["caseId"] == data["case"]["id"]
    assert report["results"][0]["requirementId"] == data["requirement"]["id"]


def test_minimal_poc_rejects_unknown_api(app_client, admin_headers) -> None:
    response = app_client.post("/api/v1/poc/minimal", headers=admin_headers, json={
        "requirementTitle": "不存在的接口", "method": "GET", "path": "/api/poc/missing",
    })
    assert response.status_code == 400
    assert "未在追溯资产中登记" in response.json()["message"]
