"""Map test-case-designer output to platform TestCase drafts."""

from __future__ import annotations

from typing import Any

TYPE_MAP = {
    "normal": "正向",
    "abnormal": "异常",
    "boundary": "边界",
    "permission": "权限",
    "security": "安全",
    "state": "状态",
    "concurrency": "并发",
    "regression": "回归",
}
SECTION_MAP = {
    "normal": "acceptance",
    "state": "acceptance",
    "concurrency": "acceptance",
    "abnormal": "exception",
    "boundary": "exception",
    "permission": "exception",
    "security": "exception",
    "regression": "acceptance",
}


def map_case(
    skill_case: dict[str, Any],
    output: dict[str, Any],
    skill: Any,
    requirement_id: str,
    project_id: str,
    quality_score: int,
) -> dict[str, Any]:
    ctype = str(skill_case.get("type") or "normal")
    api_ref = ""
    for trace in skill_case.get("trace") or []:
        text = str(trace)
        if "/" in text and ("GET " in text or "POST " in text or "PUT " in text or "DELETE " in text):
            api_ref = text
            break
    return {
        "title": skill_case.get("scenario") or skill_case.get("title") or "",
        "module": skill_case.get("module") or "",
        "type": TYPE_MAP.get(ctype, "正向"),
        "priority": skill_case.get("priority") or "P1",
        "status": "待评审",
        "version": "v1",
        "precondition": skill_case.get("precondition") or "",
        "steps": list(skill_case.get("steps") or []),
        "expected": "；".join(str(x) for x in (skill_case.get("assertions") or [])),
        "source": "test-case-designer",
        "owner": "测试用例设计器 Skill",
        "updatedAt": None,
        "projectId": project_id,
        "requirementId": requirement_id,
        "relatedRequirementIds": [],
        "designMethod": "test-case-designer Skill",
        "relatedApi": api_ref,
        "testData": str(skill_case.get("data") or ""),
        "verify": "；".join(str(x) for x in (skill_case.get("trace") or [])),
        "caseType": "api" if skill_case.get("automation") in {"A", "B"} else "functional",
        "sourceSection": SECTION_MAP.get(ctype, "acceptance"),
        "reviewNote": skill_case.get("needs") or "",
        "skillVersion": getattr(skill, "version", ""),
        "skillSha256": getattr(skill, "content_sha256", ""),
        "sourceLevel": output.get("sourceLevel") or "L1",
        "qualityScore": quality_score,
        "automationLevel": skill_case.get("automation") or "C",
        "needsInfo": skill_case.get("needs") or "",
        "degraded": bool(output.get("degraded")),
    }
