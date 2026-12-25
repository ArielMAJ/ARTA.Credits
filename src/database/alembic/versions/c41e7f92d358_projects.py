"""projects

Revision ID: c41e7f92d358
Revises: 8d27c40fb1a6
Create Date: 2026-12-25 17:02:18.224910

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c41e7f92d358"
down_revision: Union[str, None] = "8d27c40fb1a6"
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
        "projects",
        *_base(),
        sa.Column("slug", sa.String(length=40), nullable=False, unique=True),
        sa.Column("created_by", sa.String(length=80), nullable=False),
    )
    op.create_index("ix_projects_id", "projects", ["id"])
    op.create_table(
        "project_keys",
        *_base(),
        sa.Column("project", sa.String(length=40), nullable=False),
        sa.Column("key_sha256", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_by", sa.String(length=80), nullable=False),
        sa.Column("revoked_by", sa.String(length=80), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_project_keys_id", "project_keys", ["id"])
    op.create_index("ix_project_keys_project", "project_keys", ["project"])


def downgrade() -> None:
    op.drop_table("project_keys")
    op.drop_table("projects")
