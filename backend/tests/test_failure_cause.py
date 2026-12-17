"""失败原因归因：环境 / 脚本 / 缺陷 / 待判定。"""
from __future__ import annotations

from app import failure_cause


def cause(item, source="api"):
    result = failure_cause.classify(item, source)
    return result["cause"] if result else None


def test_environment_failures() -> None:
    assert cause({"verdict": "无法执行", "detail": "connection refused"}) == "environment"
    assert cause({"verdict": "不符", "http": 503, "detail": "bad gateway"}) == "environment"
    assert cause({"verdict": "不符", "http": 401, "detail": "unauthorized"}) == "environment"


def test_script_failures() -> None:
    assert cause({"verdict": "不符", "http": 404, "detail": "not found"}) == "script"
    assert cause({"verdict": "无法执行", "detail": "请求体字段缺失，无法构造"}) == "script"
    assert cause({"verdict": "失败", "detail": "selector not found: #submit"}, "webui") == "script"
    assert cause({"verdict": "失败", "detail": "element not found"}, "webui") == "script"


def test_bug_failures() -> None:
    assert cause({"verdict": "不符", "http": 500, "detail": "internal error"}) == "bug"
    assert cause({"verdict": "不符", "http": 200, "code": 50000,
                  "detail": "期望 HTTP 200，实际业务码非 0"}) == "bug"
    assert cause({"verdict": "不符", "http": 200, "detail": "断言失败：code 期望 0 实际 1"}) == "bug"


def test_unknown_and_pass() -> None:
    assert cause({"verdict": "通过", "http": 200}) is None
    assert cause({"verdict": "不符", "http": 200, "detail": "无法确定"}) == "unknown"


def test_annotate_and_summarize() -> None:
    rows = [
        {"verdict": "不符", "http": 500, "detail": "server error"},
        {"verdict": "无法执行", "detail": "timeout"},
        {"verdict": "通过", "http": 200},
    ]
    failure_cause.annotate(rows)
    assert rows[0]["failureCause"] == "bug"
    assert rows[1]["failureCause"] == "environment"
    assert failure_cause.summarize(rows) == {"environment": 1, "script": 0, "bug": 1, "unknown": 0}
