"""代码逆向需求恢复 API：候选事实、字段审批、版本与漂移。"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import requirement_recovery as service
from ..auth import (
    ROLE_ADMIN,
    ROLE_REVIEWER,
    get_current_user,
    project_editor_scope,
    project_role,
    project_scope,
)
from ..db import get_db
from ..models import User
from ..requirement_recovery_models import RequirementDrift, RequirementSnapshot, RequirementVersion
from ..response import ok

router = APIRouter(prefix="/requirement-recovery", tags=["requirement-recovery"])


def requirement_reviewer_scope(
    pid: str = Depends(project_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> str:
    """候选证据层的严格审批权限：仅项目管理员或评审者。"""
    if project_role(pid, user, db) not in {ROLE_ADMIN, ROLE_REVIEWER}:
        raise HTTPException(status_code=403, detail="需要项目管理员或评审者权限")
    return pid


class SnapshotCreate(BaseModel):
    repository: str = Field(default="", max_length=300)
    commit: str = Field(default="", max_length=64)
    scanRunId: str | None = Field(default=None, max_length=40)


class ClaimReview(BaseModel):
    status: Literal["approved", "rejected", "needs_changes"]
    comment: str = Field(default="", max_length=2000)


class VersionCreate(BaseModel):
    requirementId: str | None = Field(default=None, max_length=40)


class DriftCompare(BaseModel):
    fromSnapshotId: str
    toSnapshotId: str


def _snapshot_summary(item: RequirementSnapshot) -> dict[str, Any]:
    return {
        "id": item.id,
        "repository": item.repository,
        "commit": item.commit_sha,
        "scanRunId": item.scan_run_id,
        "protocolVersion": item.protocol_version,
        "status": item.status,
        "manifest": item.manifest,
        "capabilities": item.capability_report,
        "createdAt": item.created_at.isoformat(),
    }


@router.get("/snapshots")
def list_snapshots(
    pid: str = Depends(project_scope), db: Session = Depends(get_db)
) -> dict[str, Any]:
    items = db.scalars(select(RequirementSnapshot).where(
        RequirementSnapshot.project_id == pid
    ).order_by(RequirementSnapshot.created_at.desc())).all()
    return ok([_snapshot_summary(item) for item in items])


@router.post("/snapshots")
def create_snapshot(
    body: SnapshotCreate,
    pid: str = Depends(project_editor_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    item = service.create_snapshot(
        db, pid, body.repository.strip(), body.commit.strip(), user.id, body.scanRunId
    )
    return ok(_snapshot_summary(item))


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(
    snapshot_id: str,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return ok(service.snapshot_document(db, pid, snapshot_id))
    except LookupError as exc:
        raise HTTPException(404, "需求恢复快照不存在") from exc


@router.post("/claims/{claim_id}/review")
def review_claim(
    claim_id: str,
    body: ClaimReview,
    pid: str = Depends(requirement_reviewer_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        claim = service.review_claim(db, pid, claim_id, body.status, body.comment, user.id)
    except LookupError as exc:
        raise HTTPException(404, "候选字段不存在") from exc
    return ok({"id": claim.id, "reviewStatus": claim.review_status,
               "reviewComment": claim.review_comment,
               "reviewedAt": claim.reviewed_at.isoformat() if claim.reviewed_at else None})


@router.post("/candidates/{candidate_id}/versions")
def create_version(
    candidate_id: str,
    body: VersionCreate,
    pid: str = Depends(requirement_reviewer_scope),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        item = service.create_version(db, pid, candidate_id, user.id, body.requirementId)
    except LookupError as exc:
        raise HTTPException(404, "候选需求不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, "至少批准一个字段后才能生成正式版本") from exc
    return ok({"id": item.id, "candidateId": item.candidate_id,
               "requirementId": item.requirement_id, "version": item.version,
               "document": item.document, "approvedClaims": item.approved_claims,
               "createdAt": item.created_at.isoformat()})


@router.get("/versions")
def list_versions(
    pid: str = Depends(project_scope), db: Session = Depends(get_db)
) -> dict[str, Any]:
    items = db.scalars(select(RequirementVersion).where(
        RequirementVersion.project_id == pid
    ).order_by(RequirementVersion.created_at.desc())).all()
    return ok([{"id": item.id, "candidateId": item.candidate_id,
                "requirementId": item.requirement_id, "version": item.version,
                "document": item.document, "approvedClaims": item.approved_claims,
                "createdAt": item.created_at.isoformat()} for item in items])


@router.post("/drifts/compare")
def compare_drifts(
    body: DriftCompare,
    pid: str = Depends(project_editor_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        items = service.compare_snapshots(db, pid, body.fromSnapshotId, body.toSnapshotId)
    except LookupError as exc:
        raise HTTPException(404, "用于比较的需求恢复快照不存在") from exc
    return ok([_drift(item) for item in items])


@router.get("/drifts")
def list_drifts(
    fromSnapshotId: str | None = None,
    toSnapshotId: str | None = None,
    pid: str = Depends(project_scope),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    query = select(RequirementDrift).where(RequirementDrift.project_id == pid)
    if fromSnapshotId:
        query = query.where(RequirementDrift.from_snapshot_id == fromSnapshotId)
    if toSnapshotId:
        query = query.where(RequirementDrift.to_snapshot_id == toSnapshotId)
    items = db.scalars(query.order_by(RequirementDrift.created_at.desc())).all()
    return ok([_drift(item) for item in items])


def _drift(item: RequirementDrift) -> dict[str, Any]:
    return {"id": item.id, "fromSnapshotId": item.from_snapshot_id,
            "toSnapshotId": item.to_snapshot_id, "stableKey": item.stable_key,
            "fieldPath": item.field_path, "driftStatus": item.drift_status,
            "beforeValue": item.before_value, "afterValue": item.after_value,
            "resolutionStatus": item.resolution_status, "resolution": item.resolution}
