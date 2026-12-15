"""Agent evaluation storage, created only by ``python -m app.agent_evaluation.schema``.

Separate metadata deliberately keeps these tables out of application startup create_all.
Target revisions, secrets and review decisions are append-only.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, JSON, String, Text, UniqueConstraint, event, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class EvaluationBase(DeclarativeBase):
    pass


class Secret(EvaluationBase):
    __tablename__ = "agent_eval_secrets"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), index=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectTarget(EvaluationBase):
    __tablename__ = "agent_eval_targets"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), index=True)
    name: Mapped[str] = mapped_column(String(120))
    agent_url: Mapped[str] = mapped_column(String(500))
    commerce_url: Mapped[str] = mapped_column(String(500))
    environment: Mapped[str] = mapped_column(String(20))
    secret_ref: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProjectConversation(EvaluationBase):
    __tablename__ = "agent_eval_conversations"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), index=True)
    target_id: Mapped[str] = mapped_column(String(80))
    target_revision: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str | None] = mapped_column(String(160))
    secret_ref: Mapped[str | None] = mapped_column(String(80))
    busy_operation: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatOperation(EvaluationBase):
    __tablename__ = "agent_eval_chat_operations"
    __table_args__ = (UniqueConstraint("project_id", "actor_id", "target_id", "request_id", name="uq_agent_eval_chat_request"),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(80))
    session_id: Mapped[str] = mapped_column(String(80))
    request_id: Mapped[str] = mapped_column(String(120))
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), default="executing")
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Review(EvaluationBase):
    __tablename__ = "agent_eval_reviews"
    __table_args__ = (UniqueConstraint("run_id", "revision", name="uq_agent_eval_review_revision"),)
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[str] = mapped_column(String(80), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    case_id: Mapped[str] = mapped_column(String(120))
    check_name: Mapped[str] = mapped_column(String(160))
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    evidence_sha256: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FixtureLease(EvaluationBase):
    """One attempt per explicitly registered test fixture, including unknown outcomes."""
    __tablename__ = "agent_eval_fixture_leases"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(40))
    run_id: Mapped[str] = mapped_column(String(80))
    case_id: Mapped[str] = mapped_column(String(120))
    state: Mapped[str] = mapped_column(String(20), default="reserved")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def _immutable(*_):
    raise ValueError("Agent evaluation revisions and reviews are immutable; append a new revision")


for _model in (ProjectTarget, Secret, Review):
    event.listen(_model, "before_update", _immutable)
    event.listen(_model, "before_delete", _immutable)
