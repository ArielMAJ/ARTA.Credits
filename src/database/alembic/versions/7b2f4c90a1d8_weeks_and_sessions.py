"""sessions, credits that end on a date, and what each owner chose about them

The version before this one still works with it, as it only adds.

Revision ID: 7b2f4c90a1d8
Revises: 5a90d3b8e146
Create Date: 2026-12-27 03:10:41.127304

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7b2f4c90a1d8"
down_revision: Union[str, None] = "5a90d3b8e146"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    ]


def _text(name: str, length: int) -> sa.Column:
    return sa.Column(name, sa.String(length=length), nullable=False)


def upgrade() -> None:
    op.add_column("entries", sa.Column("used_by", sa.String(length=80)))
    op.add_column("entries", sa.Column("session_at", sa.DateTime()))
    op.create_index(
        "ix_entries_session", "entries", ["project", "owner", "used_by", "session_at"]
    )
    op.add_column("owner_rules", sa.Column("session_allowance", sa.Integer()))
    op.create_table(
        "grants",
        *_base(),
        _text("project", 40),
        _text("owner", 80),
        _text("reference", 80),
        _text("kind", 40),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        _text("given_by", 80),
        sa.Column("revoked_by", sa.String(length=80), nullable=True),
    )
    op.create_index("ix_grants_id", "grants", ["id"])
    op.create_index(
        "ix_grants_reference", "grants", ["project", "owner", "reference"], unique=True
    )
    op.create_table(
        "grant_uses",
        *_base(),
        sa.Column("grant_id", sa.Integer(), sa.ForeignKey("grants.id"), nullable=False),
        sa.Column(
            "entry_id", sa.Integer(), sa.ForeignKey("entries.id"), nullable=False
        ),
        sa.Column("amount", sa.Integer(), nullable=False),
    )
    for column in ("id", "grant_id", "entry_id"):
        op.create_index(f"ix_grant_uses_{column}", "grant_uses", [column])
    op.create_table(
        "spending",
        *_base(),
        _text("project", 40),
        _text("owner", 80),
        _text("changed_by", 80),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("monthly_limit", sa.Integer(), nullable=True),
    )
    op.create_index("ix_spending_id", "spending", ["id"])
    op.create_index("ix_spending_owner", "spending", ["project", "owner", "id"])


def downgrade() -> None:
    for table in ("spending", "grant_uses", "grants"):
        op.drop_table(table)
    op.drop_column("owner_rules", "session_allowance")
    op.drop_index("ix_entries_session", table_name="entries")
    op.drop_column("entries", "session_at")
    op.drop_column("entries", "used_by")
