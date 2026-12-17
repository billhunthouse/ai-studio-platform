"""requirement_approvals / requirement_approval_events tables

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-16

这两个表在 app/models.py 里声明了（RequirementApproval / RequirementApprovalEvent），
但没有任何迁移建过它们，新库里 /requirements/{id}/approval 一类接口直接 UndefinedTable。
直接按 ORM 元数据建表，列定义以 models.py 为准。
"""
from typing import Sequence, Union

from alembic import op

from app.db import Base

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None

TABLES = ("requirement_approvals", "requirement_approval_events")


def upgrade() -> None:
    bind = op.get_bind()
    for name in TABLES:
        Base.metadata.tables[name].create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    for name in reversed(TABLES):
        Base.metadata.tables[name].drop(bind, checkfirst=True)
