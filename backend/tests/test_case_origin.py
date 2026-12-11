"""用例来源与证据：来源推断、指纹去重、惰性回填。"""
from __future__ import annotations

from app.case_origin import (
    backfill_case,
    basis_of,
    endpoint_of,
    evidence_of,
    fingerprint,
    intent_of,
    origin_of,
)


def test_endpoint_and_origin_inference() -> None:
    case = {"source": "契约生成", "relatedApi": "GET /api/orders/:id", "caseType": "api"}
    assert endpoint_of(case) == "GET /api/orders/{}"
    assert origin_of(case) == "endpoint_contract"
    assert basis_of(case) == ["code_contract"]


def test_intent_detection() -> None:
    assert intent_of({"type": "正向", "title": "正常下单"}) == "positive"
    assert intent_of({"type": "异常", "title": "缺少必填参数"}) == "negative"
    assert intent_of({"title": "金额边界值"}) == "boundary"
    assert intent_of({"title": "越权访问他人订单"}) == "security"


def test_fingerprint_ignores_title() -> None:
    base = {
        "relatedApi": "GET /api/orders/{id}", "type": "正向",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
    }
    one = fingerprint({**base, "title": "查询订单"})
    two = fingerprint({**base, "title": "查看订单详情"})
    assert one == two
    changed = fingerprint({**base, "assertions": [
        {"type": "状态码", "expression": "-", "expected": "404"}]})
    assert one != changed


def test_fingerprint_intent_separates_cases() -> None:
    forward = fingerprint({"relatedApi": "POST /api/orders", "type": "正向",
                           "assertions": [{"type": "状态码", "expected": "200"}]})
    reverse = fingerprint({"relatedApi": "POST /api/orders", "type": "反向",
                           "assertions": [{"type": "状态码", "expected": "200"}]})
    assert forward != reverse


def test_fingerprint_title_fallback_for_manual_case() -> None:
    assert fingerprint({"title": "人工用例 A"}) != fingerprint({"title": "人工用例 B"})


def test_backfill_contract_case() -> None:
    case = {
        "id": "TC-1", "source": "契约生成", "caseType": "api",
        "relatedApi": "GET /api/orders/{id}", "type": "正向",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
    }
    doc = backfill_case(case)
    assert doc["origin"] == "endpoint_contract"
    assert doc["basis"] == ["code_contract"]
    assert doc["evidence"] == "single"
    assert doc["fingerprint"] == fingerprint(case)
    assert doc["sync"]["state"] == "synced"
    assert doc["manualEdited"] is False
    assert backfill_case(doc)["fingerprint"] == doc["fingerprint"]


def test_backfill_mining_case_has_requirement_evidence() -> None:
    case = {
        "id": "TC-2", "source": "挖掘联动生成", "caseType": "api",
        "relatedApi": "POST /api/orders", "requirementId": "R-1",
        "featureKey": "order/create", "type": "正向",
    }
    doc = backfill_case(case)
    assert doc["origin"] == "mined_requirement"
    assert set(doc["basis"]) == {"code_contract", "requirement", "mined_requirement"}
    assert doc["evidence"] == "triangulated"
    assert {ref["type"] for ref in doc["sourceRefs"]} == {"endpoint", "requirement", "mined_feature"}


def test_backfill_manual_case() -> None:
    doc = backfill_case({"id": "TC-3", "source": "手工", "title": "手工用例"})
    assert doc["origin"] == "manual"
    assert doc["basis"] == []
    assert doc["evidence"] == "single"
    assert doc["manualEdited"] is True
    assert doc["sourceRefs"][0]["type"] == "manual"


