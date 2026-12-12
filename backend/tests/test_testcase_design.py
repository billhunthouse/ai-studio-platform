from __future__ import annotations

from pathlib import Path

from app.testcase_design.service import build_preview, generate_drafts

REQUIREMENT = {
    "id": "REQ-TCD-1",
    "title": "加入购物车",
    "description": "选择规格后加入购物车",
    "points": [],
    "priority": "P0",
    "version": "v1",
}
ANALYSIS = {
    "reqId": "REQ-TCD-1",
    "title": "加入购物车",
    "ac": ["用户可选择规格后加入购物车"],
    "rules": [("同一 SKU 累加数量", "需求正文")],
    "negs": [("N1", "库存不足时不得加购")],
    "nfr": ["接口响应不超过 500ms"],
    "apis": [{
        "id": "a1", "method": "POST", "path": "/api/cart/items",
        "summary": "加购", "params": [{"name": "skuId"}], "bodyFields": [],
    }],
    "tables": [],
}


def test_preview_uses_bundled_skill_and_quality_gate():
    preview = build_preview(REQUIREMENT, ANALYSIS, [], "ecommerce")
    assert preview["engine"] == "skill"
    assert preview["skillVersion"] == "1.0.0"
    assert preview["sourceLevel"] == "L0"
    assert preview["qualityScore"] >= 90
    assert preview["candidateCount"] == preview["newCount"] > 0
    assert len(preview["fresh"]) == preview["newCount"]


def test_generate_returns_review_drafts_with_skill_metadata():
    result = generate_drafts(REQUIREMENT, ANALYSIS, [], "ecommerce")
    assert result["generated"] > 0
    assert result["skillVersion"] == "1.0.0"
    assert len(result["skillSha256"]) == 64
    for draft in result["drafts"]:
        assert draft["status"] == "待评审"
        assert draft["source"] == "test-case-designer"
        assert draft["requirementId"] == "REQ-TCD-1"
        assert draft["projectId"] == "ecommerce"
        assert draft["verify"]
        assert draft["automationLevel"] in {"A", "B", "C", "D"}


def test_router_never_calls_legacy_case_agent_generator():
    router = Path(__file__).resolve().parents[1] / "app" / "routers" / "testing.py"
    text = router.read_text(encoding="utf-8")
    assert "case_agent.generate_for_requirement(" not in text
    assert "_agent_generate_impl" not in text


def test_exact_title_duplicates_are_skipped():
    existing = [{"id": "TC-1", "title": "加入购物车-验收标准1"}]
    result = generate_drafts(REQUIREMENT, ANALYSIS, existing, "ecommerce")
    assert result["exactSkipped"] >= 1
    assert all(d["title"] != "加入购物车-验收标准1" for d in result["drafts"])
