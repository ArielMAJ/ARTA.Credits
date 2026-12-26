from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from src.schemas.rules import HIGHEST, Action, Moment, Name, OwnerRules


def _not_zero(amount: int) -> int:
    if amount == 0:
        raise ValueError("Zero changes nothing")
    return amount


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


class OwnerOut(BaseModel):
    """What an owner can still use."""

    id: str
    person: str | None
    """Whose it is, when it is known"""
    credits: int
    allowance: int
    allowance_left: int
    allowance_period: Literal["day", "month"]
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


class EntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    amount: int
    """Of the credits"""
    allowance: int
    """Of the allowance"""
    reason: Literal["welcome", "gift", "use", "refund"]
    action: str | None
    created_at: Moment
