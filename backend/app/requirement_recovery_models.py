"""代码逆向需求恢复候选证据层 ORM。

该层与正式 requirements/requirement_approvals 分离：扫描只产生候选和证据，
只有字段经人工批准后才能生成不可变 RequirementVersion。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class RequirementSnapshot(Base):
    __tablename__ = "requirement_snapshots"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    repository: Mapped[str] = mapped_column(String(300), default="")
    commit_sha: Mapped[str] = mapped_column(String(64), default="", index=True)
    scan_run_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    protocol_version: Mapped[str] = mapped_column(String(20), default="1.0")
    status: Mapped[str] = mapped_column(String(20), default="completed", index=True)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    capability_report: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class CandidateRequirement(Base):
    __tablename__ = "candidate_requirements"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), index=True
    )
    stable_key: Mapped[str] = mapped_column(String(300))
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30), default="module")
    semantic_status: Mapped[str] = mapped_column(String(20), default="inferred", index=True)
    review_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    lifecycle_status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("snapshot_id", "stable_key", name="uq_candidate_snapshot_key"),
        Index("idx_candidate_project_key", "project_id", "stable_key"),
    )


class CandidateClaim(Base):
    __tablename__ = "candidate_claims"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("candidate_requirements.id", ondelete="CASCADE"), index=True
    )
    field_path: Mapped[str] = mapped_column(String(300))
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    source_kind: Mapped[str] = mapped_column(String(30), index=True)
    semantic_status: Mapped[str] = mapped_column(String(20), default="inferred", index=True)
    review_status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    lifecycle_status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    inference_method: Mapped[str] = mapped_column(String(100), default="")
    review_comment: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("candidate_id", "field_path", name="uq_candidate_claim_field"),
    )


class RequirementEvidence(Base):
    __tablename__ = "requirement_evidence"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), index=True
    )
    evidence_type: Mapped[str] = mapped_column(String(40), index=True)
    source_kind: Mapped[str] = mapped_column(String(30), index=True)
    repository: Mapped[str] = mapped_column(String(300), default="")
    commit_sha: Mapped[str] = mapped_column(String(64), default="", index=True)
    file_path: Mapped[str] = mapped_column(String(600), default="")
    symbol: Mapped[str] = mapped_column(String(300), default="")
    start_line: Mapped[int] = mapped_column(Integer, default=0)
    end_line: Mapped[int] = mapped_column(Integer, default=0)
    observation: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("snapshot_id", "content_hash", name="uq_evidence_snapshot_hash"),
    )


class CandidateClaimEvidence(Base):
    __tablename__ = "candidate_claim_evidence"

    claim_id: Mapped[str] = mapped_column(
        ForeignKey("candidate_claims.id", ondelete="CASCADE"), primary_key=True
    )
    evidence_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_evidence.id", ondelete="CASCADE"), primary_key=True
    )
    relation: Mapped[str] = mapped_column(String(30), default="supports")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RequirementVersion(Base):
    __tablename__ = "requirement_versions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("candidate_requirements.id", ondelete="RESTRICT"), index=True
    )
    requirement_id: Mapped[str | None] = mapped_column(
        ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True, index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    protocol_version: Mapped[str] = mapped_column(String(20), default="1.0")
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    approved_claims: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("candidate_id", "version", name="uq_requirement_version_candidate"),
    )


class RequirementDrift(Base):
    __tablename__ = "requirement_drifts"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    from_snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), index=True
    )
    to_snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), index=True
    )
    stable_key: Mapped[str] = mapped_column(String(300), index=True)
    field_path: Mapped[str] = mapped_column(String(300), default="")
    drift_status: Mapped[str] = mapped_column(String(30), index=True)
    before_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    after_value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    resolution_status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    resolution: Mapped[str] = mapped_column(Text, default="")
    resolved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint(
            "from_snapshot_id", "to_snapshot_id", "stable_key", "field_path",
            name="uq_requirement_drift_pair_field",
        ),
    )
