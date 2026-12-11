"""智能编排与一键修复：资源分组、链路生成、修复规则。"""
from __future__ import annotations

from app import scenario_authoring, scenario_repair


def _api(method: str, path: str, summary: str, fields: list[str] | None = None) -> dict:
    return {
        "method": method, "path": path, "summary": summary, "service": "warehouse",
        "request_schema": {"bodyFields": [{"name": f, "required": True, "type": "String"}
                                          for f in (fields or [])]},
        "response_schema": {},
    }


def _apis() -> list[dict]:
    return [
        _api("POST", "/admin/warehouses", "创建仓库", ["name", "status"]),
        _api("GET", "/admin/warehouses", "获取仓库列表"),
        _api("GET", "/admin/warehouses/{id}", "获取仓库详情"),
        _api("PUT", "/admin/warehouses/{id}", "更新仓库", ["name", "status"]),
        _api("DELETE", "/admin/warehouses/{id}", "删除仓库"),
        _api("GET", "/admin/orders", "获取订单列表"),
    ]


def test_encode_query_for_chinese_values() -> None:
    from app.case_runner import _encode_query
    assert _encode_query("?page=1&size=5") == "?page=1&size=5"
    assert _encode_query("name=仓库-A") == "name=%E4%BB%93%E5%BA%93-A"
    assert _encode_query("name=%E4%BB%93%E5%BA%93") == "name=%E4%BB%93%E5%BA%93"


def test_resource_path_and_group() -> None:
    assert scenario_authoring._resource_path("/admin/warehouses/{id}") == "/admin/warehouses"
    assert scenario_authoring._resource_path("/admin/warehouses/1/items") == "/admin/warehouses"
    grouped = scenario_authoring._group(_apis())
    warehouse = next(item for item in grouped if item["path"] == "/admin/warehouses")
    assert warehouse["label"] == "仓库"
    assert set(warehouse["picked"]) == {"create", "list", "detail", "update", "delete"}
    assert warehouse["methods"]["create"] == "POST /admin/warehouses"


