"""Trusted generation from immutable, human-approved requirement versions."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .requirement_recovery_models import RequirementVersion
from .logic import now_label
from .models import Document, Requirement


# Each exact field path has one role. In particular, rules/expected are not behaviors.
_ROLES = {"behavior": "behavior", "trigger": "trigger", "action": "trigger", "expected": "expected"}


def _hash(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _claim_refs(claims: list[dict[str, Any]]) -> list[str]:
    return [str(item.get("claimId")) for item in claims if item.get("claimId")]


def _trigger_input(claim: dict[str, Any]) -> tuple[str, list[str]]:
    value = claim.get("value")
    # Plain trigger text cannot distinguish a condition from an operation.
    # An exact action field, or trigger.action, explicitly declares an operation.
    if claim.get("fieldPath") == "action":
        action, precondition = value, ""
    elif isinstance(value, dict):
        action, precondition = value.get("action"), value.get("precondition", "")
    else:
        return "", []
    if not isinstance(precondition, str):
        return "", []
    if isinstance(action, str):
        steps = [action.strip()] if action.strip() else []
    elif isinstance(action, list) and action and all(isinstance(step, str) and step.strip() for step in action):
        steps = [step.strip() for step in action]
    else:
        steps = []
    return precondition.strip(), steps


def _case_id(pid: str, version_id: str, point_id: str) -> str:
    return f"TC-{_hash([pid, version_id, point_id])}"


def _test_data_plan(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    plan: list[dict[str, Any]] = []
    for claim in claims:
        path = str(claim.get("fieldPath") or "")
        value = claim.get("value")
        kind = "business_claim"
        if path not in _ROLES:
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
    if requirement_id is not None and requirement_id != version.requirement_id:
        raise ValueError("requirementId does not match the published version")
    if version.requirement_id:
        requirement = db.scalar(select(Requirement).where(
            Requirement.id == version.requirement_id, Requirement.project_id == pid
        ))
        if not requirement:
            raise LookupError("source requirement not found in project")
    claims = list(version.approved_claims or [])
    roles: dict[str, list[dict[str, Any]]] = {role: [] for role in ("behavior", "trigger", "expected")}
    for claim in claims:
        role = _ROLES.get(claim.get("fieldPath"))
        if role:
            roles[role].append(claim)
    missing = [] if version.requirement_id else ["sourceRequirementId"]
    for role, candidates in roles.items():
        if not candidates:
            missing.append(role)
        elif len(candidates) != 1:
            missing.append(f"{role}:ambiguous")
        elif not candidates[0].get("claimId"):
            missing.append(f"{role}:claimId")
        elif role != "trigger" and not (
            isinstance(candidates[0].get("value"), str) and candidates[0]["value"].strip()
        ):
            missing.append(f"{role}:text")
    precondition, steps = "", []
    if len(roles["trigger"]) == 1:
        precondition, steps = _trigger_input(roles["trigger"][0])
        if not steps:
            missing.append("trigger:explicitAction")
    result: dict[str, Any] = {
        "generationId": generation_id,
        "sourceTrust": "approved_version",
        "requirementVersionId": version.id,
        "requirementVersion": version.version,
        "sourceRequirementId": version.requirement_id,
        "sourceClaimRefs": _claim_refs(claims),
        "sourceEvidenceRefs": sorted({ref for claim in claims for ref in claim.get("evidenceRefs", [])}),
        "eligibleTestPoints": [],
        "missingInputs": missing,
        "skipped": [],
        "created": [],
        "reused": [],
        "drafts": [],
    }
    if not missing:
        refs = _claim_refs([roles[role][0] for role in roles])
        if len(set(refs)) != 3:
            missing.append("claimIds:ambiguous")
    if missing:
        result["skipped"].append({"testPointId": "approved-claims", "reason": "缺少唯一且含显式操作的批准三元组", "missingInputs": missing})
        return result
    behavior_claim, trigger_claim, expected_claim = [roles[role][0] for role in roles]
    used = [behavior_claim, trigger_claim, expected_claim]
    point_id = f"tp-{_hash(used)}"
    draft = {
        "id": _case_id(pid, version.id, point_id),
        "projectId": pid,
        "title": behavior_claim["value"].strip()[:120],
        "module": "需求版本",
        "type": "正向",
        "priority": "P1",
        "precondition": precondition,
        "steps": steps,
        "expected": expected_claim["value"].strip(),
        "source": "已批准需求版本",
        "owner": owner,
        "caseType": "functional",
        "status": "草稿",
        "version": "v1",
        "updatedAt": now_label(),
        "sourceRequirementId": version.requirement_id,
        "sourceRequirementVersionId": version.id,
        "sourceRequirementVersion": version.version,
        "sourceClaimRefs": _claim_refs(used),
        "sourceEvidenceRefs": sorted({ref for claim in used for ref in claim.get("evidenceRefs", [])}),
        "sourceTestPointId": point_id,
        "sourceTestPoint": {"behavior": behavior_claim["value"], "trigger": trigger_claim["value"], "expected": expected_claim["value"]},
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


def persist_drafts(db: Session, pid: str, drafts: list[dict[str, Any]]) -> dict[str, Any]:
    """Atomically insert stable identities; concurrent/repeated calls never update cases."""
    result: dict[str, Any] = {"drafts": [], "created": [], "reused": []}
    if not drafts:
        return result
    identity_fields = (
        "id", "projectId", "sourceRequirementId", "sourceRequirementVersionId",
        "sourceRequirementVersion", "sourceTestPointId", "sourceTestPoint",
        "sourceClaimRefs", "sourceEvidenceRefs", "sourceTrust",
    )
    try:
        for draft in drafts:
            case_id = _case_id(pid, draft["sourceRequirementVersionId"], draft["sourceTestPointId"])
            if draft.get("id") != case_id or draft.get("projectId") != pid:
                raise ValueError("trusted draft identity does not match project/version/test point")
            seq = select(func.coalesce(func.max(Document.seq), 0) + 1).where(
                Document.collection == "testCases"
            ).scalar_subquery()
            created = db.execute(insert(Document).values(
                collection="testCases", doc_id=case_id, seq=seq, data=draft,
            ).on_conflict_do_nothing(index_elements=[Document.collection, Document.doc_id]).returning(
                Document.doc_id
            )).scalar_one_or_none()
            saved = db.scalar(select(Document.data).where(
                Document.collection == "testCases", Document.doc_id == case_id
            ))
            if not saved or any(saved.get(field) != draft.get(field) for field in identity_fields):
                raise ValueError("existing case has conflicting project or source identity")
            result["created" if created else "reused"].append(case_id)
            result["drafts"].append(saved)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return result
