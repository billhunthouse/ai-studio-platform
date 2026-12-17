"""Unified test case generation service.

All callers must go through the bundled platform skill. There is no engine
dispatch and no fallback to the legacy case_agent generator.
"""

from __future__ import annotations

from typing import Any

from agents.case_agent import classify_duplicates

from ..skills.registry import CORE_SKILL_ID, registry
from . import input_builder, mapper
from .skill import TestCaseDesignerSkill

SECTION_LABELS = {
    "normal": "acceptance",
    "abnormal": "exception",
    "boundary": "exception",
    "permission": "exception",
    "security": "exception",
    "state": "acceptance",
    "concurrency": "acceptance",
    "regression": "acceptance",
}


def _context(requirement: dict[str, Any], analysis: dict[str, Any] | None,
             existing: list[dict[str, Any]] | None, project_id: str):
    skill = registry.get(CORE_SKILL_ID)
    payload = input_builder.build(skill, requirement, analysis, existing, project_id)
    designer = skill.entrypoint(skill) if skill.entrypoint else TestCaseDesignerSkill(skill)
    return skill, payload, designer


def _selected_cases(candidates: list[dict[str, Any]], existing_titles: list[str],
                    include_titles: list[str] | None):
    return classify_duplicates(candidates, existing_titles, include_titles)


def build_preview(
    requirement: dict[str, Any],
    analysis: dict[str, Any] | None,
    existing_cases: list[dict[str, Any]] | None,
    project_id: str,
    include_titles: list[str] | None = None,
) -> dict[str, Any]:
    skill, payload, designer = _context(requirement, analysis, existing_cases, project_id)
    output, report = designer.preview(payload)
    candidates = list(output.get("cases") or [])
    titles = [str(c.get("title") or "") for c in (existing_cases or [])]
    fresh, exact, suspects = _selected_cases(candidates, titles, include_titles)
    by_section: dict[str, int] = {}
    for case in fresh:
        key = SECTION_LABELS.get(str(case.get("type") or ""), "acceptance")
        by_section[key] = by_section.get(key, 0) + 1
    return {
        "requirementId": requirement.get("id") or "",
        "candidateCount": len(candidates),
        "newCount": len(fresh),
        "exactSkipped": exact,
        "suspects": suspects[:20],
        "suspectCount": len(suspects),
        "bySection": by_section,
        "engine": "skill",
        "skillId": skill.id,
        "skillVersion": skill.version,
        "skillSha256": skill.content_sha256,
        "sourceLevel": output.get("sourceLevel"),
        "degraded": bool(output.get("degraded")),
        "qualityScore": report.get("score"),
        "qualityReport": report,
        "automationSummary": {
            level: sum(1 for c in fresh if c.get("automation") == level)
            for level in ("A", "B", "C", "D")
        },
        "pendingQuestions": list(output.get("gaps") or []),
        "fresh": fresh,
    }


def generate_drafts(
    requirement: dict[str, Any],
    analysis: dict[str, Any] | None,
    existing_cases: list[dict[str, Any]] | None,
    project_id: str,
    include_titles: list[str] | None = None,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    skill, payload, designer = _context(requirement, analysis, existing_cases, project_id)
    output, report = designer.generate(payload)
    candidates = list(output.get("cases") or [])
    titles = [str(c.get("title") or "") for c in (existing_cases or [])]
    fresh, exact, suspects = _selected_cases(candidates, titles, include_titles)
    allowed = {str(s.get("title") or "") for s in suspects if s.get("title") in set(include_titles or [])}
    selected = [c for c in fresh] + [c for c in candidates if c.get("title") in allowed]
    score = int(report.get("score") or 0)
    drafts = [
        mapper.map_case(case, output, skill, str(requirement.get("id") or ""), project_id, score)
        for case in selected
    ]
    from .. import case_experience
    case_experience.apply_expected_lessons(project_id, drafts)
    return {
        "drafts": drafts,
        "generated": len(drafts),
        "exactSkipped": len(exact),
        "suspectSkipped": max(0, len(suspects) - len(allowed)),
        "message": (
            f"补充生成完成：新增 {len(drafts)} 条，标题重复跳过 {len(exact)} 条，"
            f"疑似重复跳过 {max(0, len(suspects) - len(allowed))} 条（状态=待评审）"
        ),
        "skillVersion": skill.version,
        "skillSha256": skill.content_sha256,
        "sourceLevel": output.get("sourceLevel"),
        "degraded": bool(output.get("degraded")),
        "qualityReport": report,
        "gaps": list(output.get("gaps") or []),
    }