def test_list_testcases_backfills_and_create_sets_origin(app_client, admin_headers) -> None:
    from app.store import store
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    legacy_id = "TC-ORIGIN-LEGACY"
    created_id = ""
    try:
        store.put("testCases", legacy_id, {
            "id": legacy_id, "projectId": "payment", "title": "旧契约用例",
            "source": "契约生成", "caseType": "api", "relatedApi": "GET /api/origin-legacy",
            "type": "正向", "status": "草稿",
            "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
        })
        listed = app_client.get("/api/v1/testcases", headers=headers).json()["data"]
        doc = next(item for item in listed if item["id"] == legacy_id)
        assert doc["origin"] == "endpoint_contract"
        assert doc["fingerprint"]
        persisted = store.get("testCases", legacy_id, "payment")
        assert persisted["origin"] == "endpoint_contract"

        created = app_client.post("/api/v1/testcases", headers=headers, json={
            "title": "新建契约用例", "module": "订单", "type": "正向", "priority": "P1",
            "source": "契约生成", "caseType": "api", "relatedApi": "POST /api/origin-create",
            "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
        }).json()["data"]
        created_id = created["id"]
        assert created["origin"] == "endpoint_contract"
        assert created["basis"] == ["code_contract"]
        assert created["sync"]["state"] == "synced"
        assert created["fingerprint"]
        # 测试脚本不暴露在页面，但后端要为后续运行保存
        assert "def test_" in (created.get("script") or "")
    finally:
        store.delete("testCases", legacy_id)
        if created_id:
            store.delete("testCases", created_id)


def test_plan_generation_dedupes_by_fingerprint() -> None:
    from app.case_origin import plan_generation

    existing = [{
        "id": "TC-1", "title": "查询订单", "relatedApi": "GET /api/orders/{id}",
        "type": "正向", "assertions": [{"type": "状态码", "expected": "200"}],
    }]
    candidates = [
        # 标题变化，指纹相同 → 跳过
        {"title": "查看订单详情", "relatedApi": "GET /api/orders/{id}", "type": "正向",
         "assertions": [{"type": "状态码", "expected": "200"}]},
        # 意图不同 → 新增
        {"title": "订单不存在", "relatedApi": "GET /api/orders/{id}", "type": "反向",
         "assertions": [{"type": "状态码", "expected": "404"}]},
        # 同接口同意图但断言不同 → 新增并提示疑似补充
        {"title": "查询订单-校验业务码", "relatedApi": "GET /api/orders/{id}", "type": "正向",
         "assertions": [{"type": "JSONPath", "expression": "$.code", "expected": "0"}]},
    ]
    plan = plan_generation(candidates, existing)
    assert plan["total"] == 3
    assert len(plan["skipped"]) == 1
    assert len(plan["new"]) == 2
    assert len(plan["suspects"]) == 1
    assert plan["suspects"][0]["existingId"] == "TC-1"


def test_evidence_check_and_spec_adapter() -> None:
    from app.case_origin import check_evidence, spec_endpoint_as_api

    assert check_evidence(has_requirement=True, has_code=True, has_spec=True)["level"] == "triangulated"
    dual = check_evidence(has_requirement=False, has_code=True, has_spec=True)
    assert dual["level"] == "dual"
    assert dual["missing"] == ["requirement"]
    assert "缺少证据" in dual["message"]

    api = spec_endpoint_as_api(
        {"id": "SPEC-1", "name": "订单规范"},
        {"method": "post", "path": "/api/orders", "summary": "创建订单",
         "requestSchema": {"bodyFields": [{"name": "amount"}]},
         "responseSchema": {"shape": "object"}, "authRequirement": "authenticated"},
    )
    assert api.method == "POST"
    assert api.request_schema["bodyFields"][0]["name"] == "amount"
    assert api.auth_requirement == "authenticated"


def test_evidence_levels() -> None:
    assert evidence_of(["code_contract"]) == "single"
    assert evidence_of(["code_contract", "requirement"]) == "dual"
    assert evidence_of(["code_contract", "requirement", "api_spec"]) == "triangulated"


def test_derive_request_from_natural_language_steps() -> None:
    from app.case_origin import derive_request_from_steps

    case = {
        "caseType": "functional",
        "steps": [
            "调用 POST /api/orders 创建订单",
            "查询串 page=2&size=10",
            '请求体 {"spuId": "S-1", "amount": 9.9}',
        ],
    }
    derived = derive_request_from_steps(case)
    assert derived["relatedApi"] == "POST /api/orders"
    assert derived["requestQuery"] == "page=2&size=10"
    assert derived["requestBody"]["spuId"] == "S-1"


def test_derive_does_not_overwrite_existing_request() -> None:
    from app.case_origin import derive_request_from_steps

    case = {
        "relatedApi": "GET /api/existing",
        "requestQuery": "page=1",
        "requestBody": {"a": 1},
        "steps": ["调用 POST /api/other page=9"],
    }
    derived = derive_request_from_steps(case)
    assert derived["relatedApi"] == "GET /api/existing"
    assert derived["requestQuery"] == "page=1"
    assert derived["requestBody"] == {"a": 1}
