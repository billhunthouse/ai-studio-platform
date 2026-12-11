"""场景用例：来源映射、指纹与顺序执行。"""
from __future__ import annotations

from unittest.mock import patch

from app import api_scenario, scenario_runner
from app.store import store


def test_functional_case_related_api_mapping() -> None:
    case = {"id": "TC-1", "title": "下单流程", "relatedApi": "POST /api/orders",
            "steps": ["登录", "创建订单"], "updatedAt": "2026-12-11"}
    steps, warnings = api_scenario.steps_from_functional_case(case)
    assert warnings == []
    assert steps[0]["endpoint"] == "POST /api/orders"
    assert steps[0]["name"].startswith("下单流程")


def test_functional_case_steps_parse_multiple_endpoints() -> None:
    case = {"id": "TC-2", "title": "登录后查订单",
            "steps": ["调用 POST /api/auth/login", "调用 GET /api/orders?page=1"], "updatedAt": ""}
    steps, warnings = api_scenario.steps_from_functional_case(case)
    assert warnings == []
    assert [step["endpoint"] for step in steps] == ["POST /api/auth/login", "GET /api/orders"]
    assert steps[1]["requestQuery"] == "page=1"


def test_functional_case_unmapped_is_kept() -> None:
    case = {"id": "TC-3", "title": "人工检查", "steps": ["打开页面并检查文案"]}
    steps, warnings = api_scenario.steps_from_functional_case(case)
    assert steps[0]["unmapped"] is True
    assert "未找到接口路径" in warnings[0]


def test_api_cases_dedupe_consecutive() -> None:
    cases = [
        {"id": "TC-4", "title": "查订单", "relatedApi": "GET /api/orders", "assertions": []},
        {"id": "TC-5", "title": "再查订单", "relatedApi": "GET /api/orders", "assertions": []},
        {"id": "TC-6", "title": "创建订单", "relatedApi": "POST /api/orders", "assertions": []},
    ]
    steps, refs, warnings = api_scenario.build_from_cases(cases, "api_case")
    assert [step["endpoint"] for step in steps] == ["GET /api/orders", "POST /api/orders"]
    assert len(refs) == 3
    assert warnings == []


def test_fingerprint_stable() -> None:
    steps = [{"endpoint": "GET /api/a"}, {"endpoint": "POST /api/b"}]
    variables = [{"name": "token"}, {"name": "id"}]
    one = api_scenario.scenario_fingerprint(steps, variables)
    two = api_scenario.scenario_fingerprint(steps, variables)
    assert one == two
    assert one != api_scenario.scenario_fingerprint(steps, [{"name": "other"}])


def test_substitute_and_extract() -> None:
    assert scenario_runner.substitute("Bearer ${token}", {"token": "abc"}) == "Bearer abc"
    assert scenario_runner.substitute({"id": "${id}"}, {"id": 9}) == {"id": 9}
    data = {"data": {"records": [{"id": "1"}]}}
    assert scenario_runner.extract_jsonpath(data, "$.data.records[0].id") == "1"
    assert scenario_runner.extract_jsonpath(data, "$.missing") is None


