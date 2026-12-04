"""需求质量评估：问题类型归一化与跨维度去重回归测试。"""
from __future__ import annotations

from app import requirement_review as rr


def _issue(title: str, severity: str = "major", detail: str = "", rule_id: str | None = None) -> dict:
    return {"title": title, "severity": severity, "detail": detail or title, "ruleId": rule_id}


class TestIssueTypeNormalization:
    def test_acceptance_variants_merge_into_one_type(self):
        titles = [
            "验收标准缺失", "验收标准完全缺失", "缺少验收标准",
            "完全缺失验收标准", "无验收标准", "验收标准缺失，需求不可验证",
        ]
        assert {rr.issue_type(_issue(t))[0] for t in titles} == {"acceptance_missing"}

    def test_exclude_prevents_missing_issue_being_classified_as_unquantifiable(self):
        assert rr.issue_type(_issue("验收标准缺失，需求不可测试"))[0] == "acceptance_missing"
        assert rr.issue_type(_issue("验收标准不可量化、不可测试"))[0] == "acceptance_unquantifiable"

    def test_engine_rule_id_takes_priority(self):
        assert rr.issue_type(_issue("任意标题", rule_id="RC-04"))[0] == "acceptance_missing"
        assert rr.issue_type(_issue("任意标题", rule_id="RC-02"))[0] == "role_permission"

    def test_unknown_title_keeps_original_as_type(self):
        key, name = rr.issue_type(_issue("成就徽章的配色与竞品不一致"))
        assert key == "other:成就徽章的配色与竞品不一致"
        assert name == "成就徽章的配色与竞品不一致"


class TestDedupeIssues:
    def test_keeps_most_severe_per_type(self):
        issues = [
            _issue("验收标准缺失", "major", "短"),
            _issue("验收标准完全缺失", "blocker", "长证据" * 10),
            _issue("角色与权限未定义", "major", "权限"),
        ]
        out = rr.dedupe_issues(issues)
        assert len(out) == 2
        acc = [i for i in out if i["type"] == "acceptance_missing"][0]
        assert acc["severity"] == "blocker"
        assert acc["title"] == "验收标准完全缺失"

    def test_same_severity_keeps_longer_detail(self):
        issues = [
            _issue("验收标准缺失", "blocker", "短"),
            _issue("缺少验收标准", "blocker", "更完整的证据描述" * 5),
        ]
        out = rr.dedupe_issues(issues)
        assert len(out) == 1
        assert "更完整" in out[0]["detail"]

    def test_does_not_mutate_input_and_is_idempotent(self):
        issues = [
            _issue("验收标准缺失", "blocker", "a"),
            _issue("验收标准完全缺失", "major", "b"),
        ]
        snapshot = [dict(i) for i in issues]
        out = rr.dedupe_issues(issues)
        assert issues == snapshot
        assert rr.dedupe_issues(out) == out


class TestEvaluateRequirementDedupe:
    def test_evaluate_dedupes_across_dimensions(self, monkeypatch):
        monkeypatch.setattr(rr, "_gather_context_react", lambda *a, **k: ("", [], {}))

        def fake_run(skill, text, title):
            by_key = {
                "completeness": [_issue("验收标准缺失", "major", "短")],
                "acceptance": [_issue("验收标准完全缺失", "blocker", "详细证据" * 10)],
                "businessRules": [_issue("角色与权限未定义", "major", "权限")],
                "ambiguity": [_issue("模糊量词「一些」", "minor", "模糊")],
            }
            return {
                "key": skill["key"], "skillId": skill["skillId"], "name": skill["name"],
                "weight": skill["weight"], "score": 50, "summary": "",
                "issues": by_key.get(skill["key"], []), "status": "ok",
            }

        monkeypatch.setattr(rr.skill_executor, "run_skill_rules", fake_run)
        result = rr.evaluate_requirement("测试需求", "正文")

        assert result["rawIssueCount"] == 4
        assert len(result["issues"]) == 3  # 三个验收标准类问题合并为一条
        assert result["stats"]["blocker"] == 1
        assert result["stats"]["major"] == 1
        assert result["stats"]["minor"] == 1
        assert len(result["dimensions"][0]["issues"]) == 1  # 维度原始问题仍可追溯
        assert all("type" in i for i in result["issues"])


class TestReviewOverviewCompatibility:
    def test_legacy_records_aggregated_by_type(self):
        """历史记录无 type 字段且重复报同类问题，概览仍按类型聚合（无需重跑）。"""
        from app.store import store

        record = {
            "id": "RV-TEST-DEDUPE", "projectId": "P-test-dedupe", "requirementId": "REQ-DEDUP-1",
            "title": "测试需求", "score": 30, "grade": "严重不合格", "verdict": "不通过",
            "reviewedAt": "2026-12-04T12:00:00+08:00",
            "result": {
                "dimensions": [], "score": 30, "grade": "严重不合格", "verdict": "不通过",
                "issues": [
                    _issue("验收标准缺失", "blocker", "短"),
                    _issue("验收标准完全缺失", "blocker", "长证据" * 10),
                    _issue("缺少验收标准", "major", "引擎规则"),
                    _issue("角色与权限未定义", "major", "权限"),
                ],
                "stats": {"blocker": 3, "major": 2, "minor": 0, "suggestion": 0},
            },
        }
        store.put("requirement_reviews", "RV-TEST-DEDUPE", record)
        try:
            ov = rr.review_overview("P-test-dedupe")
            assert ov["issueDistribution"] == {"blocker": 1, "major": 1, "minor": 0, "suggestion": 0}
            assert [t["title"] for t in ov["topIssues"]] == ["验收标准缺失", "角色与权限缺失"]
            assert ov["topIssues"][0]["count"] == 1
        finally:
            store.delete("requirement_reviews", "RV-TEST-DEDUPE")
