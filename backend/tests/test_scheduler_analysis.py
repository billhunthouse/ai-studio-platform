"""地基一 W4：cron 调度 + AI 归因（白名单清洗 / 降级 / 跳过模型）的验收测试。"""
from __future__ import annotations

from datetime import datetime

import pytest

from app import failure_analysis, scheduler
from app.llm import LLMUnavailable


# ---------------------------------------------------------------- cron 解析
def test_cron_matches() -> None:
    m = scheduler.cron_matches
    assert m("0 2 * * *", datetime(2026, 11, 30, 2, 0))
    assert not m("0 2 * * *", datetime(2026, 11, 30, 2, 1))
    assert m("*/15 * * * *", datetime(2026, 11, 30, 10, 45))
    assert not m("*/15 * * * *", datetime(2026, 11, 30, 10, 46))
    assert m("0 9-18 * * *", datetime(2026, 11, 30, 12, 0))
    assert m("0 9 * * 1", datetime(2026, 11, 30, 9, 0))   # 2026-11-30 是周一
    assert not m("0 9 * * 2", datetime(2026, 11, 30, 9, 0))
    assert m("0 0 1 * *", datetime(2026, 12, 1, 0, 0))
    assert m("0 0 * * 0", datetime(2026, 11, 29, 0, 0))   # 周日
    # 日+周同时受限 → 并集（cron 惯例）
    assert m("0 0 15 * 3", datetime(2026, 11, 25, 0, 0))  # 周三但非 15 日 → 仍匹配
    assert not m("bad cron", datetime(2026, 11, 30, 2, 0))
    assert not m("61 * * * *", datetime(2026, 11, 30, 2, 0))


# ---------------------------------------------------------------- 调度 tick
def test_tick_dispatches_and_dedupes(app_client, admin_headers, monkeypatch) -> None:
    from app.store import store

    suite = app_client.post(
        "/api/v1/api-suites", headers=admin_headers,
        json={"name": "W4 定时套件", "cron": "0 2 * * *", "count": 0},
    ).json()["data"]
    disabled = app_client.post(
        "/api/v1/api-suites", headers=admin_headers,
        json={"name": "W4 停用套件", "cron": "0 2 * * *", "count": 0},
    ).json()["data"]
    disabled["status"] = "停用"
    store.put("suites", disabled["id"], disabled)

    calls: list[dict] = []

    def fake_dispatch(pid, name, type_, trigger, *, kind, payload):
        calls.append({"pid": pid, "name": name, "trigger": trigger, "kind": kind, "payload": payload})
        return {"id": f"T-FAKE-{len(calls)}"}

    monkeypatch.setattr(scheduler.task_runner, "dispatch", fake_dispatch)

    due = datetime(2026, 11, 30, 2, 0)
    first = scheduler.tick(due)
    # 种子套件 S-1（cron 同为 0 2 * * *）与新建套件都应被派发；停用的不派发
    mine = [c for c in calls if c["payload"] == {"suiteId": suite["id"]}]
    assert len(mine) == 1
    assert mine[0]["trigger"] == "定时调度"
    assert mine[0]["kind"] == "api_suite_run"
    assert all(c["payload"]["suiteId"] != disabled["id"] for c in calls)
    assert len(first) == len(calls)

    # 同一分钟不重复派发（lastScheduleAt 落库去重）
    assert scheduler.tick(due) == []
    count_after_dedup = len(calls)
    # 下一分钟（cron 不匹配）也不派发
    assert scheduler.tick(datetime(2026, 11, 30, 2, 1)) == []
    assert len(calls) == count_after_dedup


# ---------------------------------------------------------------- AI 归因
def _report(failures=None, clusters=None):
    return {
        "id": "R-W4", "projectId": "ecommerce", "name": "W4 报告",
        "failures": failures if failures is not None else [
            {"case": "登录接口", "error": "HTTP 401", "category": "鉴权"},
            {"case": "订单接口", "error": "HTTP 500", "category": "服务端"},
        ],
        "clusters": clusters if clusters is not None else {"鉴权": 1, "服务端": 1},
    }


def test_analysis_skips_model_when_all_passed(monkeypatch) -> None:
    called = []
    monkeypatch.setattr(failure_analysis, "chat_json", lambda *a: called.append(a) or {})
    result = failure_analysis.analyze_report(_report(failures=[], clusters={}))
    assert result["status"] == "skipped"
    assert called == []  # 不为「没问题」付 token


def test_analysis_ok_and_cached(app_client, admin_headers, monkeypatch) -> None:
    from app.store import store

    store.put("reports", "R-W4", _report())
    monkeypatch.setattr(failure_analysis, "chat_json", lambda *a: {
        "summary": "鉴权配置错误与下游服务异常并存",
        "categories": [
            {"category": "鉴权", "explanation": "令牌过期", "suggestions": ["检查令牌签发"]},
            {"category": "服务端", "explanation": "下游 500", "suggestions": ["看服务日志"]},
        ],
    })
    resp = app_client.post("/api/v1/api-reports/R-W4/ai-analysis", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["status"] == "ok"
    assert len(data["categories"]) == 2
    assert data["conflicts"] == []
    # 结果已随报告落库（缓存），再次请求命中缓存
    cached = app_client.post("/api/v1/api-reports/R-W4/ai-analysis", headers=admin_headers).json()["data"]
    assert cached["generatedAt"] == data["generatedAt"]


def test_analysis_sanitizes_out_of_scope(app_client, admin_headers, monkeypatch) -> None:
    from app.store import store

    store.put("reports", "R-W4B", {**_report(), "id": "R-W4B"})
    monkeypatch.setattr(failure_analysis, "chat_json", lambda *a: {
        "summary": "归因",
        "verdict": "全部赖前端",  # 越界字段
        "categories": [
            {"category": "鉴权", "explanation": "令牌问题", "suggestions": ["重发令牌"], "confidence": 0.9},
            {"category": "数据库", "explanation": "模型编造的类别", "suggestions": []},  # 报告中不存在
        ],
    })
    data = app_client.post("/api/v1/api-reports/R-W4B/ai-analysis", headers=admin_headers).json()["data"]
    assert data["status"] == "ok"
    assert [c["category"] for c in data["categories"]] == ["鉴权"]
    assert "confidence" not in data["categories"][0]
    text = "；".join(data["conflicts"])
    assert "越界字段" in text and "不存在" in text and "未覆盖" in text


def test_analysis_unavailable_degrades(app_client, admin_headers, monkeypatch) -> None:
    from app.store import store

    store.put("reports", "R-W4C", {**_report(), "id": "R-W4C"})

    def boom(*_args):
        raise LLMUnavailable("未配置 LLM_API_KEY")

    monkeypatch.setattr(failure_analysis, "chat_json", boom)
    resp = app_client.post("/api/v1/api-reports/R-W4C/ai-analysis", headers=admin_headers)
    assert resp.status_code == 200  # 页面仍可用，规则聚类照常展示
    data = resp.json()["data"]
    assert data["status"] == "unavailable"
    assert "LLM_API_KEY" in data["reason"]
    # 报告上的规则聚类不受影响
    report = store.get("reports", "R-W4C", "ecommerce")
    assert report["clusters"] == {"鉴权": 1, "服务端": 1}
    assert "aiAnalysis" not in report  # 失败不写缓存，下次可重试
