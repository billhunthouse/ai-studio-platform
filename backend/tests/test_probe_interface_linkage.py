"""关联率测量脚本的口径自测：保证「覆盖率/有效率/悬空引用」计算正确，避免基线被脚本 bug 污染。"""
from __future__ import annotations

import probe_interface_linkage as probe


def _api(method, path, service="svc"):
    return {"method": method, "path": path, "service": service}


def _case(case_id, related, case_type="api"):
    return {"id": case_id, "relatedApi": related, "caseType": case_type}


def test_measure_basic_rates() -> None:
    interfaces = [
        _api("GET", "/api/users/{id}"),
        _api("POST", "/api/orders"),
        _api("GET", "/api/payments"),
    ]
    cases = [
        _case("TC-1", "GET /api/users/{userId}"),   # 占位符不同也应命中
        _case("TC-2", "POST /api/orders"),
        _case("TC-3", "POST /api/orders"),
        _case("TC-4", "DELETE /api/ghosts"),        # 悬空引用
        _case("TC-5", "随便写的"),                    # 无法解析
    ]
    result = probe.measure(interfaces, cases)
    assert result["interfaces"] == 3
    assert result["coveredInterfaces"] == 2          # users + orders
    assert result["coverageRate"] == round(2 / 3, 4)
    assert result["apiCases"] == 5
    assert result["resolvableCases"] == 3
    assert result["caseRate"] == 0.6
    assert len(result["danglingRefs"]) == 1
    assert len(result["unparsableRefs"]) == 1
    assert "/api/payments" in result["uncovered"][0]


def test_measure_ignores_functional_and_archived_cases() -> None:
    interfaces = [_api("GET", "/api/a")]
    cases = [
        _case("TC-1", "GET /api/a"),
        {"id": "TC-2", "caseType": "functional", "relatedApi": "", "steps": []},
    ]
    result = probe.measure(interfaces, cases)
    assert result["apiCases"] == 1                    # 功能用例不计入分母
    assert result["coverageRate"] == 1.0


def test_normalize_paths() -> None:
    assert probe.normalize("/api/users/{id}?page=1") == "/api/users/*"
    assert probe.normalize("/api/users/") == "/api/users"
    assert probe.normalize("/") == "/"


def test_verdict_thresholds() -> None:
    small = {"interfaces": 3, "apiCases": 0, "coverageRate": 0.0}
    status, message = probe.verdict(small)
    assert status == "INSUFFICIENT"
    assert "数据不足" in message

    passing = {"interfaces": 20, "apiCases": 20, "coverageRate": 0.75}
    assert probe.verdict(passing)[0] == "PASS"

    failing = {"interfaces": 20, "apiCases": 20, "coverageRate": 0.5}
    assert probe.verdict(failing)[0] == "FAIL"


def test_per_service_breakdown() -> None:
    interfaces = [_api("GET", "/a", "订单"), _api("GET", "/b", "订单"), _api("GET", "/c", "用户")]
    cases = [_case("TC-1", "GET /a")]
    result = probe.measure(interfaces, cases)
    assert result["services"]["订单"] == {"total": 2, "covered": 1, "rate": 0.5}
    assert result["services"]["用户"]["rate"] == 0.0
