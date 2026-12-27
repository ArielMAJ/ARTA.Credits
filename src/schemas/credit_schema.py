from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from src.schemas.rules import (
    HIGHEST,
    Action,
    Amount,
    Moment,
    Name,
    OwnerRules,
    Period,
)


def _not_zero(amount: int) -> int:
    if amount == 0:
        raise ValueError("Zero changes nothing")
    return amount


def _later(moment: datetime) -> datetime:
    if moment <= datetime.now(UTC):
        raise ValueError("It is already over")
    return moment


Change = Annotated[int, Field(ge=-HIGHEST, le=HIGHEST), AfterValidator(_not_zero)]
"""Negative takes credits back"""


class OwnerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Name
    """Who has the credits: an account, a company..."""
    person: Name | None = None
    """Who gets the first credits, only once. The owner itself when it is empty"""


class UseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: OwnerIn
    action: Action
    by: Name | None = None
    """Who is using it, for the session. Whose the owner is, when it is empty"""


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owner: Name


class CostIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cost_usd: Annotated[Decimal, Field(ge=0, le=1000)]


class PriceOut(BaseModel):
    price: int | None
    """What it cost in the end. Empty when nobody paid for it"""


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owners: Annotated[list[OwnerIn], Field(max_length=100)]


class GiftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Change
    given_by: Name


class GrantIn(BaseModel):
    """Credits that end on a date, such as the ones of a plan or the ones bought."""

    model_config = ConfigDict(extra="forbid")

    reference: Name
    """Chosen by the project. Repeating it gives nothing more"""
    kind: Action
    """What they are, for the project to say: `bonus`, `bought`..."""
    amount: Annotated[int, Field(ge=1, le=HIGHEST)]
    expires_at: Annotated[AwareDatetime, AfterValidator(_later)]
    given_by: Name


class RevokeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revoked_by: Name


class SpendingIn(BaseModel):
    """What the owner itself chose about its credits, and not the project."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
    """Off, everything stops when the allowance ends"""
    monthly_limit: Amount | None = None
    changed_by: Name


class GrantOut(BaseModel):
    reference: str
    kind: str
    amount: int
    left: int
    expires_at: datetime


class SessionOut(BaseModel):
    """Of one person"""

    allowance: int
    left: int
    resets_at: datetime | None
    """Empty when it only begins with the next use"""


class SpendingOut(BaseModel):
    enabled: bool = True
    monthly_limit: int | None = None
    used_this_month: int = 0


class PersonOut(BaseModel):
    person: str
    used: int
    """Of the allowance that is running"""


class OwnerOut(BaseModel):
    """What an owner can still use."""

    id: str
    person: str | None
    """Whose it is, when it is known"""
    credits: int
    """With the ones that end on a date, until then"""
    allowance: int
    allowance_left: int
    allowance_period: Period
    allowance_resets_at: datetime
    daily_limit: int | None
    used_today: int
    day_resets_at: datetime
    unlimited: bool
    prices: dict[str, int]
    currency: str | None = None
    """When each credit is a cent of it, and the price follows what a use cost"""
    own_rules: OwnerRules
    """Only what is different from everyone"""
    grants: list[GrantOut] = []
    """The credits that end on a date, from the first to end, which is used first"""
    session: SessionOut | None = None
    """Only when there is one in the rules, and one owner was asked for"""
    spending: SpendingOut = SpendingOut()


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    amount: int
    """Of the credits"""
    allowance: int
    """Of the allowance"""
    reason: Literal["welcome", "gift", "grant", "use", "refund"]
    action: str | None
    created_at: Moment
