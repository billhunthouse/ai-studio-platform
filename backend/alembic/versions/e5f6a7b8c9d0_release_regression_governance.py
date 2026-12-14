"""release-aware regression governance

Revision ID: e5f6a7b8c9d0
Revises: d9e0f1a2b3c4
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "d9e0f1a2b3c4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("trace_releases", sa.Column("release_sequence", sa.Integer(), nullable=True))
    op.add_column("trace_releases", sa.Column("status", sa.String(20), nullable=False, server_default="draft"))
    op.add_column(
        "trace_releases",
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column("trace_releases", sa.Column("knowledge_fingerprint", sa.String(64), nullable=False, server_default=""))
    op.add_column("trace_releases", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "trace_releases",
        sa.Column("supersedes_release_id", sa.String(40), sa.ForeignKey("trace_releases.id", ondelete="SET NULL"), nullable=True),
    )
    op.execute(
        """
        WITH ranked AS (
          SELECT id, row_number() OVER (PARTITION BY project_id ORDER BY created_at, id) AS seq
          FROM trace_releases
        )
        UPDATE trace_releases AS r SET release_sequence = ranked.seq
        FROM ranked WHERE r.id = ranked.id
        """
    )
    op.alter_column("trace_releases", "release_sequence", nullable=False)
    op.create_index("ix_trace_releases_release_sequence", "trace_releases", ["release_sequence"])
    op.create_index("ix_trace_releases_status", "trace_releases", ["status"])
    op.create_unique_constraint("uq_trace_release_sequence", "trace_releases", ["project_id", "release_sequence"])

    op.create_table(
        "release_repository_refs",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_id", sa.String(40), sa.ForeignKey("trace_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repository_id", sa.String(80), nullable=False),
        sa.Column("repository_name", sa.String(120), nullable=False),
        sa.Column("source_ref", sa.String(300), nullable=False),
        sa.Column("source_kind", sa.String(20), nullable=False),
        sa.Column("commit_sha", sa.String(64), nullable=False),
        sa.Column("repository_url", sa.String(500), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("release_id", "repository_id", name="uq_release_repository_ref"),
    )
    for name in ("project_id", "release_id", "commit_sha"):
        op.create_index(f"ix_release_repository_refs_{name}", "release_repository_refs", [name])

    op.create_table(
        "test_case_revisions",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("content_fingerprint", sa.String(64), nullable=False),
        sa.Column("automation_fingerprint", sa.String(64), nullable=False, server_default=""),
        sa.Column("environment_requirements", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("created_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("project_id", "case_id", "revision", name="uq_test_case_revision"),
        sa.UniqueConstraint(
            "project_id", "case_id", "content_fingerprint", "automation_fingerprint",
            name="uq_test_case_revision_fingerprint",
        ),
    )
    for name in ("project_id", "case_id", "content_fingerprint"):
        op.create_index(f"ix_test_case_revisions_{name}", "test_case_revisions", [name])

    op.create_table(
        "test_case_applicability",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("valid_from_release_id", sa.String(40), sa.ForeignKey("trace_releases.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("valid_until_release_id", sa.String(40), sa.ForeignKey("trace_releases.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("confirmed_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    for name in ("project_id", "case_id", "active"):
        op.create_index(f"ix_test_case_applicability_{name}", "test_case_applicability", [name])

    op.create_table(
        "release_test_assets",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("release_id", sa.String(40), sa.ForeignKey("trace_releases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_id", sa.String(80), nullable=False),
        sa.Column("revision_id", sa.String(40), sa.ForeignKey("test_case_revisions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("content_fingerprint", sa.String(64), nullable=False),
        sa.Column("automation_fingerprint", sa.String(64), nullable=False, server_default=""),
        sa.Column("inclusion_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("release_id", "case_id", name="uq_release_test_asset"),
    )
    for name in ("project_id", "release_id", "case_id"):
        op.create_index(f"ix_release_test_assets_{name}", "release_test_assets", [name])


def downgrade() -> None:
    op.drop_table("release_test_assets")
    op.drop_table("test_case_applicability")
    op.drop_table("test_case_revisions")
    op.drop_table("release_repository_refs")
    op.drop_constraint("uq_trace_release_sequence", "trace_releases", type_="unique")
    op.drop_index("ix_trace_releases_status", table_name="trace_releases")
    op.drop_index("ix_trace_releases_release_sequence", table_name="trace_releases")
    op.drop_column("trace_releases", "supersedes_release_id")
    op.drop_column("trace_releases", "retired_at")
    op.drop_column("trace_releases", "knowledge_fingerprint")
    op.drop_column("trace_releases", "manifest")
    op.drop_column("trace_releases", "status")
    op.drop_column("trace_releases", "release_sequence")
