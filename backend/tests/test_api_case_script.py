"""api_case_script 回归：API 用例落库时同步产出可独立运行的 pytest 脚本。"""
from __future__ import annotations

from app import api_case_script, requirement_case_gen


def _api_case() -> dict:
    return {
        "id": "TC-999", "title": "创建订单-正常调用", "relatedApi": "POST /api/orders",
        "caseType": "api", "requirementId": "REQ-001",
        "designMethod": "等价类划分", "requestBody": {"skuId": 1},
        "assertions": [
            {"type": "状态码", "expression": "-", "expected": "200"},
            {"type": "JSONPath", "expression": "$.code", "expected": "0"},
        ],
    }


def test_to_pytest_renders_runnable_script() -> None:
    script = api_case_script.to_pytest(_api_case())
    assert "def test_tc_999():" in script
    assert "PATH = '/api/orders'" in script
    assert "METHOD = 'POST'" in script
    assert "assert status == 200" in script
    assert "BASE_URL" in script and "_token()" in script
    compile(script, "case.py", "exec")  # 语法必须可编译


def test_to_pytest_rejects_unparsable_related_api() -> None:
    case = _api_case()
    case["relatedApi"] = "订单接口"
    assert api_case_script.to_pytest(case) == ""


def test_script_without_body_is_valid_python() -> None:
    case = _api_case()
    case.pop("requestBody")
    case["relatedApi"] = "GET /admin/reviews"
    script = api_case_script.to_pytest(case)
    assert "BODY = None" in script and "null" not in script
    compile(script, "case.py", "exec")


def test_jsonpath_and_field_assertions_follow_expression() -> None:
    case = _api_case()
    case["relatedApi"] = "GET /admin/reviews"
    case.pop("requestBody", None)
    case["assertions"] = [
        {"type": "JSONPath", "expression": "$.data.total", "expected": "4"},
        {"type": "响应字段存在", "expression": "$.data.records", "expected": "非空"},
    ]
    script = api_case_script.to_pytest(case)
    assert "_dig(data, '$.data.total')" in script
    assert "_dig(data, '$.data.records')" in script
    assert "data.get('code')" not in script
    compile(script, "case.py", "exec")


def test_put_case_attaches_script_for_api_type() -> None:
    pid = "ecommerce"
    doc = {
        "title": "脚本挂载回归-脚本挂载回归", "module": "订单", "type": "正向",
        "priority": "P1", "caseType": "api", "relatedApi": "GET /api/script-regression/orders",
        "precondition": "无", "steps": ["调用接口"], "expected": "200",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
        "requirementId": "REQ-SCRIPT-REGRESSION",
    }
    keys: set[tuple[str, str, str]] = set()
    placed = requirement_case_gen._put_case(pid, doc, keys)
    assert placed is not None
    case_id, _status = placed

    from app.store import store
    saved = store.get("testCases", case_id) or {}
    assert saved.get("script"), "API 用例落库必须携带 script"
    assert "GET /api/script-regression/orders".split()[1] in saved["script"]

    # 功能用例不挂脚本
    placed2 = requirement_case_gen._put_case(pid, {**doc, "title": "功能用例不挂脚本",
                                                   "caseType": "functional", "relatedApi": ""}, keys)
    assert placed2 is not None
    saved2 = store.get("testCases", placed2[0]) or {}
    assert not saved2.get("script")

    # 清场
    store.delete("testCases", case_id)
    store.delete("testCases", placed2[0])
