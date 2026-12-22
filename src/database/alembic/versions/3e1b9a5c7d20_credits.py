"""credits

Revision ID: 3e1b9a5c7d20
Revises:
Create Date: 2026-12-22 09:07:14.116841

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "3e1b9a5c7d20"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "credits",
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("run_uuid", sa.UUID(), nullable=True),
        sa.Column("given_by", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_credits_id"), "credits", ["id"], unique=False)
    op.create_index(op.f("ix_credits_owner_id"), "credits", ["owner_id"], unique=False)
    op.create_index(op.f("ix_credits_run_uuid"), "credits", ["run_uuid"], unique=False)
    op.create_index(
        "ix_credits_welcome",
        "credits",
        ["owner_id"],
        unique=True,
        postgresql_where=sa.text("reason = 'welcome'"),
    )
    op.create_table(
        "settings",
        sa.Column("changed_by", sa.BigInteger(), nullable=False),
        sa.Column("starting_credits", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_settings_id"), "settings", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_settings_id"), table_name="settings")
    op.drop_table("settings")
    op.drop_index(
        "ix_credits_welcome",
        table_name="credits",
        postgresql_where=sa.text("reason = 'welcome'"),
    )
    op.drop_index(op.f("ix_credits_run_uuid"), table_name="credits")
    op.drop_index(op.f("ix_credits_owner_id"), table_name="credits")
    op.drop_index(op.f("ix_credits_id"), table_name="credits")
    op.drop_table("credits")
