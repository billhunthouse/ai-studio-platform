"""requirement_prd table (raw-SQL table used by PRD agent / 需求详情 domain lookup)

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-16

背景：`requirement_prd` 一直是 raw SQL 读写（prd_agent / prd_rewrite / prd.py / testing._domain_of），
没有任何迁移建过它。新库里 GET /requirements 与 POST /requirements 直接 500
（UndefinedTable: relation "requirement_prd" does not exist）。这里补上建表。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f6a7b8c9d0e1"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("requirement_prd"):
        return
    op.create_table(
        "requirement_prd",
        sa.Column("requirement_id", sa.String(40), primary_key=True),
        sa.Column("project_id", sa.String(40), nullable=False, index=True),
        sa.Column("doc", postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        sa.Column("domain", sa.String(40), nullable=False, server_default=""),
        sa.Column("coverage", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("requirement_prd")
