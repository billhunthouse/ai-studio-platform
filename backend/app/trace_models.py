"""追溯平台 ORM 模型（v2.1）。

对应 docs/traceability/001-schema.sql。复用现有 users/projects/requirements。
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Enum as SAEnum, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from .db import Base


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


class TracePage(Base):
    __tablename__ = "trace_pages"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    feature_domain: Mapped[str] = mapped_column(String(100))
    prd_section: Mapped[str | None] = mapped_column(String(200))
    prototype_ref: Mapped[str | None] = mapped_column(String(500))
    business_owner: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="active")
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("project_id", "name", "feature_domain", name="uq_trace_page"),)


class TraceApi(Base):
    __tablename__ = "trace_apis"

    id: Mapped[str] = mapped_column(String(240), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(String(300), default="")
    service: Mapped[str] = mapped_column(String(100), index=True)
    request_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    response_schema: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    auth_requirement: Mapped[str] = mapped_column(String(50), default="public")
    internal_calls: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    source: Mapped[str] = mapped_column(
        SAEnum("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME",
               name="relation_source_enum", create_type=False), default="SPEC")
    spec_ref: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (UniqueConstraint("project_id", "method", "path", name="uq_trace_api"),)


class TraceCodeArtifact(Base):
    __tablename__ = "trace_code_artifacts"

    # 静态断链标记：文件含反射/动态代理/定时任务/MQ/异步等模式时记录提示（动态链路需运行时补全）

    id: Mapped[str] = mapped_column(String(300), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    repo: Mapped[str] = mapped_column(String(150))
    service: Mapped[str] = mapped_column(String(100))
    api_id: Mapped[str | None] = mapped_column(String(240), ForeignKey("trace_apis.id", ondelete="SET NULL"), index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    entry_point: Mapped[str | None] = mapped_column(String(200))
    commit_sha: Mapped[str | None] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    dynamic_hint: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class TraceTable(Base):
    __tablename__ = "trace_tables"

    id: Mapped[str] = mapped_column(String(240), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    database_name: Mapped[str] = mapped_column(String(100), index=True)
    service: Mapped[str] = mapped_column(String(100), index=True)
    schema_name: Mapped[str] = mapped_column(String(100), default="public")
    name: Mapped[str] = mapped_column(String(150))
    columns: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    indexes: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    primary_key: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")
    source: Mapped[str] = mapped_column(
        SAEnum("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME",
               name="relation_source_enum", create_type=False), default="SPEC")
    ddl_ref: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "database_name", "schema_name", "name", name="uq_trace_table"),
    )


class TraceRelation(Base):
    __tablename__ = "trace_relations"

    id = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid())
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"))

    src_type: Mapped[str] = mapped_column(
        SAEnum("requirement", "page", "api", "code_artifact", "table",
               name="entity_type_enum", create_type=False))
    src_id: Mapped[str] = mapped_column(String(300))
    rel_type: Mapped[str] = mapped_column(
        SAEnum("SPLITS_INTO", "TRIGGERS", "EXPOSED_BY", "READS_WRITES",
               "CROSS_DB_READ", "DERIVED_FROM",
               name="relation_type_enum", create_type=False))
    dst_type: Mapped[str] = mapped_column(
        SAEnum("requirement", "page", "api", "code_artifact", "table",
               name="entity_type_enum", create_type=False))
    dst_id: Mapped[str] = mapped_column(String(300))

    source: Mapped[str] = mapped_column(
        SAEnum("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME",
               name="relation_source_enum", create_type=False), default="HUMAN")
    confidence: Mapped[int] = mapped_column(default=100)
    status: Mapped[str] = mapped_column(
        SAEnum("proposed", "confirmed", "stale", "rejected",
               name="relation_status_enum", create_type=False), default="proposed")

    valid_from_release: Mapped[str | None] = mapped_column(String(20))
    valid_to_release: Mapped[str | None] = mapped_column(String(20))

    first_seen_scan = mapped_column(UUID(as_uuid=False), nullable=True)
    last_seen_scan = mapped_column(UUID(as_uuid=False), nullable=True)
    last_seen_commit: Mapped[str | None] = mapped_column(String(40))
    confirmed_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column()
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint(
            "project_id", "src_type", "src_id", "rel_type", "dst_type", "dst_id",
            name="uq_trace_relation",
        ),
        Index("idx_rel_src", "project_id", "src_type", "src_id", "status"),
        Index("idx_rel_dst", "project_id", "dst_type", "dst_id", "status"),
    )


class TraceRelease(Base):
    __tablename__ = "trace_releases"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_sequence: Mapped[int] = mapped_column(Integer, default=0, index=True)
    version: Mapped[str] = mapped_column(String(20))
    name: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    knowledge_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    changelog: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    released_at: Mapped[datetime | None] = mapped_column()
    retired_at: Mapped[datetime | None] = mapped_column()
    supersedes_release_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("trace_releases.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_trace_release"),
        UniqueConstraint("project_id", "release_sequence", name="uq_trace_release_sequence"),
    )


class ReleaseRepositoryRef(Base):
    __tablename__ = "release_repository_refs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str] = mapped_column(String(40), ForeignKey("trace_releases.id", ondelete="CASCADE"), index=True)
    repository_id: Mapped[str] = mapped_column(String(80))
    repository_name: Mapped[str] = mapped_column(String(120))
    source_ref: Mapped[str] = mapped_column(String(300))
    source_kind: Mapped[str] = mapped_column(String(20))
    commit_sha: Mapped[str] = mapped_column(String(64), index=True)
    repository_url: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (UniqueConstraint("release_id", "repository_id", name="uq_release_repository_ref"),)


class TestCaseRevision(Base):
    __tablename__ = "test_case_revisions"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(80), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    content_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    content_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    automation_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    environment_requirements: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source: Mapped[str] = mapped_column(String(40), default="manual")
    created_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "case_id", "revision", name="uq_test_case_revision"),
        UniqueConstraint(
            "project_id", "case_id", "content_fingerprint", "automation_fingerprint",
            name="uq_test_case_revision_fingerprint",
        ),
    )


class TestCaseApplicability(Base):
    __tablename__ = "test_case_applicability"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(80), index=True)
    valid_from_release_id: Mapped[str] = mapped_column(String(40), ForeignKey("trace_releases.id", ondelete="RESTRICT"))
    valid_until_release_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("trace_releases.id", ondelete="RESTRICT"), nullable=True
    )
    reason: Mapped[str] = mapped_column(Text, default="")
    confirmed_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class ReleaseTestAsset(Base):
    __tablename__ = "release_test_assets"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    release_id: Mapped[str] = mapped_column(String(40), ForeignKey("trace_releases.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[str] = mapped_column(String(80), index=True)
    revision_id: Mapped[str] = mapped_column(String(40), ForeignKey("test_case_revisions.id", ondelete="RESTRICT"))
    content_fingerprint: Mapped[str] = mapped_column(String(64))
    automation_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    inclusion_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (UniqueConstraint("release_id", "case_id", name="uq_release_test_asset"),)


class TraceScanRun(Base):
    __tablename__ = "trace_scan_runs"

    id = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid())
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    adapter: Mapped[str] = mapped_column(String(40))
    repo: Mapped[str | None] = mapped_column(String(150))
    commit_sha: Mapped[str | None] = mapped_column(String(40), index=True)
    trigger: Mapped[str] = mapped_column(String(10), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="running")
    extracted_count: Mapped[int] = mapped_column(default=0)
    proposed_count: Mapped[int] = mapped_column(default=0)
    confirmed_count: Mapped[int] = mapped_column(default=0)
    stale_count: Mapped[int] = mapped_column(default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    finished_at: Mapped[datetime | None] = mapped_column()
    started_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))


class TraceAuditLog(Base):
    __tablename__ = "trace_audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    actor_name: Mapped[str] = mapped_column(String(80), default="")
    action: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str | None] = mapped_column(
        SAEnum("requirement", "page", "api", "code_artifact", "table",
               name="entity_type_enum", create_type=False), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(String(300))
    relation_id = mapped_column(UUID(as_uuid=False), nullable=True)
    before_data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    after_data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


# ---------------------------------------------------------------- 系统拓扑（知识图谱第二层）
# 与实体级追溯图（五类实体 + trace_relations）分层共存：拓扑节点是系统/服务/前端应用，
# 边带契约与 Topic 载荷。kind/link_type 用 String + 应用层校验（加协议类型不用迁移），
# source/status 复用 relation_source_enum / relation_status_enum（create_type=False）。


class TraceSystem(Base):
    """拓扑节点：system / microservice / frontend_app / gateway。"""

    __tablename__ = "trace_systems"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)  # sys:{pid}:{kind}:{name}
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(120))
    platform: Mapped[str] = mapped_column(String(20), default="")  # web/h5/mp/app（仅 frontend_app）
    owner: Mapped[str] = mapped_column(String(80), default="")
    repo: Mapped[str] = mapped_column(String(150), default="")
    module: Mapped[str] = mapped_column(String(120), default="")  # Maven 模块名（microservice）
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # 生命周期，不走审核流
    source: Mapped[str] = mapped_column(
        SAEnum("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME",
               name="relation_source_enum", create_type=False), default="HUMAN")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "kind", "name", name="uq_trace_system"),
    )


class TraceSystemLink(Base):
    """拓扑边：http_call / rpc / mq_pub / mq_sub / event / gateway_route / config_key / cross_db_read。

    status 走与 trace_relations 相同的审核流（proposed→confirmed/rejected）：
    扫描硬证据直接 confirmed，手工/推断登记进 proposed 待人审。
    """

    __tablename__ = "trace_system_links"

    id = mapped_column(UUID(as_uuid=False), primary_key=True, server_default=func.gen_random_uuid())
    project_id: Mapped[str] = mapped_column(String(40), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    src_id: Mapped[str] = mapped_column(String(255), ForeignKey("trace_systems.id", ondelete="CASCADE", onupdate="CASCADE"))
    dst_id: Mapped[str] = mapped_column(String(255), ForeignKey("trace_systems.id", ondelete="CASCADE", onupdate="CASCADE"))
    link_type: Mapped[str] = mapped_column(String(30), index=True)
    contract: Mapped[str] = mapped_column(String(300), default="")  # 契约摘要：POST /api/...、Maven 坐标、Dubbo 接口名
    topic: Mapped[str] = mapped_column(String(200), default="")  # MQ Topic / 事件名 / 配置中心 Key
    evidence: Mapped[str] = mapped_column(String(500), default="")  # 证据：源码文件 / pom.xml / 登记说明
    source: Mapped[str] = mapped_column(
        SAEnum("SPEC", "CODE_SCAN", "DOC_PARSE", "HUMAN", "AI_INFER", "OTEL_RUNTIME",
               name="relation_source_enum", create_type=False), default="HUMAN")
    confidence: Mapped[int] = mapped_column(default=100)
    status: Mapped[str] = mapped_column(
        SAEnum("proposed", "confirmed", "stale", "rejected",
               name="relation_status_enum", create_type=False), default="proposed")
    confirmed_by: Mapped[str | None] = mapped_column(String(40), ForeignKey("users.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column()
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("project_id", "src_id", "dst_id", "link_type", "contract",
                         name="uq_trace_system_link"),
        Index("idx_syslink_src", "project_id", "src_id", "status"),
        Index("idx_syslink_dst", "project_id", "dst_id", "status"),
    )
