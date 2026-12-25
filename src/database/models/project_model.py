from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from src.database.models.model_base import ModelBase


class ProjectModel(ModelBase):
    """One that was registered by who takes care of all of them, and not in `PROJECTS`."""

    __tablename__ = "projects"

    slug: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    created_by: Mapped[str] = mapped_column(String(80), nullable=False)


class ProjectKeyModel(ModelBase):
    """A key of any project, also of the ones in `PROJECTS`. Only its hash is known."""

    __tablename__ = "project_keys"

    project: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    key_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[str] = mapped_column(String(80), nullable=False)
    revoked_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
