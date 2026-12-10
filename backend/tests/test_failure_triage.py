"""业务归因三分法（批次 5）：默认映射、改判覆盖、技术类别不变。"""
from __future__ import annotations

from app import failure_cluster


def test_default_mapping() -> None:
    assert failure_cluster.triage_of("网络") == "环境问题"
    assert failure_cluster.triage_of("鉴权") == "测试数据问题"
    assert failure_cluster.triage_of("请求参数") == "测试数据问题"
    assert failure_cluster.triage_of("服务端") == "缺陷候选"
    assert failure_cluster.triage_of("断言") == "缺陷候选"
    assert failure_cluster.triage_of("路由") == "缺陷候选"


def test_summarize_attaches_triage() -> None:
    items = [
        {"http": -1, "verdict": "无法执行", "detail": "连接超时", "title": "网络失败"},
        {"http": 500, "verdict": "不符", "detail": "server error", "title": "服务端失败"},
        {"http": 401, "verdict": "不符", "detail": "unauthorized", "title": "鉴权失败"},
        {"http": 200, "verdict": "通过", "detail": ""},
    ]
    failure_cluster.summarize(items)
    assert items[0]["triage"] == "环境问题"
    assert items[1]["triage"] == "缺陷候选"
    assert items[2]["triage"] == "测试数据问题"
    assert "triage" not in items[3]  # 通过项不参与归因


def test_triage_preserved_on_resummarize() -> None:
    """已经人工改判的项，重新聚类不得覆盖（人工结论优先）。"""
    item = {"http": 500, "verdict": "不符", "detail": "x", "title": "t", "triage": "测试数据问题", "triageBy": "张三"}
    failure_cluster.summarize([item])
    assert item["triage"] == "测试数据问题"
    assert item["category"] == "服务端"
