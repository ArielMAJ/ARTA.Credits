"""whose each owner is

The version before this one still works with it. It leaves the new column empty, and the
next request of that owner fills it.

Revision ID: 5a90d3b8e146
Revises: c41e7f92d358
Create Date: 2026-12-26 14:05:12.480211

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5a90d3b8e146"
down_revision: Union[str, None] = "c41e7f92d358"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "entries", sa.Column("belongs_to", sa.String(length=80), nullable=True)
    )
    op.execute("UPDATE entries SET belongs_to = person WHERE reason = 'welcome'")


def downgrade() -> None:
    op.drop_column("entries", "belongs_to")
