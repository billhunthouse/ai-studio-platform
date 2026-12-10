"""用量记账与统计（批次 7）。"""
from __future__ import annotations


def _fresh():
    from app.store import store
    for coll in ("llmUsage", "testCases"):
        for item in list(store.all(coll)):
            store.delete(coll, item["id"])


def test_record_and_summary(app_client, admin_headers) -> None:
    _fresh()
    from app import usage

    usage.record("deepseek-v4-pro", {"prompt": 100, "completion": 40}, "ecommerce")
    usage.record("deepseek-v4-pro", {"prompt": 200, "completion": 60}, "ecommerce")
    usage.record("gpt-4o-mini", {"prompt": 50, "completion": 10}, "P-other")

    data = app_client.get("/api/v1/usage/summary?days=30", headers=admin_headers).json()["data"]
    assert data["totalPrompt"] == 350
    assert data["totalCompletion"] == 110
    assert data["totalTokens"] == 460
    assert data["calls"] == 3
    models = {m["model"]: m for m in data["byModel"]}
    assert models["deepseek-v4-pro"]["tokens"] == 400
    assert models["gpt-4o-mini"]["tokens"] == 60
    assert len(data["trend"]) == 30, "趋势按天补齐"
    assert data["trend"][-1]["tokens"] == 460, "今天的用量体现在最后一格"


def test_adoption_rate(app_client, admin_headers) -> None:
    _fresh()
    from app.store import store
    store.put("testCases", "C1", {"id": "C1", "projectId": "ecommerce", "source": "挖掘联动生成", "status": "通过"})
    store.put("testCases", "C2", {"id": "C2", "projectId": "ecommerce", "source": "挖掘联动生成", "status": "待评审"})
    store.put("testCases", "C3", {"id": "C3", "projectId": "ecommerce", "source": "手工", "status": "通过"})
    data = app_client.get("/api/v1/usage/summary?days=7", headers=admin_headers).json()["data"]
    assert data["adoption"]["total"] == 2, "手工来源不计入 AI 采纳率分母"
    assert data["adoption"]["adopted"] == 1
    assert data["adoption"]["rate"] == 0.5


def test_empty_range_returns_zeros_not_fake(app_client, admin_headers) -> None:
    _fresh()
    data = app_client.get("/api/v1/usage/summary?days=7", headers=admin_headers).json()["data"]
    assert data["totalTokens"] == 0 and data["calls"] == 0
    assert all(point["tokens"] == 0 for point in data["trend"])
    assert data["adoption"]["rate"] is None, "无 AI 用例时采纳率为空而非 0"


def test_record_failure_does_not_break_call(app_client, admin_headers) -> None:
    """记账异常必须被吞掉，不影响调用方。"""
    from app import usage
    from app.store import store

    class Boom:
        def put(self, *a, **k):
            raise RuntimeError("db down")

    original = usage.store
    usage.store = Boom()  # type: ignore[assignment]
    try:
        usage.record("m", {"prompt": 1, "completion": 1})  # 不应抛异常
    finally:
        usage.store = original
    assert True
