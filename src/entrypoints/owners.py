"""Who has credits. What each person can see or change here is up to the project."""

from typing import Annotated

from fastapi import APIRouter, Path, Query

from src.schemas.credit_schema import (
    EntryOut,
    GiftIn,
    GrantIn,
    OwnerIn,
    OwnerOut,
    PersonOut,
    RevokeIn,
    Search,
    SpendingIn,
)
from src.schemas.project_schema import OwnerDay, OwnerRow
from src.schemas.rules import Name, OwnerRules, OwnerRulesIn
from src.services.rules_service import RulesService
from src.utils.dependencies import Credits, CurrentProject, OwnerId

router = APIRouter()


@router.get("")
async def list_owners(
    credits: Credits,
    search: str = Query("", max_length=80, pattern=r"^[^\x00]*$"),
    days: int = Query(30, ge=1, le=366),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
    people: list[Name] = Query([], max_length=100),
) -> list[OwnerRow]:
    """
    The ones that used the most first. With `search`, also the ones of these `people`, as
    here nobody has a name.
    """
    return await credits.list_owners(search, days, limit, offset, people)


@router.post("/search")
async def find(credits: Credits, query: Search) -> list[OwnerOut]:
    """What many owners have. It is a POST as the list can be long."""
    return await credits.owners(query.owners)


@router.get("/{owner}")
async def get_owner(
    credits: Credits,
    owner: OwnerId,
    person: Name | None = Query(None),
    by: Name | None = Query(None),
) -> OwnerOut:
    """
    What it can use. The first time, it gets its first credits. The session is the one of
    `by`, who is looking.
    """
    return await credits.owner(OwnerIn(id=owner, person=person), by)


@router.get("/{owner}/people")
async def get_people(credits: Credits, owner: OwnerId) -> list[PersonOut]:
    """How much of the allowance that is running each person used, the most first."""
    return await credits.people(owner)


@router.get("/{owner}/history")
async def get_history(
    credits: Credits,
    owner: OwnerId,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
) -> list[EntryOut]:
    """Where the credits came from and went to, the newest first."""
    return await credits.history(owner, limit, offset)  # type: ignore[return-value]


@router.get("/{owner}/usage")
async def get_usage(
    credits: Credits,
    owner: OwnerId,
    month: str = Query(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$"),
) -> list[OwnerDay]:
    """What it used each day of a month (`2026-12`), in the time zone of the limits."""
    return await credits.usage_of(owner, month)


@router.post("/{owner}/gifts", status_code=204)
async def give(credits: Credits, owner: OwnerId, gift: GiftIn) -> None:
    """Gives credits or, with a negative amount, takes them back."""
    await credits.give(owner, gift.amount, gift.given_by)


@router.post("/{owner}/grants", status_code=204)
async def grant(credits: Credits, owner: OwnerId, new: GrantIn) -> None:
    """Gives credits that end on a date. Can be repeated with the same reference."""
    await credits.grant(owner, new)


@router.post("/{owner}/grants/{reference}/revoke", status_code=204)
async def revoke(
    credits: Credits,
    owner: OwnerId,
    reference: Annotated[Name, Path()],
    of: RevokeIn,
) -> None:
    """Takes back what is left of them. Can be repeated."""
    await credits.revoke(owner, reference, of.revoked_by)


@router.put("/{owner}/spending", status_code=204)
async def change_spending(
    project: CurrentProject, owner: OwnerId, new: SpendingIn
) -> None:
    """If its credits are used when the allowance ends, and how many in a month."""
    await RulesService.change_spending(project, owner, new)


@router.put("/{owner}/rules", status_code=204)
async def change_rules(
    project: CurrentProject, owner: OwnerId, new: OwnerRulesIn
) -> None:
    """
    What is different for this owner. Replaces all that was there, but the
    `session_allowance` of who doesn't say it.
    """
    rules = OwnerRules(**new.model_dump(exclude={"changed_by"}))
    if "session_allowance" not in new.model_fields_set:
        now = (await RulesService.of_owners(project, [owner])).get(owner, rules)
        rules = rules.model_copy(update={"session_allowance": now.session_allowance})
    await RulesService.change_owner(project, owner, rules, new.changed_by)