def test_auto_link_variables_from_create_step() -> None:
    steps = [
        {"id": "st-1", "name": "创建仓库", "endpoint": "POST /admin/warehouses"},
        {"id": "st-2", "name": "修改仓库", "endpoint": "PUT /admin/warehouses/{id}",
         "requestBody": {"name": "n", "warehouseId": 3}},
        {"id": "st-3", "name": "查询仓库", "endpoint": "GET /admin/warehouses",
         "requestQuery": "warehouseId=3&page=1"},
    ]
    linked, variables, changes = api_scenario.auto_link_variables(steps, [])
    assert linked[0]["extractions"] == [
        {"name": "warehouseId", "expression": "$.data.id|$.id|$.data"}]
    assert linked[1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert linked[1]["requestBody"]["warehouseId"] == "${warehouseId}"
    assert linked[2]["requestQuery"] == "warehouseId=${warehouseId}&page=1"
    assert [item["name"] for item in variables] == ["warehouseId"]
    assert len(changes) == 1

    again, _, more_changes = api_scenario.auto_link_variables(linked, variables)
    assert more_changes == []
    assert again[1]["endpoint"] == linked[1]["endpoint"]


def test_auto_link_skips_without_create_step() -> None:
    steps = [{"id": "st-1", "endpoint": "PUT /admin/warehouses/{id}"}]
    linked, variables, changes = api_scenario.auto_link_variables(steps, [])
    assert linked[0]["endpoint"] == "PUT /admin/warehouses/{id}"
    assert variables == []
    assert changes == []


def test_build_scenario_auto_links_variables() -> None:
    steps = [
        {"id": "st-1", "endpoint": "POST /admin/warehouses", "name": "创建"},
        {"id": "st-2", "endpoint": "PUT /admin/warehouses/{id}", "name": "修改"},
    ]
    doc = api_scenario.build_scenario("payment", "创建后修改", "api_case", steps, [])
    assert doc["steps"][1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert doc["variables"] == [{"name": "warehouseId", "value": ""}]
    assert doc["steps"][0]["extractions"][0]["name"] == "warehouseId"


def test_extract_value_uses_fallback_candidate() -> None:
    assert scenario_runner.extract_value({"data": 12}, "$.data.id|$.id|$.data") == 12
    assert scenario_runner.extract_value({"data": {"id": 7}}, "$.data.id|$.id") == 7
    assert scenario_runner.extract_value({"data": {}}, "$.data.id|$.id") is None


def test_execute_reports_missing_variable(monkeypatch) -> None:
    scenario = {
        "id": "SC-MISS", "projectId": "payment", "name": "缺变量",
        "variables": [], "steps": [
            {"id": "st-1", "order": 1, "name": "修改", "endpoint": "PUT /admin/warehouses/${missingId}",
             "assertions": []},
        ],
    }
    store.put("apiScenarios", "SC-MISS", scenario)
    called: list[dict] = []
    monkeypatch.setattr(scenario_runner.case_runner, "run_case",
                        lambda case, **kwargs: called.append(case) or {})
    try:
        result = scenario_runner.execute(
            {"id": "TASK", "projectId": "payment", "payload": {"scenarioId": "SC-MISS"}},
            lambda *args, **kwargs: None,
        )
        assert "失败" in result or "通过 0" in result
        assert called == []
        report = next(item for item in store.all("reports", "payment")
                      if item.get("scenarioId") == "SC-MISS")
        assert report["details"][0]["verdict"] == "无法执行"
        assert "变量未提取到" in report["details"][0]["detail"]
    finally:
        store.delete("apiScenarios", "SC-MISS")
        for item in store.all("reports", "payment"):
            if item.get("scenarioId") == "SC-MISS":
                store.delete("reports", item["id"])


def test_empty_default_variable_is_not_silently_used(monkeypatch) -> None:
    scenario = {
        "id": "SC-EMPTY", "projectId": "payment", "name": "提取失败继续",
        "variables": [{"name": "warehouseId", "value": ""}], "steps": [
            {"id": "st-1", "order": 1, "name": "创建", "endpoint": "POST /admin/warehouses",
             "extractions": [{"name": "warehouseId", "expression": "$.data.id"}],
             "continueOnFailure": True, "assertions": []},
            {"id": "st-2", "order": 2, "name": "修改", "endpoint": "PUT /admin/warehouses/${warehouseId}",
             "assertions": []},
        ],
    }
    store.put("apiScenarios", "SC-EMPTY", scenario)
    calls: list[dict] = []

    def fake_run(case, **kwargs):
        calls.append(case)
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "response": {"http": 200, "body": '{"code":0,"data":{}}'},
                "assertionResults": [], "request": {}, "execLog": [], "elapsedMs": 1}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    try:
        scenario_runner.execute(
            {"id": "TASK", "projectId": "payment", "payload": {"scenarioId": "SC-EMPTY"}},
            lambda *args, **kwargs: None,
        )
        assert len(calls) == 1  # 第二步因变量未提取到而不发送请求
        report = next(item for item in store.all("reports", "payment")
                      if item.get("scenarioId") == "SC-EMPTY")
        assert report["details"][1]["verdict"] == "无法执行"
        assert "warehouseId" in report["details"][1]["detail"]
    finally:
        store.delete("apiScenarios", "SC-EMPTY")
        for item in store.all("reports", "payment"):
            if item.get("scenarioId") == "SC-EMPTY":
                store.delete("reports", item["id"])


def test_json_path_values_wildcard() -> None:
    from app.case_runner import json_path_values
    data = {"data": [{"id": "1"}, {"id": "2"}]}
    assert json_path_values(data, "$.data[*].id") == ["1", "2"]
    assert json_path_values(data, "$.data[0].id") == ["1"]
    assert json_path_values({"data": {"records": [{"id": 9}]}}, "$.data.records[*].id") == [9]


def test_response_contains_assertion() -> None:
    from app.case_runner import evaluate_assertions
    resp = {"code": 0, "data": [{"id": "1", "name": "仓库-A"}, {"id": "2", "name": "仓库-B"}]}
    results = evaluate_assertions([
        {"type": "响应包含", "expression": "$.data[*].id", "expected": "2"},
        {"type": "响应包含", "expression": "$.data[*].name", "expected": "仓库-B"},
        {"type": "响应包含", "expression": "$.data[*].name", "expected": "不存在"},
        {"type": "响应包含", "expression": "$.data[*].id|$.data.records[*].id", "expected": "2"},
    ], 200, {}, resp, 10)
    assert [item["pass"] for item in results] == [True, True, False, True]
    assert "仓库-B" in results[1]["actual"]
    assert "仓库-A" in results[2]["actual"]
    page = {"data": {"records": [{"id": "9"}]}}
    assert evaluate_assertions([
        {"type": "响应包含", "expression": "$.data[*].id|$.data.records[*].id", "expected": "9"},
    ], 200, {}, page, 1)[0]["pass"] is True


def test_step_inputs_available_to_later_assertions(monkeypatch) -> None:
    steps = [
        {"id": "st-1", "name": "创建", "endpoint": "POST /admin/warehouses",
         "requestBody": {"name": "仓库-A"}, "assertions": []},
        {"id": "st-2", "name": "查询", "endpoint": "GET /admin/warehouses",
         "assertions": [{"type": "响应包含", "expression": "$.data[*].name",
                         "expected": "${step1.requestBody.name}"}]},
    ]
    calls: list[dict] = []

    def fake_run(case, **kwargs):
        calls.append(case)
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "request": {"method": "POST", "path": "/admin/warehouses",
                            "body": {"name": "仓库-A"}, "query": ""},
                "response": {"http": 200, "body": '{"code":0,"data":[]}'},
                "assertionResults": [], "execLog": [], "elapsedMs": 1}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    result = scenario_runner.debug_steps("payment", steps, [], "st-2", True)
    assert calls[1]["assertions"][0]["expected"] == "仓库-A"
    assert result["variables"]["step1.requestBody.name"] == "仓库-A"


