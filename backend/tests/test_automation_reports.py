"""回归执行报告与统一自动化报告。"""
from __future__ import annotations

from app import api_report, regression_plan
from app.store import store


def _job() -> dict:
    return {"done": 0, "passed": 0, "failed": 0, "skipped": 0, "results": []}


def test_regression_select_cases_filters() -> None:
    cases = [
        {"id": "A", "title": "商品列表", "priority": "P0", "type": "正向",
         "relatedApi": "GET /api/products", "requirementId": "R-1", "lastRun": {"verdict": "通过"}},
        {"id": "B", "title": "下单", "priority": "P1", "type": "异常",
         "relatedApi": "POST /api/orders", "requirementId": "R-2"},
    ]
    assert [c["id"] for c in regression_plan._select_cases(cases, filters={"priority": "P0"})] == ["A"]
    assert [c["id"] for c in regression_plan._select_cases(cases, filters={"verdict": "未执行"})] == ["B"]
    assert [c["id"] for c in regression_plan._select_cases(cases, filters={"keyword": "下单"})] == ["B"]
    assert [c["id"] for c in regression_plan._select_cases(cases, case_ids=["B"])] == ["B"]


def test_regression_execution_writes_evidence_report(monkeypatch, app_client, admin_headers) -> None:
    def fake_run(case, schema_lookup=None, force=False, env=None, project_id=None):
        assert project_id == "ecommerce" and env is not None
        return {
            "verdict": "通过", "detail": "",
            "request": {"method": "GET", "path": "/api/x", "body": None, "headers": {}},
            "response": {"http": 200, "code": 0, "msg": "ok", "body": "{}"},
            "actual": {"http": 200, "code": 0},
            "assertionResults": [{"type": "状态码", "expression": "", "expected": "200",
                                  "actual": "200", "pass": True}],
            "execLog": ["→ GET /api/x", "← 200"], "traceId": "aitp-t", "elapsedMs": 5,
        }

    monkeypatch.setattr("app.case_runner.run_case", fake_run)
    case = {"id": "TC-REG-1", "projectId": "ecommerce", "title": "回归用例", "priority": "P1", "module": "商品",
            "relatedApi": "GET /api/x", "requirementId": "R-1", "assertions": [
                {"type": "状态码", "expression": "", "expected": "200"}]}
    job = _job()
    report_id = regression_plan._execute_cases(
        "ecommerce", {"id": "A1", "name": "冒烟"}, [case], False, 0, "张伟", job, {})
    assert report_id.startswith("R-")
    report = store.get("reports", report_id, "ecommerce")
    assert report["trigger"] == "regression"
    assert report["results"][0]["assertions"][0]["pass"] is True
    saved = store.get("testCases", "TC-REG-1", "ecommerce")
    assert saved["lastRun"]["batch"] == "A1"
    assert saved["lastRun"]["assertions"][0]["pass"] is True
    store.delete("reports", report_id)
    store.delete("testCases", "TC-REG-1")


def test_unified_reports_merge_api_and_ui(app_client, admin_headers) -> None:
    doc = api_report.create_report(
        "ecommerce", name="统一报告演示", trigger="batch", operator="张伟",
        environment={"baseUrl": "http://127.0.0.1:8086"}, filter_spec={"caseIds": ["TC-1"]},
        results=[{"caseId": "TC-1", "title": "演示", "feature": "商品", "story": "GET /x",
                  "scenario": "演示", "verdict": "通过", "detail": "", "durationMs": 3,
                  "assertions": [{"type": "状态码", "pass": True}], "requirementId": "R-1"}])
    ui = {"id": "UI-BATCH-TEST", "projectId": "ecommerce", "title": "WebUI 批量演示",
          "total": 1, "passed": 1, "failed": 0, "status": "finished", "startedAt": "2026/12/13 20:00",
          "results": [{"caseId": "TC-2", "steps": [{"raw": "打开页面", "status": "passed"}],
                       "assertions": 2, "assertionsPassed": 2}], "caseIds": ["TC-2"]}
    store.put("uiBatches", ui["id"], ui)

    listed = app_client.get("/api/v1/automation-reports", headers=admin_headers).json()["data"]
    ids = {item["id"] for item in listed["items"]}
    assert doc["id"] in ids and ui["id"] in ids
    assert {item["source"] for item in listed["items"]} == {"api", "ui"}

    api_only = app_client.get("/api/v1/automation-reports?source=api&keyword=统一报告",
                              headers=admin_headers).json()["data"]
    assert [item["id"] for item in api_only["items"]] == [doc["id"]]

    detail = app_client.get(f"/api/v1/automation-reports/{ui['id']}?source=ui",
                            headers=admin_headers).json()["data"]
    assert detail["source"] == "ui" and detail["report"]["results"][0]["steps"][0]["status"] == "passed"
    store.delete("reports", doc["id"])
    store.delete("uiBatches", ui["id"])


def test_merge_case_reports_into_batch(app_client, admin_headers) -> None:
    made = []
    for case_id in ("TC-MERGE-1", "TC-MERGE-2"):
        doc = api_report.create_report(
            "ecommerce", name=f"单用例 {case_id}", trigger="case", operator="张伟",
            environment={"baseUrl": "http://127.0.0.1:8086"}, filter_spec={"caseId": case_id},
            results=[{"caseId": case_id, "title": case_id, "verdict": "通过", "detail": "",
                      "durationMs": 1, "assertions": [{"type": "状态码", "pass": True}],
                      "request": {"method": "GET", "path": "/api/x"}, "response": {"http": 200}}])
        made.append(doc["id"])
    merged = app_client.post("/api/v1/api-reports/merge", headers=admin_headers,
                             json={"reportIds": made, "name": "合并批次"}).json()["data"]
    detail = app_client.get(f"/api/v1/api-reports/{merged['reportId']}",
                            headers=admin_headers).json()["data"]
    assert detail["trigger"] == "batch"
    assert [r["caseId"] for r in detail["results"]] == ["TC-MERGE-1", "TC-MERGE-2"]
    assert detail["passed"] == 2
    assert detail["filter"]["mergedFrom"] == made
    for rid in [*made, merged["reportId"]]:
        store.delete("reports", rid)
