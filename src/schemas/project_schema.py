from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.rules import Moment, Name

ProjectId = Annotated[str, Field(pattern=r"^[a-z0-9-]{1,40}$")]


class ByIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    by: Name
    """Who asked for it: an id, and never a name or an email"""


class ProjectIn(ByIn):
    id: ProjectId


class KeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_by: str
    created_at: Moment


class NewKeyOut(KeyOut):
    key: str
    """Only shown once"""


class ProjectOut(BaseModel):
    id: str
    in_settings: bool
    """Registered in `PROJECTS`. The keys that it has there can't be seen or taken here"""
    keys: list[KeyOut]
    owners: int
    used_today: int
    """Credits, of everyone together"""


class OwnerRow(BaseModel):
    id: str
    credits: int
    used: int
    """Credits, in the days that were asked"""
    last_used_at: Moment | None
    person: str | None
    """Whose it is. The same as `id` when it is an account, and empty when unknown"""


class DayOut(BaseModel):
    day: date
    action: str
    uses: int
    credits: int
    cost_usd: float


class OwnerDay(BaseModel):
    """Without what it cost the project, as this is for the owner to see"""

    day: date
    action: str
    uses: int
    credits: int


class UsageOut(BaseModel):
    days: list[DayOut]
    """Without what was given back. Only the ones with something"""
    without_cost: int
    """Uses whose cost the project didn't say"""