def test_path_matches_concrete_to_template() -> None:
    assert scenario_runner._path_matches("/admin/warehouses/{id}", "/admin/warehouses/42")
    assert scenario_runner._path_matches("/admin/orders/{id}/ship", "/admin/orders/7/ship")
    assert not scenario_runner._path_matches("/admin/warehouses/{id}", "/admin/warehouses")
    assert not scenario_runner._path_matches("/admin/warehouses/{id}", "/admin/products/42")


def test_scenario_passes_schema_lookup(monkeypatch) -> None:
    lookup = lambda path, method: {"bodyFields": [{"name": "name", "required": True}]}  # noqa: E731
    monkeypatch.setattr(scenario_runner, "_schema_lookup", lambda pid: lookup)
    seen: list[dict] = []

    def fake_run(case, **kwargs):
        seen.append(kwargs)
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "response": {"http": 200, "body": "{}"}, "assertionResults": [],
                "request": {}, "execLog": [], "elapsedMs": 1}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    scenario_runner.debug_steps("payment", [{"id": "st-1", "endpoint": "POST /admin/warehouses"}], [], "st-1", False)
    assert seen[0]["schema_lookup"] is lookup


def test_debug_steps_through_extracts_and_substitutes(monkeypatch) -> None:
    steps = [
        {"id": "st-1", "name": "创建", "endpoint": "POST /admin/warehouses",
         "extractions": [{"name": "warehouseId", "expression": "$.data.id|$.data"}], "assertions": []},
        {"id": "st-2", "name": "修改", "endpoint": "PUT /admin/warehouses/${warehouseId}",
         "assertions": []},
    ]
    calls: list[dict] = []

    def fake_run(case, **kwargs):
        calls.append(case)
        body = '{"code":0,"data":42}' if len(calls) == 1 else '{"code":0}'
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "response": {"http": 200, "body": body}, "assertionResults": [],
                "request": {}, "execLog": [], "elapsedMs": 2}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    result = scenario_runner.debug_steps(
        "payment", steps, [{"name": "warehouseId", "value": ""}], "st-2", True)
    assert len(result["steps"]) == 2
    assert result["steps"][0]["extractions"][0] == {
        "name": "warehouseId", "expression": "$.data.id|$.data", "value": 42, "ok": True}
    assert calls[1]["relatedApi"] == "PUT /admin/warehouses/42"
    assert result["variables"]["warehouseId"] == 42
    assert result["targetIndex"] == 2


