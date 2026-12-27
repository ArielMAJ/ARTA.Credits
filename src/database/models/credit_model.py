from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.database.models.model_base import ModelBase


class EntryModel(ModelBase):
    """
    One line for each time the credits of an owner changed. What it has is the sum of
    them, so it is always possible to say where the credits came from and went to.
    """

    __tablename__ = "entries"
    __table_args__ = (
        Index("ix_entries_owner", "project", "owner", "id"),
        Index("ix_entries_reference", "project", "reference"),
        Index("ix_entries_session", "project", "owner", "used_by", "session_at"),
        # For what a whole project used today
        Index("ix_entries_day", "project", "created_at"),
        # So that nobody is welcomed twice, not even with another owner
        Index(
            "ix_entries_welcome",
            "project",
            "owner",
            unique=True,
            postgresql_where=text("reason = 'welcome'"),
        ),
        Index(
            "ix_entries_welcome_person",
            "project",
            "person",
            unique=True,
            postgresql_where=text("reason = 'welcome'"),
        ),
    )

    project: Mapped[str] = mapped_column(String(40), nullable=False)
    owner: Mapped[str] = mapped_column(String(80), nullable=False)
    amount: Mapped[int] = mapped_column(Integer(), nullable=False)
    """Negative when credits were used or taken back"""
    allowance: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    """What was paid with the allowance. Negative when it was given back"""
    price: Mapped[int] = mapped_column(Integer(), nullable=False, default=0)
    """What the action costs, paid or not. Negative when it was given back"""
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    """welcome, gift, grant, use or refund"""
    action: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """What the project calls this use, to charge it only once"""
    person: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """In a welcome, who got it. Empty when the person already had one"""
    belongs_to: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """In a welcome, whose the owner is, also when the person already had one"""
    given_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """The admin, in a gift"""
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6), nullable=True)
    """What the project really paid for it"""
    used_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """The person, in a use"""
    session_at: Mapped[datetime | None] = mapped_column(DateTime(), nullable=True)
    """When the session of this use began"""


class GrantModel(ModelBase):
    """
    Credits that end on a date. They are also a line in the entries, and what is left of
    them is what no use took. Nothing is written when they end: they only stop counting.
    """

    __tablename__ = "grants"
    __table_args__ = (
        Index("ix_grants_reference", "project", "owner", "reference", unique=True),
    )

    project: Mapped[str] = mapped_column(String(40), nullable=False)
    owner: Mapped[str] = mapped_column(String(80), nullable=False)
    reference: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    amount: Mapped[int] = mapped_column(Integer(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(), nullable=False)
    given_by: Mapped[str] = mapped_column(String(80), nullable=False)
    revoked_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    """Who ended it before its date, which is then the moment when it was done"""


class GrantUseModel(ModelBase):
    """How much of a grant a line of the entries took. Negative when it was given back."""

    __tablename__ = "grant_uses"

    grant_id: Mapped[int] = mapped_column(ForeignKey("grants.id"), index=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer(), nullable=False)


class RulesModel(ModelBase):
    """One line for each time someone changed them. The last one is in use."""

    __tablename__ = "rules"
    __table_args__ = (Index("ix_rules_project", "project", "id"),)

    project: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(80), nullable=False)
    values: Mapped[dict] = mapped_column(JSONB(), nullable=False)


class OwnerRulesModel(ModelBase):
    """The same, for one owner."""

    __tablename__ = "owner_rules"
    __table_args__ = (Index("ix_owner_rules_owner", "project", "owner", "id"),)

    project: Mapped[str] = mapped_column(String(40), nullable=False)
    owner: Mapped[str] = mapped_column(String(80), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(80), nullable=False)
    allowance: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    daily_limit: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    unlimited: Mapped[bool] = mapped_column(Boolean(), nullable=False, default=False)
    session_allowance: Mapped[int | None] = mapped_column(Integer(), nullable=True)


class SpendingModel(ModelBase):
    """What an owner chose about its own credits. The last one is in use."""

    __tablename__ = "spending"
    __table_args__ = (Index("ix_spending_owner", "project", "owner", "id"),)

    project: Mapped[str] = mapped_column(String(40), nullable=False)
    owner: Mapped[str] = mapped_column(String(80), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean(), nullable=False)
    monthly_limit: Mapped[int | None] = mapped_column(Integer(), nullable=True)
