"""cards added automatically from statements

Revision ID: 0009
Revises: 0008
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("credit_cards", sa.Column("source", sa.String(12), server_default="manual", nullable=False))


def downgrade() -> None:
    op.drop_column("credit_cards", "source")