def test_debug_single_step_reports_missing_variable(monkeypatch) -> None:
    steps = [
        {"id": "st-1", "name": "创建", "endpoint": "POST /admin/warehouses"},
        {"id": "st-2", "name": "修改", "endpoint": "PUT /admin/warehouses/${warehouseId}"},
    ]
    called: list[dict] = []
    monkeypatch.setattr(scenario_runner.case_runner, "run_case",
                        lambda case, **kwargs: called.append(case) or {})
    result = scenario_runner.debug_steps("payment", steps, [], "st-2", False)
    assert len(result["steps"]) == 1
    assert result["steps"][0]["verdict"] == "无法执行"
    assert "warehouseId" in result["steps"][0]["detail"]
    assert called == []


def test_teardown_runs_after_failure(monkeypatch) -> None:
    scenario = {
        "id": "SC-TEARDOWN", "projectId": "payment", "name": "失败后清理",
        "variables": [], "steps": [
            {"id": "st-1", "order": 1, "name": "创建", "endpoint": "POST /admin/warehouses"},
            {"id": "st-2", "order": 2, "name": "更新", "endpoint": "PUT /admin/warehouses/1"},
            {"id": "st-3", "order": 3, "name": "清理", "endpoint": "DELETE /admin/warehouses/1",
             "teardown": True, "continueOnFailure": True},
        ],
    }
    store.put("apiScenarios", "SC-TEARDOWN", scenario)
    calls: list[str] = []

    def fake_run(case, **kwargs):
        calls.append(case["relatedApi"])
        if "DELETE" in case["relatedApi"]:
            assert kwargs.get("force") is True
        if "DELETE" in case["relatedApi"]:
            return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                    "request": {"method": "DELETE", "path": "/admin/warehouses/1"},
                    "response": {"http": 200, "body": "{}"}, "assertionResults": [],
                    "execLog": [], "elapsedMs": 1}
        return {"verdict": "不符", "detail": "断言失败", "actual": {"http": 500},
                "request": {"method": "POST", "path": "/admin/warehouses"},
                "response": {"http": 500, "body": "{}"}, "assertionResults": [],
                "execLog": [], "elapsedMs": 1}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    try:
        scenario_runner.execute(
            {"id": "TASK", "projectId": "payment", "payload": {"scenarioId": "SC-TEARDOWN"}},
            lambda *args, **kwargs: None,
        )
        assert calls == ["POST /admin/warehouses", "DELETE /admin/warehouses/1"]
        report = next(item for item in store.all("reports", "payment")
                      if item.get("scenarioId") == "SC-TEARDOWN")
        assert [detail["verdict"] for detail in report["details"]] == ["不符", "跳过", "通过"]
    finally:
        store.delete("apiScenarios", "SC-TEARDOWN")
        for item in store.all("reports", "payment"):
            if item.get("scenarioId") == "SC-TEARDOWN":
                store.delete("reports", item["id"])


