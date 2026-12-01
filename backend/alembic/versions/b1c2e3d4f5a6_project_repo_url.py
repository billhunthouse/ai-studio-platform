"""projects.repo_url：项目空间关联代码仓库地址

Revision ID: b1c2e3d4f5a6
Revises: cd192a162710
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b1c2e3d4f5a6'
down_revision: Union[str, Sequence[str], None] = 'cd192a162710'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('repo_url', sa.String(length=300), nullable=False, server_default=''))


def downgrade() -> None:
    op.drop_column('projects', 'repo_url')
