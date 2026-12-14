"""候选证据层服务：只把可观察 Trace 事实转换为候选项，不推断业务价值或 NFR。"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import req_miner
from .requirement_recovery_models import (
    CandidateClaim,
    CandidateClaimEvidence,
    CandidateRequirement,
    RequirementDrift,
    RequirementEvidence,
    RequirementSnapshot,
    RequirementVersion,
)
from .trace_models import TraceApi, TraceAuditLog, TraceCodeArtifact, TracePage, TraceTable

PROTOCOL_VERSION = "1.0"
SOURCE_KINDS = {
    "CODE_OBSERVED", "RUNTIME_OBSERVED", "DOC_OBSERVED", "HUMAN_ASSERTED",
    "RULE_DERIVED", "MODEL_INFERRED", "TEMPLATE_DEFAULT", "UNKNOWN",
}
SEMANTIC_STATUSES = {"observed", "inferred", "unknown", "conflict"}
REVIEW_STATUSES = {"pending", "approved", "rejected", "needs_changes"}


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:24]}"


def _hash(value: dict[str, Any]) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _evidence(
    db: Session,
    snapshot: RequirementSnapshot,
    *,
    evidence_type: str,
    observation: str,
    file_path: str = "",
    symbol: str = "",
    payload: dict[str, Any] | None = None,
) -> RequirementEvidence:
    doc = {
        "evidenceType": evidence_type,
        "observation": observation,
        "filePath": file_path,
        "symbol": symbol,
        "payload": payload or {},
    }
    item = RequirementEvidence(
        id=_id("ev"), project_id=snapshot.project_id, snapshot_id=snapshot.id,
        evidence_type=evidence_type, source_kind="CODE_OBSERVED",
        repository=snapshot.repository, commit_sha=snapshot.commit_sha,
        file_path=file_path, symbol=symbol, start_line=0, end_line=0,
        observation=observation, payload=payload or {}, content_hash=_hash(doc),
    )
    db.add(item)
    db.flush()
    return item


def _claim(
    db: Session,
    candidate: CandidateRequirement,
    field_path: str,
    value: Any,
    source_kind: str,
    semantic_status: str,
    confidence: float,
    inference_method: str,
    evidence: list[RequirementEvidence],
) -> CandidateClaim:
    item = CandidateClaim(
        id=_id("claim"), project_id=candidate.project_id, candidate_id=candidate.id,
        field_path=field_path, value=value, source_kind=source_kind,
        semantic_status=semantic_status, review_status="pending", lifecycle_status="active",
        confidence=confidence, inference_method=inference_method,
    )
    db.add(item)
    db.flush()
    for ev in evidence:
        db.add(CandidateClaimEvidence(claim_id=item.id, evidence_id=ev.id, relation="supports"))
    return item


def create_snapshot(
    db: Session,
    project_id: str,
    repository: str,
    commit_sha: str,
    actor_id: str | None,
    scan_run_id: str | None = None,
) -> RequirementSnapshot:
    """从已落库 Trace 事实生成候选快照；不会写正式 Requirement。"""
    preview = req_miner.mine(db, project_id)
    counts = {
        "apis": db.scalar(select(func.count()).select_from(TraceApi).where(
            TraceApi.project_id == project_id, TraceApi.status == "active")) or 0,
        "pages": db.scalar(select(func.count()).select_from(TracePage).where(
            TracePage.project_id == project_id, TracePage.status == "active")) or 0,
        "tables": db.scalar(select(func.count()).select_from(TraceTable).where(
            TraceTable.project_id == project_id, TraceTable.status == "active")) or 0,
        "codeArtifacts": db.scalar(select(func.count()).select_from(TraceCodeArtifact).where(
            TraceCodeArtifact.project_id == project_id, TraceCodeArtifact.status == "active")) or 0,
    }
    snapshot = RequirementSnapshot(
        id=_id("snap"), project_id=project_id, repository=repository,
        commit_sha=commit_sha, scan_run_id=scan_run_id, protocol_version=PROTOCOL_VERSION,
        status="completed", manifest=counts,
        capability_report={
            "extractors": {
                "java": {"status": "supported", "observations": ["Spring API", "Java code artifact", "table metadata"]},
                "vue": {"status": "supported", "observations": ["route/page", "page-to-API literal"]},
                "go": {"status": "detection_only", "observations": ["go.mod detection only"]},
            },
            "limitations": [
                "当前正则扫描结果通常无法提供精确行号，startLine/endLine 为 0",
                "业务背景、价值、NFR 与原始意图不能由代码事实自动证明",
                "Go 解析器尚未接入，不生成 Go 代码证据",
            ],
        },
        created_by=actor_id,
    )
    db.add(snapshot)
    db.flush()

    api_map = {
        api.id: api for api in db.scalars(select(TraceApi).where(
            TraceApi.project_id == project_id, TraceApi.status == "active")).all()
    }
    artifacts: dict[str, TraceCodeArtifact] = {}
    for artifact in db.scalars(select(TraceCodeArtifact).where(
        TraceCodeArtifact.project_id == project_id, TraceCodeArtifact.status == "active"
    )).all():
        if artifact.api_id and artifact.api_id not in artifacts:
            artifacts[artifact.api_id] = artifact

    for system in preview["systems"]:
        for module in system["modules"]:
            for feature in module["features"]:
                stable_key = f"{system['service']}/{feature['spine']}"
                candidate = CandidateRequirement(
                    id=_id("cand"), project_id=project_id, snapshot_id=snapshot.id,
                    stable_key=stable_key, title=feature["title"], kind="feature",
                    semantic_status="inferred", review_status="pending", lifecycle_status="active",
                    summary="由接口路径聚类形成的候选功能，不代表已确认业务意图",
                    attributes={"service": system["service"], "module": module["key"]},
                )
                db.add(candidate)
                db.flush()
                route_evidence: list[RequirementEvidence] = []
                api_values: list[dict[str, str]] = []
                for ref in feature["apis"]:
                    api = api_map[ref["id"]]
                    artifact = artifacts.get(api.id)
                    route_evidence.append(_evidence(
                        db, snapshot, evidence_type="route",
                        observation=f"观察到接口 {api.method} {api.path}",
                        file_path=artifact.file_path if artifact else "",
                        symbol=artifact.entry_point or "" if artifact else "",
                        payload={"apiId": api.id, "method": api.method, "path": api.path,
                                 "summary": api.summary, "authRequirement": api.auth_requirement,
                                 "service": api.service},
                    ))
                    api_values.append({"id": api.id, "method": api.method, "path": api.path})
                _claim(db, candidate, "title", feature["title"], "RULE_DERIVED", "inferred", 0.70,
                       "interface_path_cluster_title", route_evidence)
                _claim(db, candidate, "interfaces", api_values, "CODE_OBSERVED", "observed", 0.85,
                       "trace_api_projection", route_evidence)
                _claim(db, candidate, "actor", feature["role"], "RULE_DERIVED", "inferred", 0.70,
                       "auth_requirement_rule", route_evidence)
                _claim(db, candidate, "overview.businessValue", None, "UNKNOWN", "unknown", 0.0,
                       "not_derivable_from_code", [])
                _claim(db, candidate, "nfr", None, "UNKNOWN", "unknown", 0.0,
                       "not_derivable_from_code", [])

    db.commit()
    db.refresh(snapshot)
    return snapshot


def review_claim(
    db: Session,
    project_id: str,
    claim_id: str,
    status: str,
    comment: str,
    actor_id: str,
) -> CandidateClaim:
    if status not in REVIEW_STATUSES - {"pending"}:
        raise ValueError("invalid review status")
    claim = db.get(CandidateClaim, claim_id)
    if not claim or claim.project_id != project_id:
        raise LookupError("claim not found")
    before = {
        "reviewStatus": claim.review_status,
        "reviewComment": claim.review_comment,
        "reviewedBy": claim.reviewed_by,
    }
    claim.review_status = status
    claim.review_comment = comment
    claim.reviewed_by = actor_id
    claim.reviewed_at = datetime.now(UTC)
    db.add(TraceAuditLog(
        project_id=project_id,
        actor_id=actor_id,
        action="requirement_claim_review",
        entity_type=None,
        entity_id=claim.id,
        before_data=before,
        after_data={
            "reviewStatus": claim.review_status,
            "reviewComment": claim.review_comment,
            "reviewedBy": claim.reviewed_by,
        },
        reason=comment.strip(),
    ))
    db.commit()
    db.refresh(claim)
    return claim


def create_version(
    db: Session,
    project_id: str,
    candidate_id: str,
    actor_id: str,
    requirement_id: str | None = None,
) -> RequirementVersion:
    candidate = db.get(CandidateRequirement, candidate_id)
    if not candidate or candidate.project_id != project_id:
        raise LookupError("candidate not found")
    claims = db.scalars(select(CandidateClaim).where(
        CandidateClaim.candidate_id == candidate_id,
        CandidateClaim.review_status == "approved",
    ).order_by(CandidateClaim.field_path)).all()
    if not claims:
        raise ValueError("no approved claims")
    latest = db.scalar(select(func.max(RequirementVersion.version)).where(
        RequirementVersion.candidate_id == candidate_id)) or 0
    evidence_rows = db.scalars(select(CandidateClaimEvidence).where(
        CandidateClaimEvidence.claim_id.in_([c.id for c in claims])
    )).all()
    evidence_by_claim: dict[str, list[str]] = {}
    for row in evidence_rows:
        evidence_by_claim.setdefault(row.claim_id, []).append(row.evidence_id)
    approved = [{"claimId": c.id, "fieldPath": c.field_path, "value": c.value,
                 "sourceKind": c.source_kind, "confidence": c.confidence,
                 "evidenceRefs": evidence_by_claim.get(c.id, [])} for c in claims]
    version = RequirementVersion(
        id=_id("ver"), project_id=project_id, candidate_id=candidate_id,
        requirement_id=requirement_id, version=latest + 1, protocol_version=PROTOCOL_VERSION,
        document={"stableKey": candidate.stable_key, "title": candidate.title,
                  "claims": {c.field_path: c.value for c in claims}},
        approved_claims=approved, created_by=actor_id,
    )
    db.add(version)
    candidate.review_status = "approved" if all(
        c.review_status == "approved" for c in db.scalars(select(CandidateClaim).where(
            CandidateClaim.candidate_id == candidate_id)).all()
    ) else "needs_changes"
    db.add(TraceAuditLog(
        project_id=project_id,
        actor_id=actor_id,
        action="requirement_version_create",
        entity_type=None,
        entity_id=version.id,
        before_data={},
        after_data={
            "candidateId": candidate_id,
            "requirementId": requirement_id,
            "version": version.version,
            "approvedClaimIds": [claim.id for claim in claims],
        },
        reason="从已批准候选字段生成不可变需求版本",
    ))
    db.commit()
    db.refresh(version)
    return version


def compare_snapshots(
    db: Session, project_id: str, from_snapshot_id: str, to_snapshot_id: str
) -> list[RequirementDrift]:
    for snapshot_id in (from_snapshot_id, to_snapshot_id):
        item = db.get(RequirementSnapshot, snapshot_id)
        if not item or item.project_id != project_id:
            raise LookupError("snapshot not found")
    existing = db.scalars(select(RequirementDrift).where(
        RequirementDrift.project_id == project_id,
        RequirementDrift.from_snapshot_id == from_snapshot_id,
        RequirementDrift.to_snapshot_id == to_snapshot_id,
    )).all()
    if existing:
        return existing

    def state(snapshot_id: str) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        candidates = db.scalars(select(CandidateRequirement).where(
            CandidateRequirement.snapshot_id == snapshot_id)).all()
        for candidate in candidates:
            claims = db.scalars(select(CandidateClaim).where(
                CandidateClaim.candidate_id == candidate.id)).all()
            result[candidate.stable_key] = {claim.field_path: claim.value for claim in claims}
        return result

    before, after = state(from_snapshot_id), state(to_snapshot_id)
    rows: list[RequirementDrift] = []
    for key in sorted(set(before) | set(after)):
        if key not in before:
            changes = [("", "added", None, after[key])]
        elif key not in after:
            changes = [("", "removed", before[key], None)]
        else:
            changes = []
            for path in sorted(set(before[key]) | set(after[key])):
                if before[key].get(path) != after[key].get(path):
                    changes.append((path, "modified", before[key].get(path), after[key].get(path)))
        for path, status, old, new in changes:
            row = RequirementDrift(
                id=_id("drift"), project_id=project_id,
                from_snapshot_id=from_snapshot_id, to_snapshot_id=to_snapshot_id,
                stable_key=key, field_path=path, drift_status=status,
                before_value=old, after_value=new, resolution_status="pending",
            )
            db.add(row)
            rows.append(row)
    db.commit()
    return rows


def snapshot_document(db: Session, project_id: str, snapshot_id: str) -> dict[str, Any]:
    snapshot = db.get(RequirementSnapshot, snapshot_id)
    if not snapshot or snapshot.project_id != project_id:
        raise LookupError("snapshot not found")
    candidates = db.scalars(select(CandidateRequirement).where(
        CandidateRequirement.snapshot_id == snapshot_id).order_by(CandidateRequirement.stable_key)).all()
    candidate_ids = [item.id for item in candidates]
    claims = db.scalars(select(CandidateClaim).where(
        CandidateClaim.candidate_id.in_(candidate_ids)).order_by(CandidateClaim.field_path)).all() if candidate_ids else []
    claim_ids = [item.id for item in claims]
    links = db.execute(select(CandidateClaimEvidence.claim_id, CandidateClaimEvidence.evidence_id).where(
        CandidateClaimEvidence.claim_id.in_(claim_ids))).all() if claim_ids else []
    refs: dict[str, list[str]] = {}
    for claim_id, evidence_id in links:
        refs.setdefault(claim_id, []).append(evidence_id)
    evidence = db.scalars(select(RequirementEvidence).where(
        RequirementEvidence.snapshot_id == snapshot_id).order_by(RequirementEvidence.id)).all()
    return {
        "protocolVersion": snapshot.protocol_version,
        "snapshot": {"id": snapshot.id, "repository": snapshot.repository,
                     "commit": snapshot.commit_sha, "scanRunId": snapshot.scan_run_id,
                     "createdAt": snapshot.created_at.isoformat()},
        "candidates": [{"id": c.id, "snapshotId": c.snapshot_id, "stableKey": c.stable_key,
                        "title": c.title, "kind": c.kind, "semanticStatus": c.semantic_status,
                        "reviewStatus": c.review_status, "lifecycleStatus": c.lifecycle_status,
                        "summary": c.summary, "attributes": c.attributes} for c in candidates],
        "claims": [{"id": c.id, "candidateId": c.candidate_id, "fieldPath": c.field_path,
                    "value": c.value, "sourceKind": c.source_kind,
                    "semanticStatus": c.semantic_status, "reviewStatus": c.review_status,
                    "lifecycleStatus": c.lifecycle_status, "confidence": c.confidence,
                    "inferenceMethod": c.inference_method,
                    "evidenceRefs": sorted(refs.get(c.id, []))} for c in claims],
        "evidence": [{"id": e.id, "snapshotId": e.snapshot_id,
                      "evidenceType": e.evidence_type, "sourceKind": e.source_kind,
                      "observation": e.observation, "repository": e.repository,
                      "commit": e.commit_sha, "filePath": e.file_path, "symbol": e.symbol,
                      "startLine": e.start_line, "endLine": e.end_line,
                      "payload": e.payload} for e in evidence],
        "capabilities": snapshot.capability_report,
    }
