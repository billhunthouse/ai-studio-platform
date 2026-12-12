"""bridge legacy traceability DDL into Alembic

Revision ID: d9e0f1a2b3c4
Revises: d4e5f6a7b8c9
Create Date: 2026-12-11

The traceability schema historically lived in docs/traceability/001-schema.sql
and two standalone migration scripts. This bridge adopts those objects without
recreating or deleting existing installations, while making a clean Alembic
upgrade sufficient for a new database.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "d9e0f1a2b3c4"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _has_column(table: str, column: str) -> bool:
    if not _has_table(table):
        return False
    return any(item["name"] == column for item in sa.inspect(op.get_bind()).get_columns(table))


def _create_enums() -> None:
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE entity_type_enum AS ENUM
            ('requirement','page','api','code_artifact','table');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE relation_type_enum AS ENUM
            ('SPLITS_INTO','TRIGGERS','EXPOSED_BY','READS_WRITES','CROSS_DB_READ','DERIVED_FROM');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE relation_source_enum AS ENUM
            ('SPEC','CODE_SCAN','DOC_PARSE','HUMAN','AI_INFER','OTEL_RUNTIME');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute(
        """
        DO $$ BEGIN
          CREATE TYPE relation_status_enum AS ENUM
            ('proposed','confirmed','stale','rejected');
        EXCEPTION WHEN duplicate_object THEN NULL; END $$;
        """
    )
    op.execute("ALTER TYPE relation_source_enum ADD VALUE IF NOT EXISTS 'OTEL_RUNTIME'")


def upgrade() -> None:
    _create_enums()
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    source_enum = postgresql.ENUM(name="relation_source_enum", create_type=False)
    status_enum = postgresql.ENUM(name="relation_status_enum", create_type=False)
    entity_enum = postgresql.ENUM(name="entity_type_enum", create_type=False)
    relation_enum = postgresql.ENUM(name="relation_type_enum", create_type=False)

    if not _has_table("trace_pages"):
        op.create_table(
            "trace_pages",
            sa.Column("id", sa.String(120), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("feature_domain", sa.String(100), nullable=False),
            sa.Column("prd_section", sa.String(200)),
            sa.Column("prototype_ref", sa.String(500)),
            sa.Column("business_owner", sa.String(80)),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "name", "feature_domain", name="uq_trace_page"),
        )
        op.create_index("ix_trace_pages_project_id", "trace_pages", ["project_id"])

    if not _has_table("trace_apis"):
        op.create_table(
            "trace_apis",
            sa.Column("id", sa.String(240), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("method", sa.String(10), nullable=False),
            sa.Column("path", sa.String(200), nullable=False),
            sa.Column("summary", sa.String(300), nullable=False, server_default=""),
            sa.Column("service", sa.String(100), nullable=False),
            sa.Column("request_schema", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("response_schema", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("auth_requirement", sa.String(50), nullable=False, server_default="public"),
            sa.Column("internal_calls", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("source", source_enum, nullable=False, server_default="SPEC"),
            sa.Column("spec_ref", sa.String(500)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "method", "path", name="uq_trace_api"),
        )
        op.create_index("ix_trace_apis_project_id", "trace_apis", ["project_id"])
        op.create_index("ix_trace_apis_service", "trace_apis", ["project_id", "service"])
        op.execute("CREATE INDEX idx_trace_apis_path ON trace_apis USING gin (path gin_trgm_ops)")

    if not _has_table("trace_code_artifacts"):
        op.create_table(
            "trace_code_artifacts",
            sa.Column("id", sa.String(300), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("repo", sa.String(150), nullable=False),
            sa.Column("service", sa.String(100), nullable=False),
            sa.Column("api_id", sa.String(240), sa.ForeignKey("trace_apis.id", ondelete="SET NULL")),
            sa.Column("file_path", sa.String(500), nullable=False),
            sa.Column("entry_point", sa.String(200)),
            sa.Column("commit_sha", sa.String(40)),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("dynamic_hint", sa.String(300), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_trace_code_artifacts_project_id", "trace_code_artifacts", ["project_id"])
        op.create_index("ix_trace_code_artifacts_api_id", "trace_code_artifacts", ["api_id"])
        op.create_index("ix_trace_code_artifacts_commit_sha", "trace_code_artifacts", ["commit_sha"])
    elif not _has_column("trace_code_artifacts", "dynamic_hint"):
        op.add_column("trace_code_artifacts", sa.Column("dynamic_hint", sa.String(300), nullable=False, server_default=""))

    if not _has_table("trace_tables"):
        op.create_table(
            "trace_tables",
            sa.Column("id", sa.String(240), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("database_name", sa.String(100), nullable=False),
            sa.Column("service", sa.String(100), nullable=False),
            sa.Column("schema_name", sa.String(100), nullable=False, server_default="public"),
            sa.Column("name", sa.String(150), nullable=False),
            sa.Column("columns", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("indexes", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("primary_key", sa.String(200)),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("source", source_enum, nullable=False, server_default="SPEC"),
            sa.Column("ddl_ref", sa.String(500)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "database_name", "schema_name", "name", name="uq_trace_table"),
        )
        op.create_index("ix_trace_tables_project_id", "trace_tables", ["project_id"])

    if not _has_table("trace_relations"):
        op.create_table(
            "trace_relations",
            sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True, server_default=sa.func.gen_random_uuid()),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("src_type", entity_enum, nullable=False),
            sa.Column("src_id", sa.String(300), nullable=False),
            sa.Column("rel_type", relation_enum, nullable=False),
            sa.Column("dst_type", entity_enum, nullable=False),
            sa.Column("dst_id", sa.String(300), nullable=False),
            sa.Column("source", source_enum, nullable=False),
            sa.Column("confidence", sa.SmallInteger(), nullable=False, server_default="100"),
            sa.Column("status", status_enum, nullable=False, server_default="proposed"),
            sa.Column("valid_from_release", sa.String(20)),
            sa.Column("valid_to_release", sa.String(20)),
            sa.Column("first_seen_scan", postgresql.UUID(as_uuid=False)),
            sa.Column("last_seen_scan", postgresql.UUID(as_uuid=False)),
            sa.Column("last_seen_commit", sa.String(40)),
            sa.Column("confirmed_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("confirmed_at", sa.DateTime(timezone=True)),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "src_type", "src_id", "rel_type", "dst_type", "dst_id", name="uq_trace_relation"),
        )
        op.create_index("idx_rel_src", "trace_relations", ["project_id", "src_type", "src_id", "status"])
        op.create_index("idx_rel_dst", "trace_relations", ["project_id", "dst_type", "dst_id", "status"])

    if not _has_table("trace_releases"):
        op.create_table(
            "trace_releases",
            sa.Column("id", sa.String(40), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version", sa.String(20), nullable=False),
            sa.Column("name", sa.String(120)),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("changelog", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
            sa.Column("snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("released_at", sa.DateTime(timezone=True)),
            sa.Column("created_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "version", name="uq_trace_release"),
        )
        op.create_index("ix_trace_releases_project_id", "trace_releases", ["project_id"])

    if not _has_table("trace_scan_runs"):
        op.create_table(
            "trace_scan_runs",
            sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True, server_default=sa.func.gen_random_uuid()),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("adapter", sa.String(40), nullable=False),
            sa.Column("repo", sa.String(150)),
            sa.Column("commit_sha", sa.String(40)),
            sa.Column("trigger", sa.String(10), nullable=False, server_default="manual"),
            sa.Column("status", sa.String(20), nullable=False, server_default="running"),
            sa.Column("extracted_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("proposed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("confirmed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("stale_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_message", sa.Text()),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("finished_at", sa.DateTime(timezone=True)),
            sa.Column("started_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL")),
        )
        op.create_index("ix_trace_scan_runs_project_id", "trace_scan_runs", ["project_id"])

    if not _has_table("trace_audit_logs"):
        op.create_table(
            "trace_audit_logs",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_id", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("actor_name", sa.String(80), nullable=False, server_default=""),
            sa.Column("action", sa.String(40), nullable=False),
            sa.Column("entity_type", entity_enum),
            sa.Column("entity_id", sa.String(300)),
            sa.Column("relation_id", postgresql.UUID(as_uuid=False)),
            sa.Column("before_data", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("after_data", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_trace_audit_logs_project_id", "trace_audit_logs", ["project_id"])

    if not _has_table("trace_systems"):
        op.create_table(
            "trace_systems",
            sa.Column("id", sa.String(160), primary_key=True),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(30), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("platform", sa.String(20), nullable=False, server_default=""),
            sa.Column("owner", sa.String(80), nullable=False, server_default=""),
            sa.Column("repo", sa.String(150), nullable=False, server_default=""),
            sa.Column("module", sa.String(120), nullable=False, server_default=""),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(20), nullable=False, server_default="active"),
            sa.Column("source", source_enum, nullable=False, server_default="HUMAN"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "kind", "name", name="uq_trace_system"),
        )
        op.create_index("ix_trace_systems_project_id", "trace_systems", ["project_id"])
        op.create_index("ix_trace_systems_kind", "trace_systems", ["project_id", "kind"])

    if not _has_table("trace_system_links"):
        op.create_table(
            "trace_system_links",
            sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True, server_default=sa.func.gen_random_uuid()),
            sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("src_id", sa.String(160), sa.ForeignKey("trace_systems.id", ondelete="CASCADE"), nullable=False),
            sa.Column("dst_id", sa.String(160), sa.ForeignKey("trace_systems.id", ondelete="CASCADE"), nullable=False),
            sa.Column("link_type", sa.String(30), nullable=False),
            sa.Column("contract", sa.String(300), nullable=False, server_default=""),
            sa.Column("topic", sa.String(200), nullable=False, server_default=""),
            sa.Column("evidence", sa.String(500), nullable=False, server_default=""),
            sa.Column("source", source_enum, nullable=False, server_default="HUMAN"),
            sa.Column("confidence", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("status", status_enum, nullable=False, server_default="proposed"),
            sa.Column("confirmed_by", sa.String(40), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("confirmed_at", sa.DateTime(timezone=True)),
            sa.Column("note", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("project_id", "src_id", "dst_id", "link_type", "contract", name="uq_trace_system_link"),
        )
        op.create_index("idx_syslink_src", "trace_system_links", ["project_id", "src_id", "status"])
        op.create_index("idx_syslink_dst", "trace_system_links", ["project_id", "dst_id", "status"])

    for column in ("planned_release", "released_in"):
        if not _has_column("requirements", column):
            op.add_column("requirements", sa.Column(column, sa.String(20)))


def downgrade() -> None:
    # Adoption migration: legacy traceability objects and data are intentionally
    # retained. Downgrading the release-governance revision remains reversible
    # without destroying pre-existing traceability installations.
    pass
