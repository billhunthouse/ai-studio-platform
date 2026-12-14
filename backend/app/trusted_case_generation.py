"""Trusted generation from immutable, human-approved requirement versions."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .requirement_recovery_models import RequirementVersion
from .logic import now_label
from .store import store
from .models import Requirement


_BEHAVIOR_KEYS = ("behavior", "behaviour", "rule", "constraint", "acceptance", "expected", "result", "outcome")
_TRIGGER_KEYS = ("trigger", "input", "precondition", "action", "condition", "scenario")


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    return str(value).strip()


def _matches(path: str, keys: tuple[str, ...]) -> bool:
    lowered = path.lower()
    return any(key in lowered for key in keys)


def _claim_refs(claims: list[dict[str, Any]]) -> list[str]:
    return [str(item.get("claimId")) for item in claims if item.get("claimId")]


def _test_data_plan(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    plan: list[dict[str, Any]] = []
    for claim in claims:
        path = str(claim.get("fieldPath") or "")
        value = claim.get("value")
        kind = "business_claim"
        if not _matches(path, _BEHAVIOR_KEYS + _TRIGGER_KEYS):
            kind = "unclassified_claim"
        plan.append({
            "field": path,
            "value": value,
            "valueRule": "approved claim value",
            "dataType": type(value).__name__,
            "purpose": "触发输入或断言依据" if kind == "business_claim" else "未用于断言",
            "sourceClaimRefs": _claim_refs([claim]),
            "sensitivity": "unknown",
            "pendingReason": "需人工补充真实账号/凭据/枚举" if value in (None, "") else "",
        })
    return plan


def _descendants(db: Session, pid: str, requirement_id: str) -> set[str]:
    seen = {requirement_id}
    pending = [requirement_id]
    while pending:
        children = db.scalars(select(Requirement.id).where(
            Requirement.project_id == pid, Requirement.parent_id.in_(pending)
        )).all()
        pending = [child for child in children if child not in seen]
        seen.update(pending)
    return seen


def requirement_scope_ids(db: Session, pid: str, requirement_id: str, scope: str) -> set[str]:
    if scope not in {"current", "descendants"}:
        raise ValueError("requirementScope must be current or descendants")
    return _descendants(db, pid, requirement_id) if scope == "descendants" else {requirement_id}


def generate_from_version(
    db: Session,
    pid: str,
    version_id: str,
    owner: str,
    generation_id: str,
    requirement_id: str | None = None,
) -> dict[str, Any]:
    version = db.scalar(select(RequirementVersion).where(
        RequirementVersion.id == version_id, RequirementVersion.project_id == pid
    ))
    if not version:
        raise LookupError("requirement version not found")
    claims = list(version.approved_claims or [])
    behavior = [c for c in claims if _matches(str(c.get("fieldPath") or ""), _BEHAVIOR_KEYS) and _text(c.get("value"))]
    trigger = [c for c in claims if _matches(str(c.get("fieldPath") or ""), _TRIGGER_KEYS) and _text(c.get("value"))]
    expected = [c for c in claims if _matches(str(c.get("fieldPath") or ""), ("expected", "result", "outcome", "constraint", "rule")) and _text(c.get("value"))]
    missing: list[str] = []
    if not behavior:
        missing.append("behaviorOrRule")
    if not trigger:
        missing.append("triggerOrInput")
    if not expected:
        missing.append("expectedOrConstraint")
    refs = _claim_refs(claims)
    evidence_refs = sorted({
        ref for claim in claims for ref in (claim.get("evidenceRefs") or claim.get("evidence_refs") or [])
    })
    result: dict[str, Any] = {
        "generationId": generation_id,
        "sourceTrust": "approved_version",
        "requirementVersionId": version.id,
        "requirementVersion": version.version,
        "sourceRequirementId": requirement_id or version.requirement_id,
        "sourceClaimRefs": refs,
        "sourceEvidenceRefs": evidence_refs,
        "eligibleTestPoints": [],
        "missingInputs": missing,
        "skipped": [],
        "drafts": [],
    }
    if missing:
        result["skipped"].append({"testPointId": "approved-claims", "reason": "缺少可判定测试点输入", "missingInputs": missing})
        return result
    for index, behavior_claim in enumerate(behavior):
        point_id = f"tp-{index + 1}"
        used = [behavior_claim, *trigger[:1], *expected[:1]]
        title = _text(behavior_claim.get("value"))[:120]
        draft = {
            "title": title or f"需求版本 {version.version} 业务规则验证",
            "module": "需求版本",
            "type": "正向",
            "priority": "P1",
            "precondition": _text(trigger[0].get("value")),
            "steps": [_text(item.get("value")) for item in trigger[:1]],
            "expected": _text(expected[0].get("value")),
            "source": "已批准需求版本",
            "owner": owner,
            "caseType": "functional",
            "status": "草稿",
            "version": "v1",
            "updatedAt": now_label(),
            "sourceRequirementId": requirement_id or version.requirement_id,
            "sourceRequirementVersionId": version.id,
            "sourceRequirementVersion": version.version,
            "sourceClaimRefs": _claim_refs(used),
            "sourceEvidenceRefs": sorted({
                ref for claim in used for ref in (claim.get("evidenceRefs") or claim.get("evidence_refs") or [])
            }),
            "sourceTestPointId": point_id,
            "sourceTestPoint": {"behavior": behavior_claim.get("value"), "trigger": trigger[0].get("value"), "expected": expected[0].get("value")},
            "sourceTrust": "approved_version",
            "generationId": generation_id,
            "automationFeasibility": "needs_assessment",
            "automationImplementation": "not_started",
            "automationVerification": "never_run",
            "testDataPlan": _test_data_plan(used),
        }
        result["eligibleTestPoints"].append(point_id)
        result["drafts"].append(draft)
    return result


def persist_drafts(pid: str, drafts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    existing = store.all("testCases", pid)
    start = max([int(str(item.get("id", "TC-0")).removeprefix("TC-") or 0) for item in existing if str(item.get("id", "")).startswith("TC-")] or [0]) + 1
    saved = []
    for offset, draft in enumerate(drafts):
        case = {**draft, "id": f"TC-{start + offset}", "projectId": pid}
        store.put("testCases", case["id"], case)
        saved.append(case)
    return saved