def test_build_steps_with_cleanup() -> None:
    grouped = scenario_authoring._group(_apis())
    warehouse = next(item for item in grouped if item["path"] == "/admin/warehouses")
    steps, variables, warnings = scenario_authoring._build_steps(
        warehouse["path"], warehouse["picked"], cleanup=True)
    assert [step["endpoint"].split(" ")[0] for step in steps] == ["POST", "PUT", "GET", "GET", "DELETE"]
    assert steps[0]["extractions"][0]["name"] == "warehouseId"
    assert steps[1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert steps[-1]["teardown"] is True and steps[-1]["continueOnFailure"] is True
    assert {"type": "响应包含", "expression": "$.data[*].id|$.data.records[*].id",
            "expected": "${warehouseId}"} in steps[3]["assertions"]
    assert {"type": "响应包含", "expression": "$.data[*].name|$.data.records[*].name",
            "expected": "${step2.requestBody.name}"} in steps[3]["assertions"]
    assert [item["name"] for item in variables] == ["warehouseId"]
    assert steps[3]["requestQuery"] == ""
    assert not any("列表断言" in item for item in warnings)


def test_build_steps_without_cleanup() -> None:
    grouped = scenario_authoring._group(_apis())
    warehouse = next(item for item in grouped if item["path"] == "/admin/warehouses")
    steps, _, _ = scenario_authoring._build_steps(warehouse["path"], warehouse["picked"], cleanup=False)
    assert all(not step.get("teardown") for step in steps)
    assert steps[-1]["endpoint"].startswith("GET /admin/warehouses")


def test_paginated_list_uses_name_filter() -> None:
    apis = [
        _api("POST", "/admin/brands", "创建品牌", ["name", "logo"]),
        _api("GET", "/admin/brands", "获取品牌列表"),
    ]
    apis[1]["request_schema"] = {"params": [
        {"in": "query", "name": "page", "type": "int", "required": True},
        {"in": "query", "name": "size", "type": "int", "required": True},
        {"in": "query", "name": "name", "type": "String", "required": False},
    ]}
    grouped = scenario_authoring._group(apis)
    brand = next(item for item in grouped if item["path"] == "/admin/brands")
    steps, _, warnings = scenario_authoring._build_steps(brand["path"], brand["picked"], cleanup=False)
    assert steps[-1]["requestQuery"] == "name=${step1.requestBody.name}"
    assert any(item["type"] == "响应包含" for item in steps[-1]["assertions"])
    assert any("name 过滤" in item for item in warnings)


def test_paginated_list_without_filter_skips_contains() -> None:
    apis = [
        _api("POST", "/admin/brands", "创建品牌", ["name"]),
        _api("GET", "/admin/brands", "获取品牌列表"),
    ]
    apis[1]["request_schema"] = {"params": [
        {"in": "query", "name": "page", "type": "int", "required": True},
        {"in": "query", "name": "size", "type": "int", "required": True},
    ]}
    grouped = scenario_authoring._group(apis)
    brand = next(item for item in grouped if item["path"] == "/admin/brands")
    steps, _, warnings = scenario_authoring._build_steps(brand["path"], brand["picked"], cleanup=False)
    assert all(item["type"] != "响应包含" for item in steps[-1]["assertions"])
    assert any("已跳过" in item for item in warnings)


def test_goal_matching(monkeypatch) -> None:
    monkeypatch.setattr(scenario_authoring, "_load_apis", lambda pid: _apis())
    draft = scenario_authoring.smart_preview("payment", "验证仓库创建后列表能查到", cleanup=False)
    assert draft["resource"]["path"] == "/admin/warehouses"
    assert draft["label"] == "仓库"
    assert draft["steps"]


def test_repair_hardcoded_id(monkeypatch) -> None:
    monkeypatch.setattr(scenario_repair, "_delete_endpoint", lambda pid, prefix: None)
    monkeypatch.setattr(scenario_repair.scenario_runner, "_schema_lookup", lambda pid: (lambda path, method: None))
    steps = [
        {"id": "st-1", "endpoint": "POST /admin/warehouses",
         "extractions": [{"name": "warehouseId", "expression": "$.data"}]},
        {"id": "st-2", "endpoint": "PUT /admin/warehouses/1", "assertions": []},
    ]
    result = scenario_repair.repair_draft("payment", steps, [], "st-2")
    assert result["steps"][1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert any(action["kind"] == "fix_hardcoded_id" for action in result["actions"])


def test_repair_missing_variable_inserts_create(monkeypatch) -> None:
    monkeypatch.setattr(scenario_repair, "_db_endpoint",
                        lambda pid, prefix, method: {"method": "POST", "path": prefix, "summary": "创建仓库"})
    monkeypatch.setattr(scenario_repair, "_delete_endpoint", lambda pid, prefix: None)
    monkeypatch.setattr(scenario_repair.scenario_runner, "_schema_lookup", lambda pid: (lambda path, method: None))
    steps = [{"id": "st-2", "endpoint": "PUT /admin/warehouses/${warehouseId}", "assertions": []}]
    result = scenario_repair.repair_draft("payment", steps, [], "st-2")
    assert result["steps"][0]["endpoint"] == "POST /admin/warehouses"
    assert result["steps"][0]["extractions"][0]["name"] == "warehouseId"
    assert result["steps"][1]["endpoint"] == "PUT /admin/warehouses/${warehouseId}"
    assert any(action["kind"] == "insert_create" for action in result["actions"])


def test_repair_adds_teardown(monkeypatch) -> None:
    monkeypatch.setattr(scenario_repair, "_delete_endpoint", lambda pid, prefix: {
        "method": "DELETE", "path": "/admin/warehouses/{id}", "summary": "删除仓库"})
    monkeypatch.setattr(scenario_repair.scenario_runner, "_schema_lookup", lambda pid: (lambda path, method: None))
    steps = [
        {"id": "st-1", "endpoint": "POST /admin/warehouses",
         "extractions": [{"name": "warehouseId", "expression": "$.data"}]},
        {"id": "st-2", "endpoint": "GET /admin/warehouses", "assertions": []},
    ]
    result = scenario_repair.repair_draft("payment", steps, [], "st-2")
    assert result["steps"][-1]["teardown"] is True
    assert result["steps"][-1]["endpoint"] == "DELETE /admin/warehouses/${warehouseId}"
    assert any(action["kind"] == "add_teardown" for action in result["actions"])


def test_repair_does_not_touch_assertions(monkeypatch) -> None:
    monkeypatch.setattr(scenario_repair, "_delete_endpoint", lambda pid, prefix: None)
    monkeypatch.setattr(scenario_repair.scenario_runner, "_schema_lookup", lambda pid: (lambda path, method: None))
    assertions = [{"type": "JSONPath", "expression": "$.code", "expected": "0"}]
    steps = [{"id": "st-1", "endpoint": "GET /admin/warehouses", "assertions": assertions}]
    result = scenario_repair.repair_draft("payment", steps, [], "st-1")
    assert result["steps"][0]["assertions"] == assertions
    assert all(action["kind"] != "relax_assertion" for action in result["actions"])
