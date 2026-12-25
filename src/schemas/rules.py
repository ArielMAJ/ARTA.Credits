"""How a project gives and charges credits."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

HIGHEST = 1_000_000
Amount = Annotated[int, Field(ge=0, le=HIGHEST)]
Action = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
Name = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]
"""Of an owner or a person: an id that doesn't change, and never a name or an email"""



def _in_utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


Moment = Annotated[datetime, AfterValidator(_in_utc)]
"""The database has them in UTC and without saying so. Who reads the answer has to know"""


class Rules(BaseModel):
    """What is the same for everyone in the project."""

    model_config = ConfigDict(extra="forbid")

    starting_credits: Amount = 0
    """To try it. Once for each person, also when the person has many owners"""
    allowance: Amount = 0
    """What everyone can use for free, again and again. It is used before the credits"""
    allowance_period: Literal["day", "month"] = "day"
    owner_daily_limit: Amount | None = None
    """The most that one owner uses in a day, whatever it has"""
    project_daily_limit: Amount | None = None
    """The same for the whole project, to protect what it pays"""
    prices: Annotated[
        dict[Action, Annotated[int, Field(ge=0, le=10_000)]], Field(max_length=50)
    ] = {}
    """What each action costs. One credit when it isn't here"""

    def price_of(self, action: str) -> int:
        return self.prices.get(action, 1)


class RulesIn(Rules):
    changed_by: Name


class RulesOut(Rules):
    defaults: Rules
    """From the settings of this service. Used until someone changes them"""
    used_today: int
    """Credits, of the whole project"""


class OwnerRules(BaseModel):
    """What is different for one owner, as with a plan. Empty for the one of everyone."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    allowance: Amount | None = None
    daily_limit: Amount | None = None
    unlimited: bool = False
    """It is only counted"""


class OwnerRulesIn(OwnerRules):
    changed_by: Name
