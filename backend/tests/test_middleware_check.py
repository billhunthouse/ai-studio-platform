"""中间件校验：Redis/MQ 真实执行分支与运行评审联动。"""
from __future__ import annotations

from unittest.mock import patch

from app import middleware_check as mw
from app.case_runner import Env, review_run, run_case

ENV = Env(
    base_url="http://127.0.0.1:8086", admin_user="a", admin_pass="b",
    c_phone="13800000001", c_sms="123456",
)


def test_compare_expectations() -> None:
    assert mw._compare("1", "1")
    assert mw._compare("abc", "包含:bc")
    assert mw._compare("", "空")
    assert mw._compare("x", "非空")
    assert mw._compare(3, ">=2", numeric=True)
    assert not mw._compare(1, ">=2", numeric=True)
    assert not mw._compare("1", "")


def test_redis_not_configured_is_skipped() -> None:
    result = mw.run_redis_check(
        {"type": "redis", "target": "k", "command": "GET", "expectation": "1"}, ENV)
    assert result["status"] == "未执行"
    assert "redisUrl" in result["note"]


def test_redis_get_and_ttl(monkeypatch) -> None:
    env = Env(**{**ENV.__dict__, "redis_url": "redis://127.0.0.1:6379/0"})

    def fake_command(url, *args):
        if args[0] == "GET":
            return "1"
        if args[0] == "TTL":
            return 30
        return None

    monkeypatch.setattr(mw, "_redis_command", fake_command)
    get_result = mw.run_redis_check(
        {"type": "redis", "target": "login:fail:x", "command": "GET", "expectation": "1"}, env)
    assert get_result["status"] == "通过"
    assert get_result["actual"] == "1"

    ttl_result = mw.run_redis_check(
        {"type": "redis", "target": "login:fail:x", "command": "TTL", "expectation": ">=10"}, env)
    assert ttl_result["status"] == "通过"


def test_hget_requires_field() -> None:
    env = Env(**{**ENV.__dict__, "redis_url": "redis://127.0.0.1:6379/0"})
    result = mw.run_redis_check(
        {"type": "redis", "target": "h", "command": "HGET", "expectation": "1"}, env)
    assert result["status"] == "错误"
    assert "field" in result["note"]


def test_mq_requires_configuration() -> None:
    result = mw.run_checks(ENV, {"middlewareChecks": [
        {"type": "mq", "target": "order.created", "command": "断言存在",
         "expectation": "存在", "enabled": True},
    ]})[0]
    assert result["status"] == "未执行"
    assert "MQ" in result["note"]


def test_review_failed_middleware_downgrades() -> None:
    review = review_run(
        {}, env=ENV, status=200, verdict="通过", detail="", db_full=None,
        middleware_results=[{
            "type": "redis", "target": "k", "command": "GET",
            "expected": "1", "actual": "0", "status": "失败", "required": False,
        }],
    )
    assert review["verdict"] == "不符"
    assert review["needsAttention"] is True
    assert any(cp["layer"] == "Redis校验" and cp["status"] == "失败" for cp in review["checkpoints"])


def test_review_required_not_executed_downgrades() -> None:
    review = review_run(
        {}, env=ENV, status=200, verdict="通过", detail="", db_full=None,
        middleware_results=[{
            "type": "redis", "target": "k", "command": "GET",
            "expected": "1", "actual": "", "status": "未执行", "required": True,
        }],
    )
    assert review["verdict"] == "无法执行"


def test_run_case_uses_middleware_results(monkeypatch) -> None:
    monkeypatch.setattr(mw, "run_checks", lambda env, case: [{
        "type": "redis", "target": "k", "command": "GET",
        "expected": "1", "actual": "0", "status": "失败",
        "note": "", "required": False,
    }])

    def fake_call(method, path, token, body, query, env=None, extra_headers=None, timeout=None):
        return 200, {"code": 0, "data": {}}, {"Content-Type": "application/json"}

    case = {
        "title": "中间件失败用例", "relatedApi": "GET /api/mw-test",
        "designMethod": "鉴权缺失",
        "assertions": [{"type": "状态码", "expression": "-", "expected": "200"}],
        "middlewareChecks": [{"type": "redis", "target": "k", "command": "GET",
                              "expectation": "1", "enabled": True}],
    }
    with patch("app.case_runner._call", fake_call), \
         patch("app.case_runner.TOKENS.for_path", return_value="token"):
        report = run_case(case)
    assert report["verdict"] == "不符"
    assert report["middlewareResults"][0]["status"] == "失败"
    assert any("中间件 redis" in line for line in report["execLog"])
