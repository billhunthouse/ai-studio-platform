"""接口自动化报告 v2：BDD 归组、证据、筛选批量、JUnit 与历史对比。"""
from __future__ import annotations

import time
import xml.etree.ElementTree as ET

from app import api_report


def _wait_task(client, headers, task_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = client.get(f"/api/v1/tasks/{task_id}", headers=headers).json()["data"]
        if task["status"] != "进行中":
            return task
        time.sleep(0.2)
    raise AssertionError(f"任务 {task_id} 未在 {timeout}s 内到达终态")


def _create_case(client, headers, **overrides) -> dict:
    body = {"title": "报告验收用例", "relatedApi": "GET /api/definitely-not-reachable-report-v2",
            "caseType": "api", "module": "商品", "priority": "P0", "type": "正向"}
    body.update(overrides)
    response = client.post("/api/v1/testcases", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


# ---------- 纯函数 ----------

def test_bdd_derivation_prefers_explicit_fields() -> None:
    derived = api_report.derive_bdd({"id": "TC-1", "title": "下架商品不可购买", "module": "商品",
                                     "relatedApi": "POST /api/cart", "requirementId": "R-1"})
    assert derived == {"feature": "商品", "story": "POST /api/cart", "scenario": "下架商品不可购买"}
    explicit = api_report.derive_bdd({"title": "x", "module": "商品", "feature": "交易", "story": "购物车"})
    assert explicit["feature"] == "交易" and explicit["story"] == "购物车"


def test_evidence_is_redacted_and_truncated() -> None:
    outcome = {"verdict": "通过", "request": {"method": "GET", "path": "/api/x", "headers": {"Authorization": "Bearer secret"}},
               "response": {"http": 200, "body": "x" * 9000}, "assertionResults": [{"type": "状态码", "pass": True}],
               "elapsedMs": 12}
    row = api_report.build_result({"id": "TC-2", "title": "t", "module": "m"}, outcome)
    assert row["request"]["headers"]["Authorization"] == "***"
    assert len(row["response"]["body"]) == 4000
    assert row["evidenceLevel"] == "full"
    assert row["http"] == 200


def test_summary_and_junit_escape() -> None:
    results = [
        {"caseId": "TC-1", "title": "a<b", "feature": "商品", "story": "GET /x", "scenario": "a<b",
         "verdict": "不符", "detail": "期望 <200>", "durationMs": 30,
         "assertions": [{"type": "状态码", "expression": "a", "expected": "200", "actual": "500", "pass": False}]},
        {"caseId": "TC-2", "title": "ok", "feature": "商品", "story": "GET /x", "scenario": "ok",
         "verdict": "通过", "durationMs": 10},
    ]
    stats = api_report.summarize(results)
    assert stats["passed"] == 1 and stats["failed"] == 1
    assert stats["assertions"] == {"total": 1, "passed": 0, "failed": 1}
    doc = {"id": "R-1", "name": "报告", "trigger": "batch", "operator": "张伟", "durationMs": 40,
           "environment": {"baseUrl": "http://x"}, "results": results}
    root = ET.fromstring(api_report.junit_xml(doc))
    assert root.tag == "testsuites"
    suite = root.find("testsuite")
    assert suite.get("name") == "商品" and suite.get("failures") == "1"
    names = [case.get("name") for case in suite.findall("testcase")]
    assert "a<b" in names


def test_summary_projection_hides_evidence() -> None:
    doc = {"id": "R-2", "details": [{"caseId": "TC-1"}], "results": [{"caseId": "TC-1", "request": {"path": "/x"}}]}
    summary = api_report.report_summary(doc)
    assert summary["results"] == [] and summary["hasEvidence"] is True
    assert summary["details"][0]["caseId"] == "TC-1"


def test_flaky_and_comparison(monkeypatch) -> None:
    history = [
        {"id": "R-old", "createdAt": "2026/01/01 10:00:00",
         "details": [{"caseId": "TC-1", "verdict": "通过"}, {"caseId": "TC-2", "verdict": "不符"}]},
        {"id": "R-mid", "createdAt": "2026/01/02 10:00:00",
         "details": [{"caseId": "TC-1", "verdict": "不符"}, {"caseId": "TC-2", "verdict": "不符"}]},
    ]
    monkeypatch.setattr(api_report.store, "all", lambda collection, project_id=None: history if collection == "reports" else [])
    current = {"id": "R-new", "createdAt": "2026/01/03 10:00:00",
               "results": [{"caseId": "TC-1", "title": "t1", "verdict": "通过"},
                           {"caseId": "TC-2", "title": "t2", "verdict": "通过"}]}
    comparison = api_report.compare_with_previous("p", current)
    assert {item["caseId"] for item in comparison["fixed"]} == {"TC-1", "TC-2"}
    assert comparison["newFailures"] == []
    flaky = api_report.flaky_cases("p", current)
    assert {item["caseId"] for item in flaky} == {"TC-1", "TC-2"}


# ---------- 接口闭环 ----------

def test_single_run_writes_evidence_report(app_client, admin_headers) -> None:
    case = _create_case(app_client, admin_headers, title="单用例报告验收")
    response = app_client.post(f"/api/v1/testcases/{case['id']}/run", headers=admin_headers, json={})
    assert response.status_code == 200, response.text
    payload = response.json()["data"]
    assert payload["reportId"]
    report = app_client.get(f"/api/v1/api-reports/{payload['reportId']}", headers=admin_headers).json()["data"]
    assert report["schemaVersion"] == 2 and report["trigger"] == "case"
    assert report["results"][0]["caseId"] == case["id"]
    assert report["results"][0]["feature"] == "商品"
    assert report["results"][0]["scenario"] == "单用例报告验收"
    listed = app_client.get("/api/v1/api-reports", headers=admin_headers).json()["data"]
    item = next(r for r in listed if r["id"] == report["id"])
    assert item["results"] == [] and item["hasEvidence"] is True
    assert item["trigger"] == "手动" and item["reportTrigger"] == "case"
    assert "request" not in item["details"][0] and "response" not in item["details"][0]


def test_filtered_batch_run_and_junit(app_client, admin_headers) -> None:
    keep = _create_case(app_client, admin_headers, title="批量-筛选模块-P0", module="批量筛选模块", priority="P0")
    _create_case(app_client, admin_headers, title="批量-其他模块-P1", module="其他批量模块", priority="P1")
    started = app_client.post("/api/v1/api-cases/run-batch", headers=admin_headers,
                              json={"filters": {"module": "批量筛选模块", "priority": "P0"}, "options": {"retries": 0}})
    assert started.status_code == 200, started.text
    task = started.json()["data"]
    assert task["kind"] == "api_case_batch_run"
    final = _wait_task(app_client, admin_headers, task["id"])
    assert final["status"] == "已完成"
    reports = app_client.get("/api/v1/api-reports", headers=admin_headers).json()["data"]
    report = next(r for r in reports if r.get("taskId") == task["id"])
    assert report["trigger"] == "batch" and report["planned"] == 1
    detail = app_client.get(f"/api/v1/api-reports/{report['id']}", headers=admin_headers).json()["data"]
    assert [row["caseId"] for row in detail["results"]] == [keep["id"]]
    xml = app_client.get(f"/api/v1/api-reports/{report['id']}/junit", headers=admin_headers)
    assert xml.status_code == 200 and xml.headers["content-type"].startswith("application/xml")
    root = ET.fromstring(xml.text)
    assert root.tag == "testsuites"


def test_batch_requires_matching_cases(app_client, admin_headers) -> None:
    response = app_client.post("/api/v1/api-cases/run-batch", headers=admin_headers,
                               json={"filters": {"module": "不存在的模块-xyz"}})
    assert response.status_code == 400


def test_capabilities_endpoint(app_client, admin_headers) -> None:
    response = app_client.get("/api/v1/api-automation/capabilities", headers=admin_headers)
    assert response.status_code == 200
    data = response.json()["data"]
    keys = {item["key"] for item in data["items"]}
    assert {"environment", "assertions", "reports", "junit"} <= keys


def test_readonly_member_cannot_trigger_runs(app_client, admin_headers) -> None:
    from app.auth import hash_password
    from app.db import SessionLocal
    from app.models import ProjectMember, User

    with SessionLocal() as db:
        if not db.get(User, "U-test-readonly"):
            db.add(User(id="U-test-readonly", email="readonly@test.invalid", name="只读验收",
                        password_hash=hash_password("Readonly@12345"), role="只读"))
            db.add(ProjectMember(id="PM-test-readonly", project_id="ecommerce", user_id="U-test-readonly", role="只读"))
            db.commit()
    login = app_client.post("/api/v1/auth/login", json={"email": "readonly@test.invalid", "password": "Readonly@12345"})
    headers = {"Authorization": f"Bearer {login.json()['data']['accessToken']}", "X-Project-Id": "ecommerce"}
    case = _create_case(app_client, admin_headers, title="只读权限用例")
    assert app_client.post(f"/api/v1/testcases/{case['id']}/run", headers=headers, json={}).status_code == 403
    assert app_client.post("/api/v1/api-cases/run-batch", headers=headers, json={"filters": {}}).status_code == 403
    assert app_client.post("/api/v1/ui/compile", headers=headers, json={"caseIds": [case["id"]]}).status_code == 403
    assert app_client.post("/api/v1/api-reports/R-RO/allure", headers=headers).status_code == 403


def test_filter_and_read_only_helpers() -> None:
    from app.routers import testing

    cases = [
        {"id": "A", "title": "商品列表", "module": "商品", "priority": "P0", "type": "正向",
         "relatedApi": "GET /api/products", "caseType": "api", "lastRun": {"verdict": "通过"}},
        {"id": "B", "title": "下单", "module": "订单", "priority": "P1", "type": "正向",
         "relatedApi": "POST /api/orders", "caseType": "api"},
        {"id": "C", "title": "未运行", "module": "商品", "priority": "P1", "type": "边界",
         "relatedApi": "DELETE /api/cart/1", "caseType": "api"},
    ]
    assert [c["id"] for c in testing._filter_cases(cases, {"module": "商品"})] == ["A", "C"]
    assert [c["id"] for c in testing._filter_cases(cases, {"lastVerdict": "未运行"})] == ["B", "C"]
    assert [c["id"] for c in testing._filter_cases(cases, {"priority": "P0"})] == ["A"]
    assert [c["id"] for c in testing._filter_cases(cases, {"keyword": "下单"})] == ["B"]
    assert [c["id"] for c in testing._filter_cases(cases, {"caseIds": ["B", "C"]})] == ["B", "C"]
    assert testing._read_only(cases[0]) and not testing._read_only(cases[1]) and not testing._read_only(cases[2])


def test_backfill_report_bdd_fills_missing_fields_without_overwriting() -> None:
    from app import api_report

    doc = {
        "id": "R-BDD-BACKFILL",
        "details": [
            {"caseId": "TC-1", "title": "旧用例", "verdict": "不符"},
            {"caseId": "TC-2", "title": "已有字段", "feature": "显式模块", "story": "显式故事", "scenario": "显式场景"},
        ],
        "results": [{"caseId": "TC-1", "title": "旧用例", "verdict": "不符"}],
    }
    cases = {
        "TC-1": {"id": "TC-1", "title": "旧用例", "module": "订单", "relatedApi": "GET /api/orders", "requirementId": "REQ-1"},
        "TC-2": {"id": "TC-2", "title": "已有字段", "module": "支付", "relatedApi": "POST /pay"},
    }
    assert api_report.backfill_report_bdd(doc, cases) is True
    detail = doc["details"][0]
    assert detail["feature"] == "订单"
    assert detail["story"] == "GET /api/orders"
    assert detail["scenario"] == "旧用例"
    assert doc["results"][0]["feature"] == "订单"
    assert doc["details"][1]["feature"] == "显式模块"
    assert doc["details"][1]["story"] == "显式故事"
    assert doc["details"][1]["scenario"] == "显式场景"
    assert api_report.backfill_report_bdd(doc, cases) is False
