"""来源章节归属 + 补充生成去重：纯函数回归。"""
from __future__ import annotations

from app.case_sections import infer_section
from agents.case_agent import classify_duplicates, normalize_title, title_similarity


def test_infer_section_from_case_type() -> None:
    assert infer_section({"title": "主流程成功", "type": "正向"}) == "acceptance"
    assert infer_section({"title": "非法参数", "type": "异常"}) == "exception"
    assert infer_section({"title": "参数边界", "type": "边界"}) == "exception"
    assert infer_section({"title": "响应时间达标", "type": "非功能"}) == "nfr"
    assert infer_section({"title": "一条无法归类的用例"}) is None
    # 已标注的不能被覆盖
    assert infer_section({"title": "xxx", "type": "异常", "sourceSection": "acceptance"}) == "acceptance"


def test_title_normalize_and_similarity() -> None:
    assert normalize_title("验收点1：订单正常流程") == normalize_title("验收点 1  订单正常流程 ")
    assert title_similarity("订单提交主流程成功", "订单提交主流程成功") == 1.0
    assert title_similarity("短", "短标题") == 0.0
    assert title_similarity("订单提交主流程成功", "完全不相干的测试标题") < 0.76


def test_classify_duplicates_exact_and_suspect() -> None:
    candidates = [
        {"title": "验收点1：订单正常流程"},
        {"title": "订单提交主流程成功校验"},
        {"title": "订单提交主流程成功校验"},
        {"title": "安全测试：未登录访问订单列表"},
    ]
    fresh, exact, suspects = classify_duplicates(
        candidates, ["验收点1：订单正常流程", "订单提交主流程成功"])
    assert [c["title"] for c in fresh] == ["安全测试：未登录访问订单列表"]
    assert exact == ["验收点1：订单正常流程"]
    assert any(s["title"] == "订单提交主流程成功校验" for s in suspects)

    # 人工放行的疑似重复进入新增；标题完全一致的仍然跳过
    fresh, exact, suspects = classify_duplicates(
        candidates,
        ["验收点1：订单正常流程", "订单提交主流程成功"],
        {"订单提交主流程成功校验"},
    )
    assert len(fresh) == 2
    assert exact == ["验收点1：订单正常流程"]
    assert suspects == []


def test_divergent_scenario_suffix_is_not_duplicate() -> None:
    candidates = [
        {"title": "【AI助手】商城 C 端 AI 助手浮窗（商品/知识订单）- 验收标准2"},
        {"title": "【AI助手】商城 C 端 AI 助手浮窗（商品/知识订单）- 业务规则1"},
    ]
    fresh, exact, suspects = classify_duplicates(
        candidates, ["商城 C 端 AI 助手浮窗（商品/知识订单）-主流程成功"])
    assert fresh == candidates
    assert exact == [] and suspects == []


def test_same_flow_suffix_remains_suspect() -> None:
    fresh, exact, suspects = classify_duplicates(
        [{"title": "词书-App流程"}], ["词书-主流程成功"])
    assert fresh == [] and exact == []
    assert suspects and suspects[0]["score"] >= 0.55
