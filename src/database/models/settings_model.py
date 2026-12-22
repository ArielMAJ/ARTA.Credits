from sqlalchemy import BigInteger, Integer
from sqlalchemy.orm import Mapped, mapped_column

from src.database.models.model_base import ModelBase


class SettingsModel(ModelBase):
    """One line for each time an admin changed them. The last one is in use."""

    __tablename__ = "settings"

    changed_by: Mapped[int] = mapped_column(BigInteger(), nullable=False)
    starting_credits: Mapped[int] = mapped_column(Integer(), nullable=False)