def test_execute_steps_with_variable_extraction(monkeypatch) -> None:
    scenario = {
        "id": "SC-TEST", "projectId": "payment", "name": "登录后查询",
        "variables": [], "steps": [
            {"id": "st-1", "order": 1, "name": "登录", "endpoint": "POST /api/login",
             "requestBody": {"phone": "1"}, "extractions": [{"name": "token", "expression": "$.data.accessToken"}],
             "assertions": []},
            {"id": "st-2", "order": 2, "name": "查询", "endpoint": "GET /api/orders",
             "requestQuery": "token=${token}", "assertions": []},
        ],
    }
    store.put("apiScenarios", "SC-TEST", scenario)
    calls: list[dict] = []

    def fake_run(case, **kwargs):
        calls.append(case)
        if len(calls) == 1:
            return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                    "response": {"http": 200, "body": '{"code":0,"data":{"accessToken":"tok-1"}}'},
                    "assertionResults": [], "request": {}, "execLog": [], "elapsedMs": 10}
        return {"verdict": "通过", "detail": "", "actual": {"http": 200},
                "response": {"http": 200, "body": "{}"}, "assertionResults": [],
                "request": {}, "execLog": [], "elapsedMs": 10}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    try:
        result = scenario_runner.execute(
            {"id": "TASK", "projectId": "payment", "payload": {"scenarioId": "SC-TEST"}},
            lambda *args, **kwargs: None,
        )
        assert "通过 2/2" in result
        assert calls[0]["relatedApi"] == "POST /api/login"
        assert calls[1]["requestQuery"] == "token=tok-1"
        report = next(item for item in store.all("reports", "payment")
                      if item.get("scenarioId") == "SC-TEST")
        assert report["executionType"] == "场景"
        assert report["status"] == "通过"
    finally:
        store.delete("apiScenarios", "SC-TEST")
        for item in store.all("reports", "payment"):
            if item.get("scenarioId") == "SC-TEST":
                store.delete("reports", item["id"])


def test_execute_stops_after_failure(monkeypatch) -> None:
    scenario = {
        "id": "SC-FAIL", "projectId": "payment", "name": "失败停止",
        "variables": [], "steps": [
            {"id": "st-1", "order": 1, "name": "第一步", "endpoint": "GET /api/a"},
            {"id": "st-2", "order": 2, "name": "第二步", "endpoint": "GET /api/b"},
        ],
    }
    store.put("apiScenarios", "SC-FAIL", scenario)

    def fake_run(case, **kwargs):
        return {"verdict": "不符", "detail": "断言失败", "actual": {"http": 500},
                "response": {"http": 500, "body": "{}"}, "assertionResults": [],
                "request": {}, "execLog": [], "elapsedMs": 5}

    monkeypatch.setattr(scenario_runner.case_runner, "run_case", fake_run)
    try:
        result = scenario_runner.execute(
            {"id": "TASK", "projectId": "payment", "payload": {"scenarioId": "SC-FAIL"}},
            lambda *args, **kwargs: None,
        )
        assert "失败" in result
        report = next(item for item in store.all("reports", "payment")
                      if item.get("scenarioId") == "SC-FAIL")
        assert report["details"][1]["verdict"] == "跳过"
    finally:
        store.delete("apiScenarios", "SC-FAIL")
        for item in store.all("reports", "payment"):
            if item.get("scenarioId") == "SC-FAIL":
                store.delete("reports", item["id"])


