"""candidate evidence layer for code-to-requirement recovery

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "requirement_snapshots",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repository", sa.String(300), nullable=False, server_default=""),
        sa.Column("commit_sha", sa.String(64), nullable=False, server_default=""),
        sa.Column("scan_run_id", sa.String(40), nullable=True),
        sa.Column("protocol_version", sa.String(20), nullable=False, server_default="1.0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="completed"),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("capability_report", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_requirement_snapshots_project_id", "requirement_snapshots", ["project_id"])
    op.create_index("ix_requirement_snapshots_commit_sha", "requirement_snapshots", ["commit_sha"])
    op.create_index("ix_requirement_snapshots_scan_run_id", "requirement_snapshots", ["scan_run_id"])
    op.create_index("ix_requirement_snapshots_status", "requirement_snapshots", ["status"])
    op.create_index("ix_requirement_snapshots_created_at", "requirement_snapshots", ["created_at"])

    op.create_table(
        "candidate_requirements",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stable_key", sa.String(300), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False, server_default="module"),
        sa.Column("semantic_status", sa.String(20), nullable=False, server_default="inferred"),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("lifecycle_status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("attributes", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("snapshot_id", "stable_key", name="uq_candidate_snapshot_key"),
    )
    op.create_index("ix_candidate_requirements_project_id", "candidate_requirements", ["project_id"])
    op.create_index("ix_candidate_requirements_snapshot_id", "candidate_requirements", ["snapshot_id"])
    op.create_index("ix_candidate_requirements_semantic_status", "candidate_requirements", ["semantic_status"])
    op.create_index("ix_candidate_requirements_review_status", "candidate_requirements", ["review_status"])
    op.create_index("ix_candidate_requirements_lifecycle_status", "candidate_requirements", ["lifecycle_status"])
    op.create_index("idx_candidate_project_key", "candidate_requirements", ["project_id", "stable_key"])

    op.create_table(
        "candidate_claims",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_id", sa.String(40), sa.ForeignKey("candidate_requirements.id", ondelete="CASCADE"), nullable=False),
        sa.Column("field_path", sa.String(300), nullable=False),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("source_kind", sa.String(30), nullable=False),
        sa.Column("semantic_status", sa.String(20), nullable=False, server_default="inferred"),
        sa.Column("review_status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("lifecycle_status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("inference_method", sa.String(100), nullable=False, server_default=""),
        sa.Column("review_comment", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("candidate_id", "field_path", name="uq_candidate_claim_field"),
    )
    for name in ("project_id", "candidate_id", "source_kind", "semantic_status", "review_status", "lifecycle_status"):
        op.create_index(f"ix_candidate_claims_{name}", "candidate_claims", [name])

    op.create_table(
        "requirement_evidence",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_type", sa.String(40), nullable=False),
        sa.Column("source_kind", sa.String(30), nullable=False),
        sa.Column("repository", sa.String(300), nullable=False, server_default=""),
        sa.Column("commit_sha", sa.String(64), nullable=False, server_default=""),
        sa.Column("file_path", sa.String(600), nullable=False, server_default=""),
        sa.Column("symbol", sa.String(300), nullable=False, server_default=""),
        sa.Column("start_line", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("end_line", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("observation", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("content_hash", sa.String(64), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("snapshot_id", "content_hash", name="uq_evidence_snapshot_hash"),
    )
    for name in ("project_id", "snapshot_id", "evidence_type", "source_kind", "commit_sha", "content_hash"):
        op.create_index(f"ix_requirement_evidence_{name}", "requirement_evidence", [name])

    op.create_table(
        "candidate_claim_evidence",
        sa.Column("claim_id", sa.String(40), sa.ForeignKey("candidate_claims.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("evidence_id", sa.String(40), sa.ForeignKey("requirement_evidence.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("relation", sa.String(30), nullable=False, server_default="supports"),
        *_timestamps(),
    )

    op.create_table(
        "requirement_versions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_id", sa.String(40), sa.ForeignKey("candidate_requirements.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requirement_id", sa.String(40), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("protocol_version", sa.String(20), nullable=False, server_default="1.0"),
        sa.Column("document", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("approved_claims", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("candidate_id", "version", name="uq_requirement_version_candidate"),
    )
    for name in ("project_id", "candidate_id", "requirement_id"):
        op.create_index(f"ix_requirement_versions_{name}", "requirement_versions", [name])

    op.create_table(
        "requirement_drifts",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("from_snapshot_id", sa.String(40), sa.ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_snapshot_id", sa.String(40), sa.ForeignKey("requirement_snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stable_key", sa.String(300), nullable=False),
        sa.Column("field_path", sa.String(300), nullable=False, server_default=""),
        sa.Column("drift_status", sa.String(30), nullable=False),
        sa.Column("before_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resolution_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("resolution", sa.Text(), nullable=False, server_default=""),
        sa.Column("resolved_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint("from_snapshot_id", "to_snapshot_id", "stable_key", "field_path", name="uq_requirement_drift_pair_field"),
    )
    for name in ("project_id", "from_snapshot_id", "to_snapshot_id", "stable_key", "drift_status", "resolution_status"):
        op.create_index(f"ix_requirement_drifts_{name}", "requirement_drifts", [name])


def downgrade() -> None:
    op.drop_table("requirement_drifts")
    op.drop_table("requirement_versions")
    op.drop_table("candidate_claim_evidence")
    op.drop_table("requirement_evidence")
    op.drop_table("candidate_claims")
    op.drop_table("candidate_requirements")
    op.drop_table("requirement_snapshots")
