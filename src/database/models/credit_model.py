from uuid import UUID as PyUUID

from sqlalchemy import UUID, BigInteger, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from src.database.models.model_base import ModelBase


class CreditModel(ModelBase):
    """
    One line for each time the credits of an account changed. What it has is the sum of
    them, so it is always possible to say where the credits came from and went to.
    """

    __tablename__ = "credits"
    __table_args__ = (
        # So that nobody is welcomed twice
        Index(
            "ix_credits_welcome",
            "owner_id",
            unique=True,
            postgresql_where=text("reason = 'welcome'"),
        ),
    )

    owner_id: Mapped[int] = mapped_column(BigInteger(), nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer(), nullable=False)
    """Negative when credits were used or taken back"""
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    """welcome, gift, run or refund"""
    run_uuid: Mapped[PyUUID | None] = mapped_column(UUID(), nullable=True, index=True)
    given_by: Mapped[int | None] = mapped_column(BigInteger(), nullable=True)
    """The admin, in a gift"""
