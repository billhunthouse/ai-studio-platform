"""API 用例自动化三轴：可执行性由 API 执行器决定，不依赖 UI 编译链。"""
from __future__ import annotations

from app.case_automation import sync_api_automation


def test_api_case_with_endpoint_is_executable():
    case = {"id": "TC-A1", "caseType": "api", "relatedApi": "POST /admin/files/upload"}
    sync_api_automation(case)
    assert case["automationFeasibility"] == "feasible"
    assert case["automationImplementation"] == "executable"
    assert case["automationVerification"] == "never_run"


def test_api_verification_follows_last_run():
    case = {"id": "TC-A2", "caseType": "api", "relatedApi": "GET /admin/reviews",
            "lastRun": {"verdict": "通过"}}
    sync_api_automation(case)
    assert case["automationVerification"] == "passed"
    case["lastRun"] = {"verdict": "不符"}
    sync_api_automation(case)
    assert case["automationVerification"] == "failed"


def test_functional_case_keeps_ui_compile_result():
    case = {"id": "TC-F1", "caseType": "functional", "automationImplementation": "skeleton"}
    before = dict(case)
    sync_api_automation(case)
    assert case == before


def test_api_case_without_endpoint_stays_unautomated():
    case = {"id": "TC-A3", "caseType": "api", "relatedApi": ""}
    before = dict(case)
    sync_api_automation(case)
    assert case == before
