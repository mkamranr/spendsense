"""Move default category colours to the validated categorical palette.

Only rows still on the old default colour are changed, so a user's own recolouring
is preserved.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# system_key of the top-level group: (old default, new validated colour)
CHANGES = {
    "food": ("#E5484D", "#257de0"),
    "transportation": ("#F5C542", "#f47230"),
    "shopping": ("#6E56CF", "#00b894"),
    "bills": ("#5B4FE0", "#f2a600"),
    "health": ("#30A46C", "#ee7fac"),
    "entertainment": ("#3E63DD", "#008a17"),
    "family": ("#F59E3D", "#6a4ce2"),
    "financial": ("#0EA5A4", "#ec4647"),
    "other": ("#8B8D98", "#9a9cab"),
}

_SQL = sa.text(
    "UPDATE categories c SET color = :new FROM categories p "
    "WHERE (c.id = p.id OR c.parent_id = p.id) AND p.system_key = :key AND p.parent_id IS NULL "
    "AND upper(c.color) = upper(:old)"
)


def upgrade() -> None:
    for key, (old, new) in CHANGES.items():
        op.execute(_SQL.bindparams(key=key, old=old, new=new))


def downgrade() -> None:
    for key, (old, new) in CHANGES.items():
        op.execute(_SQL.bindparams(key=key, old=new, new=old))
