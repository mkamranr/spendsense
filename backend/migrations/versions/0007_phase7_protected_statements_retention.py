"""phase7: password-protected statements, statement retention

Revision ID: 0007
Revises: 0006
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE processing_status ADD VALUE IF NOT EXISTS 'password_required' BEFORE 'uploaded'")
    op.add_column("statements", sa.Column("password_protected", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("users", sa.Column("statement_retention_days", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "statement_retention_days")
    op.drop_column("statements", "password_protected")
    # PostgreSQL can't drop an enum value; 'password_required' stays harmlessly.
