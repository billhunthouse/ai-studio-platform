"""AI 规则未执行时不能把引擎无问题误算为满分。"""
from app import skill_executor
from app.llm import LLMUnavailable


SKILL = {
    "id": "scoring-contract-test",
    "name": "评分契约测试",
    "rules": [
        {"ruleId": "RC-01", "severity": "blocker", "implementation": {"type": "engine"}},
        {"ruleId": "AI-01", "severity": "major", "implementation": {"type": "ai"}},
    ],
}


def test_ai_failed_with_clean_engine_scores_zero(monkeypatch):
    def unavailable(*args, **kwargs):
        raise LLMUnavailable("模型不可用")

    monkeypatch.setattr(skill_executor, "_run_ai_rules", unavailable)
    result = skill_executor.run_skill_rules(SKILL, "目标是让会员完成登录，验收标准为 3 天内可操作", "测试需求")
    assert result["engineIssues"] == 0
    assert result["status"] == "failed"
    assert result["score"] == 0
    assert result["summary"] == "AI 规则未执行，引擎规则未发现明显问题"


def test_ai_success_with_clean_rules_scores_full(monkeypatch):
    monkeypatch.setattr(skill_executor, "_run_ai_rules", lambda *args, **kwargs: [])
    result = skill_executor.run_skill_rules(SKILL, "目标是让会员完成登录，验收标准为 3 天内可操作", "测试需求")
    assert result["status"] == "ok"
    assert result["score"] == 100


def test_legacy_failed_dimension_scores_are_repaired_to_zero():
    from app import requirement_review as rr
    from app.store import store

    review_id = "RV-SCORE-REPAIR-TEST"
    record = {
        "id": review_id, "projectId": "score-repair-test", "requirementId": "REQ-SCORE-REPAIR-TEST",
        "title": "旧记录修复", "score": 96, "grade": "优秀", "verdict": "通过",
        "reviewedAt": "2026-12-15T00:00:00+08:00",
        "result": {
            "score": 96, "grade": "优秀", "verdict": "通过",
            "dimensions": [
                {"name": "需求完整性", "weight": 30, "status": "failed", "score": 85},
                {"name": "需求歧义", "weight": 25, "status": "failed", "score": 100},
                {"name": "业务规则", "weight": 25, "status": "failed", "score": 100},
                {"name": "验收标准", "weight": 20, "status": "failed", "score": 100},
            ],
            "issues": [], "stats": {"failedDimensions": ["需求完整性", "需求歧义", "业务规则", "验收标准"]},
        },
    }
    store.put("requirement_reviews", review_id, record)
    try:
        repaired = rr.latest_review("REQ-SCORE-REPAIR-TEST", "score-repair-test")
        assert repaired["score"] == 0
        assert repaired["grade"] == "严重不合格"
        assert repaired["verdict"] == "不通过"
        assert all(dim["score"] == 0 for dim in repaired["result"]["dimensions"])
        persisted = store.get("requirement_reviews", review_id, "score-repair-test")
        assert persisted["score"] == 0
    finally:
        store.delete("requirement_reviews", review_id)