def test_scenario_api_generation_and_crud(app_client, admin_headers) -> None:
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    ids = ["TC-SC-1", "TC-SC-2"]
    scenario_id = None
    try:
        store.put("testCases", ids[0], {
            "id": ids[0], "projectId": "payment", "title": "登录后查订单",
            "caseType": "functional", "relatedApi": "GET /api/orders",
            "steps": ["调用 GET /api/orders?page=1"], "updatedAt": "2026-12-11",
        })
        store.put("testCases", ids[1], {
            "id": ids[1], "projectId": "payment", "title": "人工检查",
            "caseType": "functional", "steps": ["人工检查页面"], "updatedAt": "2026-12-11",
        })
        preview = app_client.post("/api/v1/api-scenarios/preview", headers=headers, json={
            "caseIds": ids, "sourceType": "functional_case",
        }).json()["data"]
        assert len(preview["steps"]) == 2
        assert preview["warnings"]

        created = app_client.post("/api/v1/api-scenarios/from-functional-cases", headers=headers, json={
            "caseIds": ids,
        }).json()["data"]
        scenario_id = created["scenario"]["id"]
        assert created["scenario"]["sourceType"] == "functional_case"
        assert len(created["scenario"]["sourceRefs"]) == 2

        listed = app_client.get("/api/v1/api-scenarios", headers=headers).json()["data"]
        assert any(item["id"] == scenario_id for item in listed)

        updated = app_client.put(f"/api/v1/api-scenarios/{scenario_id}", headers=headers, json={
            "name": "改名场景", "description": "描述",
        }).json()["data"]
        assert updated["name"] == "改名场景"

        deleted = app_client.delete(f"/api/v1/api-scenarios/{scenario_id}", headers=headers)
        assert deleted.status_code == 200
        scenario_id = None
    finally:
        for case_id in ids:
            store.delete("testCases", case_id)
        if scenario_id:
            store.delete("apiScenarios", scenario_id)


def test_link_variables_endpoint(app_client) -> None:
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    result = app_client.post("/api/v1/api-scenarios/link-variables", headers=headers, json={
        "steps": [
            {"id": "st-1", "endpoint": "POST /admin/warehouses"},
            {"id": "st-2", "endpoint": "PUT /admin/warehouses/{id}"},
        ],
        "variables": [],
    }).json()["data"]
    assert result["steps"][1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert result["variables"] == [{"name": "warehouseId", "value": ""}]
    assert result["changes"]


def test_debug_step_endpoint(app_client) -> None:
    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    result = app_client.post("/api/v1/api-scenarios/debug-step", headers=headers, json={
        "steps": [{"id": "st-1", "name": "缺变量", "endpoint": "GET /admin/x/${missingId}"}],
        "variables": [], "stepId": "st-1", "through": False,
    }).json()["data"]
    assert result["targetIndex"] == 1
    assert result["steps"][0]["verdict"] == "无法执行"
    assert "missingId" in result["steps"][0]["detail"]


def test_scenario_run_end_to_end(app_client) -> None:
    import time

    from tests.conftest import login_headers

    headers = login_headers(app_client, "zhangwei@corp.com", "Admin@12345", "payment")
    case_id = scenario_id = None
    try:
        case = app_client.post("/api/v1/testcases", headers=headers, json={
            "title": "场景端到端来源", "module": "场景", "type": "正向", "priority": "P1",
            "source": "手工", "owner": "zhangwei", "caseType": "functional",
            "relatedApi": "GET /admin/products",
            "steps": ["调用 GET /admin/products?page=1&size=5"],
        }).json()["data"]
        case_id = case["id"]
        generated = app_client.post("/api/v1/api-scenarios/from-functional-cases", headers=headers,
                                    json={"caseIds": [case_id]}).json()["data"]
        scenario_id = generated["scenario"]["id"]
        steps = generated["scenario"]["steps"]
        steps[0]["assertions"] = [{"type": "状态码", "expression": "-", "expected": "200"}]
        app_client.put(f"/api/v1/api-scenarios/{scenario_id}", headers=headers, json={"steps": steps})

        task = app_client.post(f"/api/v1/api-scenarios/{scenario_id}/run", headers=headers, json={}).json()["data"]
        for _ in range(80):
            task = app_client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()["data"]
            if task["status"] != "进行中":
                break
            time.sleep(0.2)
        reports = app_client.get("/api/v1/api-reports?executionType=场景", headers=headers).json()["data"]
        report = next((item for item in reports if item.get("scenarioId") == scenario_id), None)
        assert report is not None
        assert report["total"] >= 1
        assert report["details"][0]["endpoint"] == "GET /admin/products"
    finally:
        if scenario_id:
            app_client.delete(f"/api/v1/api-scenarios/{scenario_id}", headers=headers)
        if case_id:
            app_client.delete(f"/api/v1/testcases/{case_id}", headers=headers)
        for item in app_client.get("/api/v1/api-reports?executionType=场景", headers=headers).json().get("data", []):
            if item.get("scenarioId") == scenario_id:
                app_client.post("/api/v1/api-reports/batch-delete", headers=headers, json={"ids": [item["id"]]})
