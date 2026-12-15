"""scope topology node ids by project

Revision ID: f1a2b3c4d5e6
Revises: e5f6a7b8c9d0
Create Date: 2026-12-13

将全局 ID sys:{kind}:{name} 重写为 sys:{project_id}:{kind}:{name}，
避免不同项目同名服务在主键上冲突；同时扩展 ID 列长度。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def _cascade_foreign_keys() -> None:
    """更新主键时需要同步更新引用列；把拓扑边外键改为 ON UPDATE CASCADE。"""
    for column in ("src_id", "dst_id"):
        name = f"trace_system_links_{column}_fkey"
        op.execute(f"ALTER TABLE trace_system_links DROP CONSTRAINT IF EXISTS {name}")
        op.execute(
            f"ALTER TABLE trace_system_links ADD CONSTRAINT {name} "
            f"FOREIGN KEY ({column}) REFERENCES trace_systems(id) "
            f"ON DELETE CASCADE ON UPDATE CASCADE"
        )


def _rewrite(old: str, new: str) -> None:
    if old == new:
        return
    op.get_bind().execute(
        sa.text("UPDATE trace_systems SET id = :new_id WHERE id = :old_id"),
        {"new_id": new, "old_id": old},
    )


def upgrade() -> None:
    op.alter_column("trace_systems", "id", existing_type=sa.String(160),
                    type_=sa.String(255), existing_nullable=False)
    for column in ("src_id", "dst_id"):
        op.alter_column("trace_system_links", column, existing_type=sa.String(160),
                        type_=sa.String(255), existing_nullable=False)
    _cascade_foreign_keys()

    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, project_id, kind, name FROM trace_systems")).all()
    for node_id, project_id, kind, name in rows:
        _rewrite(node_id, f"sys:{project_id}:{kind}:{name}")


def downgrade() -> None:
    """回退为全局 ID；列长度保持 255，避免长名称导致回退失败。"""
    bind = op.get_bind()
    rows = bind.execute(sa.text(
        "SELECT id, project_id, kind, name FROM trace_systems")).all()
    for node_id, project_id, kind, name in rows:
        if node_id == f"sys:{project_id}:{kind}:{name}":
            _rewrite(node_id, f"sys:{kind}:{name}")
