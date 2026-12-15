"""六类业务 Skill 与本地合成下单付款验证；不访问真实支付或外部缺陷系统。"""
import ast
from uuid import uuid4

from app.quality.commerce_fixture import demo_inputs, verify_order_payment
from app.quality.engine import execute


def test_requirement_scoring_is_weighted_and_marks_deferred_semantics(monkeypatch):
    def unexpected_model(*args, **kwargs):
        raise AssertionError("本地初评分不应隐式调用模型")
    monkeypatch.setattr("app.skill_executor.chat_json", unexpected_model)
    good = execute("requirements-review", {"text": demo_inputs()["requirement"]})
    poor = execute("requirements-review", {"text": "页面需要尽快完成。"})
    scoring = good["artifacts"][1]["content"]
    assert len(scoring["dimensions"]) == 4
    assert scoring["calibration"]["weightsTotal"] == 100
    assert scoring["calibration"]["evaluatedWeights"] == 100
    assert scoring["score"] == 0
    assert poor["artifacts"][1]["content"]["score"] == 0
    assert all(row["score"] == 0 for row in scoring["dimensions"])
    assert scoring["verdict"] == "待语义复核"
    assert any(row["deferredRules"] for row in scoring["dimensions"])
    assert not next(row for row in scoring["calibration"]["checks"] if row["name"] == "语义规则覆盖")["passed"]


def test_impact_cases_cover_function_flow_and_api_without_fake_execution():
    fixture = demo_inputs()
    output = execute("impact-case-generation", fixture["impact"])
    cases = output["artifacts"][0]["content"]
    assert len(cases) >= 60
    assert {row["kind"] for row in cases} == {"功能", "流程", "API"}
    assert sum(1 for row in cases if row["kind"] == "API") >= 40
    assert sum(1 for row in cases if row["kind"] == "功能") >= 10
    assert sum(1 for row in cases if row["kind"] == "流程") >= 10
    assert all(row["review"] == "pending" and row["execution"] == "not_run" for row in cases)
    assert all(row["precondition"] and row["expected"] for row in cases)
    methods = {row["method"] for row in cases}
    assert {"test-case-generation", "negative-test-generation",
            "equivalence-partitioning", "boundary-value-analysis",
            "decision-table-analysis"} <= methods
    assert output["artifacts"][1]["content"]["uncovered"] == sorted(
        row["id"] for group in ("changes", "flows", "apis") for row in fixture["impact"][group])


def test_automation_lifecycle_generates_parseable_script_and_maintains_assertions():
    output = execute("automation-lifecycle", demo_inputs()["automation"])
    script = next(row for row in output["artifacts"] if row["name"] == "test_endpoint.py")
    ast.parse(script["content"])
    lifecycle = next(row for row in output["artifacts"] if row["name"] == "生命周期.json")["content"]
    assert lifecycle["verified"] is False and lifecycle["current"] == "draft"
    review = execute("automation-lifecycle", {"sourceCode": "time.sleep(5)\nassert paid"})
    assert any(row["rule"] == "固定延时" for row in review["findings"])


def test_synthetic_payment_detects_injected_callback_change():
    passed = verify_order_payment(inject_sync_failure=False)
    failed = verify_order_payment(inject_sync_failure=True)
    assert passed["passed"] and not passed["realPayment"] and not passed["externalServices"]
    assert not failed["passed"] and failed["order"]["status"] == "PENDING"
    assert failed["order"]["ledger_entries"] == 1
    analysis = execute("defect-intelligence", {
        "log": failed["checks"][-1]["error"], "baseline": "PAID", "observed": "PENDING",
        "first_change": failed["injectedFault"],
    })
    assert analysis["artifacts"][0]["content"]["rootCause"] == "unconfirmed"
    assert analysis["artifacts"][0]["content"]["classification"]["candidates"] == ["断言"]


def test_commerce_demo_creates_traceable_draft_not_formal_defect(app_client, admin_headers):
    from app import defect_service
    from app.store import store

    before = len(store.all(defect_service.DEFECTS, admin_headers["X-Project-Id"]))
    path = "/api/v1/quality/commerce-demo"
    first = app_client.post(path, headers=admin_headers)
    assert first.status_code == 200, first.text
    result = first.json()["data"]
    assert result["realPayment"] is False and not result["execution"]["passed"]
    assert len(result["cases"]) >= 60
    assert sum(1 for row in result["cases"] if row["kind"] == "API") >= 40
    assert result["draft"]["status"] == "待确认" and result["analysis"]["rootCause"] == "unconfirmed"
    assert result["codeImpact"]["status"] == "not_run"
    draft = store.get(defect_service.DRAFTS, result["draft"]["id"], admin_headers["X-Project-Id"])
    assert draft["evidence"]["realPayment"] is False and draft["evidence"]["analysisRunId"] in result["runIds"]
    assert len(store.all(defect_service.DEFECTS, admin_headers["X-Project-Id"])) == before
    assert len(store.all("qualityRuns", admin_headers["X-Project-Id"])) >= 5
    other = {**admin_headers, "X-Project-Id": "payment"}
    assert app_client.get("/api/v1/quality/runs/" + result["runIds"][0], headers=other).status_code == 404
    second = app_client.post(path, headers=admin_headers).json()["data"]
    assert second["draft"]["id"] == result["draft"]["id"]


def test_readonly_cannot_create_commerce_tasks_or_drafts(app_client, admin_headers):
    from app import defect_service
    from app.auth import create_access_token
    from app.db import SessionLocal
    from app.models import ProjectMember, User

    key = uuid4().hex
    with SessionLocal() as db:
        user = User(id=key, email=key + "@example.invalid", name="只读业务验证", role="只读")
        db.add(user); db.flush()
        db.add(ProjectMember(id="PM-" + key, project_id=admin_headers["X-Project-Id"], user_id=key, role="只读"))
        db.commit()
        token = create_access_token(user)
    headers = {"Authorization": "Bearer " + token, "X-Project-Id": admin_headers["X-Project-Id"]}
    before = len(defect_service.list_drafts(admin_headers["X-Project-Id"]))
    response = app_client.post("/api/v1/quality/commerce-demo", headers=headers)
    assert response.status_code == 403
    assert len(defect_service.list_drafts(admin_headers["X-Project-Id"])) == before
