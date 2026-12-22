from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

HIGHEST = 1_000_000


def _not_zero(amount: int) -> int:
    if amount == 0:
        raise ValueError("Zero changes nothing")
    return amount


class Gift(BaseModel):
    amount: Annotated[int, Field(ge=-HIGHEST, le=HIGHEST), AfterValidator(_not_zero)]
    """Negative takes credits back"""


class Balance(BaseModel):
    credits: int | None
    """Empty for admins, who don't use them."""


class BalancesQuery(BaseModel):
    owner_ids: Annotated[list[int], Field(max_length=100)]


class BalancesOut(BaseModel):
    balances: dict[int, int]


class CreditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    amount: int
    reason: Literal["welcome", "gift", "run", "refund"]
    created_at: datetime


class SettingsChange(BaseModel):
    starting_credits: Annotated[int, Field(ge=0, le=HIGHEST)]


class SettingsOut(BaseModel):
    starting_credits: int
    default_starting_credits: int
    """From the environment. Used until an admin changes it."""
