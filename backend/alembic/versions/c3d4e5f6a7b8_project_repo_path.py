"""projects.repo_path：项目绑定的本地仓库路径（仓库接入克隆后自动写入）

Revision ID: c3d4e5f6a7b8
Revises: b1c2e3d4f5a6
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b1c2e3d4f5a6'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('repo_path', sa.String(length=500), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('projects', 'repo_path')
