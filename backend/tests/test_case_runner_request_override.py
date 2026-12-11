"""用例级请求覆盖：显式 requestBody / requestHeaders / requestQuery 优先于契约构造。"""
from __future__ import annotations

from unittest.mock import patch

from app.case_runner import run_case


def _fake_call(captured: dict):
    def call(method, path, token, body, query, env=None, extra_headers=None, timeout=None):
        captured.update({"method": method, "path": path, "token": token,
                         "body": body, "query": query, "extra_headers": extra_headers or {},
                         "timeout": timeout})
        return 200, {"code": 0, "data": {}}, {"Content-Type": "application/json"}
    return call


def test_explicit_request_body_headers_and_query() -> None:
    captured: dict = {}
    case = {
        "title": "显式请求配置", "relatedApi": "POST /api/orders",
        "designMethod": "鉴权缺失",  # 不触发令牌获取
        "requestBody": {"spuId": "S-1", "amount": 9.9},
        "requestHeaders": {"X-Tenant": "t1"},
        "requestQuery": "page=2&size=1",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
    }
    with patch("app.case_runner._call", _fake_call(captured)), \
         patch("app.case_runner.TOKENS.for_path", return_value="token"):
        report = run_case(case)
    assert captured["body"] == {"spuId": "S-1", "amount": 9.9}
    assert captured["query"] == "?page=2&size=1"
    assert captured["extra_headers"]["X-Tenant"] == "t1"
    assert captured["extra_headers"]["X-Request-Id"].startswith("aitp-")
    assert report["verdict"] == "通过"


def test_absent_request_body_keeps_contract_build() -> None:
    captured: dict = {}
    case = {
        "title": "契约构造", "relatedApi": "POST /api/orders",
        "designMethod": "鉴权缺失",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
    }
    with patch("app.case_runner._call", _fake_call(captured)), \
         patch("app.case_runner.TOKENS.for_path", return_value="token"), \
         patch("app.case_runner.build_body", return_value={"built": True}) as build:
        run_case(case, schema_lookup=lambda path, method: {"bodyFields": [{"name": "a"}]})
    build.assert_called_once()
    assert captured["body"] == {"built": True}
