"""How a project gives and charges credits."""

from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_serializer,
    model_serializer,
)

HIGHEST = 1_000_000
Amount = Annotated[int, Field(ge=0, le=HIGHEST)]
Action = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
Name = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]
"""Of an owner or a person: an id that doesn't change, and never a name or an email"""


def _in_utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


Period = Literal["day", "week", "month"]
Moment = Annotated[datetime, AfterValidator(_in_utc)]
"""The database has them in UTC and without saying so. Who reads the answer has to know"""


class Metered(BaseModel):
    """
    The price follows what each use really cost the project. A credit is then a cent of
    this currency, and the price of the action is only what is taken before doing it.
    """

    model_config = ConfigDict(extra="forbid")

    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    rate: Annotated[Decimal, Field(gt=0, le=10_000)]
    """How much one dollar is, as the costs are in dollars"""
    times: Annotated[Decimal, Field(ge=1, le=1_000)] = Decimal(1)
    """How many times what it cost"""
    minimum: Amount = 0
    """Added to all of them"""
    step: Annotated[int, Field(ge=1, le=1_000)] = 1
    """Rounded up to a multiple of this"""
    most: Annotated[int, Field(ge=1, le=HIGHEST)] = HIGHEST
    """No use costs more than this"""

    @field_serializer("rate", "times")
    def _as_number(self, value: Decimal) -> float:
        return float(value)

    def price_of(self, cost_usd: Decimal) -> int:
        cents = self.minimum + cost_usd * 100 * self.rate * self.times
        steps = (cents / self.step).to_integral_value(ROUND_CEILING)
        return min(int(steps) * self.step, self.most)


class WithSession(BaseModel):
    """
    Only says `session_allowance` when there is one, as the projects that came before it
    refuse what they don't know.
    """

    session_allowance: Amount | None = None
    """
    The most of the allowance that one person of the owner uses in some hours in a row, so
    that nobody spends alone what is of everyone. The credits come after it
    """

    @model_serializer(mode="wrap")
    def _without_the_empty(self, dump: SerializerFunctionWrapHandler) -> dict[str, Any]:
        values = dump(self)
        if values.get("session_allowance") is None:
            values.pop("session_allowance", None)
        return values


class Rules(WithSession):
    """What is the same for everyone in the project."""

    model_config = ConfigDict(extra="forbid")

    starting_credits: Amount = 0
    """To try it. Once for each person, also when the person has many owners"""
    allowance: Amount = 0
    """What everyone can use for free, again and again. It is used before the credits"""
    allowance_period: Period = "day"
    """A week begins on Monday"""
    owner_daily_limit: Amount | None = None
    """The most that one owner uses in a day, whatever it has. Only without sessions"""
    project_daily_limit: Amount | None = None
    """The same for the whole project, to protect what it pays"""
    prices: Annotated[
        dict[Action, Annotated[int, Field(ge=0, le=10_000)]], Field(max_length=50)
    ] = {}
    """What each action costs. One credit when it isn't here"""
    metered: Metered | None = None

    def price_of(self, action: str) -> int:
        """What is taken before doing it."""
        return self.prices.get(action, self.metered.minimum if self.metered else 1)


class RulesIn(Rules):
    changed_by: Name


class RulesOut(Rules):
    defaults: Rules
    """From the settings of this service. Used until someone changes them"""
    used_today: int
    """Credits, of the whole project"""


class OwnerRules(WithSession):
    """What is different for one owner, as with a plan. Empty for the one of everyone."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    allowance: Amount | None = None
    daily_limit: Amount | None = None
    unlimited: bool = False
    """It is only counted"""


class OwnerRulesIn(OwnerRules):
    changed_by: Name
