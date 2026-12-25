"""many projects

Copies what EdgeSimPy had to the new tables. The old ones stay, so that the version before
this one still works if it has to come back.

Revision ID: 8d27c40fb1a6
Revises: 3e1b9a5c7d20
Create Date: 2026-12-25 15:20:41.507318

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "8d27c40fb1a6"
down_revision: Union[str, None] = "3e1b9a5c7d20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _base() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "entries",
        *_base(),
        sa.Column("project", sa.String(length=40), nullable=False),
        sa.Column("owner", sa.String(length=80), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("allowance", sa.Integer(), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("action", sa.String(length=40), nullable=True),
        sa.Column("reference", sa.String(length=80), nullable=True),
        sa.Column("person", sa.String(length=80), nullable=True),
        sa.Column("given_by", sa.String(length=80), nullable=True),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
    )
    op.create_index("ix_entries_id", "entries", ["id"])
    op.create_index("ix_entries_owner", "entries", ["project", "owner", "id"])
    op.create_index("ix_entries_reference", "entries", ["project", "reference"])
    op.create_index("ix_entries_day", "entries", ["project", "created_at"])
    for name, column in (
        ("ix_entries_welcome", "owner"),
        ("ix_entries_welcome_person", "person"),
    ):
        op.create_index(
            name,
            "entries",
            ["project", column],
            unique=True,
            postgresql_where=sa.text("reason = 'welcome'"),
        )
    op.create_table(
        "rules",
        *_base(),
        sa.Column("project", sa.String(length=40), nullable=False),
        sa.Column("changed_by", sa.String(length=80), nullable=False),
        sa.Column("values", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_rules_id", "rules", ["id"])
    op.create_index("ix_rules_project", "rules", ["project", "id"])
    op.create_table(
        "owner_rules",
        *_base(),
        sa.Column("project", sa.String(length=40), nullable=False),
        sa.Column("owner", sa.String(length=80), nullable=False),
        sa.Column("changed_by", sa.String(length=80), nullable=False),
        sa.Column("allowance", sa.Integer(), nullable=True),
        sa.Column("daily_limit", sa.Integer(), nullable=True),
        sa.Column("unlimited", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_owner_rules_id", "owner_rules", ["id"])
    op.create_index("ix_owner_rules_owner", "owner_rules", ["project", "owner", "id"])

    op.execute("""
        INSERT INTO entries (created_at, updated_at, project, owner, amount, allowance,
                             price, reason, action, reference, person, given_by)
        SELECT created_at, updated_at, 'edgesimpy', owner_id::text, amount, 0,
               CASE WHEN reason IN ('run', 'refund') THEN -amount ELSE 0 END,
               CASE reason WHEN 'run' THEN 'use' ELSE reason END,
               CASE WHEN reason IN ('run', 'refund') THEN 'run' END,
               run_uuid::text,
               CASE reason WHEN 'welcome' THEN owner_id::text END,
               given_by::text
        FROM credits ORDER BY id
    """)
    op.execute("""
        INSERT INTO rules (created_at, updated_at, project, changed_by, values)
        SELECT created_at, updated_at, 'edgesimpy', changed_by::text,
               jsonb_build_object('starting_credits', starting_credits)
        FROM settings ORDER BY id
    """)


def downgrade() -> None:
    op.drop_table("owner_rules")
    op.drop_table("rules")
    op.drop_table("entries")
