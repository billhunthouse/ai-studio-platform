"""Regression cases for old UI paths that previously manufactured successful results."""
import ast
from uuid import uuid4

import pytest

from app.ui_executor import _run_assert
from app.ui_step_compiler import StepIR, compile_case, to_playwright_script
from app.store import store


class AlivePage:
    def locator(self, _):
        return self

    def count(self):
        return 1


def test_unknown_business_assertion_is_not_page_liveness():
    ok, detail = _run_assert(AlivePage(), {"expectation": "订单金额必须与批准预期一致"})
    assert ok is False
    assert "NEEDS_REVIEW" in detail
    assert not StepIR("assert", {"expectation": "业务正确"}, "验证业务").executable


def test_po_does_not_erase_original_business_expectation():
    case = compile_case({"id": "truth-order", "module": "订单", "title": "订单详情",
                         "steps": ["进入订单详情"], "expected": "订单金额等于128.50"})
    assert any(step["args"].get("expectation") == "订单金额等于128.50" for step in case["steps"])
    assert case["summary"]["ready"] is False


def test_governed_asset_case_cannot_fall_back_to_legacy_title_po():
    for extra in ({"automationIntent": {"steps": []}}, {"source": "authorized-acceptance-fixture"}):
        result = compile_case({"id": "governed", "title": "订单列表", "module": "订单", **extra})
        assert result['summary']['ready'] is False
        assert result['summary']['uiRunnable'] is False
        assert result['summary']['executable'] == 0
        assert result['summary']['binding']['risk'] == 'governed_runtime'


def test_unknown_export_is_executable_failure_not_pass():
    source = to_playwright_script({"baseUrl": "http://127.0.0.1", "caseId": "unknown", "caseTitle": "未知步骤",
                                   "steps": [{"keyword": "unknown", "args": {}, "raw": "业务操作",
                                              "confidence": "low", "note": "没有资产"}]})
    tree = ast.parse(source)
    assert not any(isinstance(node, ast.Pass) for node in ast.walk(tree))
    main = next(node for node in tree.body if isinstance(node, ast.If))
    assert any(isinstance(node, ast.Raise) and node.exc is None for node in ast.walk(main))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run")
    namespace = {}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "generated", "exec"), {"BASE": "http://local"}, namespace)
    class Page:
        def goto(self, _): pass
    with pytest.raises(RuntimeError, match="NEEDS_REVIEW"):
        namespace["run"](Page())


def test_old_ui_run_never_creates_synthetic_success(app_client, admin_headers):
    key = "US-truth-" + uuid4().hex
    store.put("uiScripts", key, {"id": key, "projectId": "ecommerce", "name": "unverified", "content": "pass"})
    before = {row["id"] for row in store.all("uiRuns", "ecommerce")}
    try:
        response = app_client.post("/api/v1/ui/runs", headers=admin_headers,
                                   json={"scriptId": key, "browser": "Chromium"})
        assert response.status_code == 409, response.text
        assert {row["id"] for row in store.all("uiRuns", "ecommerce")} == before
    finally:
        store.delete("uiScripts", key)
