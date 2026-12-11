"""AI 归因输出精简：只保留第一句与有限条建议。"""
from __future__ import annotations

from app.failure_analysis import _concise, _sanitize


def test_concise_takes_first_sentence_and_truncates() -> None:
    assert _concise("核心原因。后续长解释", 20) == "核心原因"
    assert _concise("一二三四五六七八九十", 5) == "一二三四五…"
    assert _concise("第一句；第二句", 40) == "第一句"


def test_sanitize_limits_summary_explanation_suggestions() -> None:
    raw = {
        "summary": "更新属性落库值不一致。第二句不复述",
        "categories": [{
            "category": "断言",
            "explanation": "name 落库值与期望不一致。这里还有很多细节不应展示",
            "suggestions": ["核对入参。补充说明", "检查更新 SQL", "复核历史数据", "第四条应丢弃"],
        }],
    }
    cleaned, conflicts = _sanitize(raw, {"断言": 1})
    assert cleaned["summary"] == "更新属性落库值不一致"
    assert cleaned["categories"][0]["explanation"] == "name 落库值与期望不一致"
    assert len(cleaned["categories"][0]["suggestions"]) == 3
    assert all("。" not in item for item in cleaned["categories"][0]["suggestions"])
    assert conflicts == []


def test_sanitize_drops_unknown_category() -> None:
    cleaned, conflicts = _sanitize({
        "summary": "x", "categories": [{"category": "不存在", "explanation": "y", "suggestions": []}],
    }, {"断言": 1})
    assert cleaned["categories"] == []
    assert any("不存在" in item for item in conflicts)
