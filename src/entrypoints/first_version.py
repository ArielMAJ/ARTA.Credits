"""
How EdgeSimPy.Orch used this service when it was only for EdgeSimPy. It is here so that the
two can be changed one at a time, and goes away when Orch only uses the others.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from src.exceptions.http_exceptions import AdminOnlyException, Refused
from src.schemas.credit_schema import Change, OwnerIn
from src.schemas.rules import Amount
from src.services.rules_service import RulesService
from src.utils.dependencies import Credits, CurrentProject

router = APIRouter()

REASONS = {"use": "run"}
TEXTS = {
    "NO_CREDITS": "You have no credits left. Each simulation uses one.",
    "ALREADY_CHARGED": "This simulation was already started",
}


@dataclass(frozen=True)
class Owner:
    id: str
    unlimited: bool
    """Admins don't use credits."""


def owner_dependency(
    id: int = Header(alias="X-OWNER-ID"),
    unlimited: bool = Header(False, alias="X-OWNER-UNLIMITED"),
) -> Owner:
    return Owner(str(id), unlimited)


def admin_dependency(owner: Annotated[Owner, Depends(owner_dependency)]) -> Owner:
    if not owner.unlimited:
        raise AdminOnlyException()
    return owner


CurrentOwner = Annotated[Owner, Depends(owner_dependency)]
Admin = Annotated[Owner, Depends(admin_dependency)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


class Gift(BaseModel):
    amount: Change


class Balances(BaseModel):
    owner_ids: Annotated[list[int], Field(max_length=100)]


class Settings(BaseModel):
    starting_credits: Amount


class Line(BaseModel):
    id: int
    amount: int
    reason: str
    created_at: datetime


async def _history(credits: Credits, owner: str, limit: int, offset: int) -> list[Line]:
    return [
        Line(
            id=entry.id,
            amount=entry.amount,
            reason=REASONS.get(entry.reason, entry.reason),
            created_at=entry.created_at,
        )
        for entry in await credits.history(owner, limit, offset)
    ]


@router.get("/me")
async def get_balance(credits: Credits, owner: CurrentOwner) -> dict:
    if owner.unlimited:
        return {"credits": None}
    return {"credits": (await credits.owner(OwnerIn(id=owner.id))).credits}


@router.get("/me/history")
async def get_history(
    credits: Credits, owner: CurrentOwner, limit: Limit = 20, offset: Offset = 0
) -> list[Line]:
    return await _history(credits, owner.id, limit, offset)


@router.post("/runs/{uuid}/charge", status_code=204)
async def charge_run(credits: Credits, owner: CurrentOwner, uuid: UUID) -> None:
    if owner.unlimited:
        return
    try:
        await credits.use(OwnerIn(id=owner.id), "run", str(uuid))
    except Refused as error:
        detail: dict = error.detail  # type: ignore[assignment]
        text = TEXTS.get(detail["code"], detail["message"])
        raise HTTPException(error.status_code, text) from None


@router.post("/runs/{uuid}/refund", status_code=204)
async def refund_run(credits: Credits, owner: CurrentOwner, uuid: UUID) -> None:
    await credits.refund(owner.id, str(uuid))


@router.post("/balances")
async def get_balances(credits: Credits, _: Admin, query: Balances) -> dict:
    owners = [OwnerIn(id=str(id)) for id in query.owner_ids]
    found = await credits.owners(owners)
    return {"balances": {owner.id: owner.credits for owner in found}}


@router.post("/accounts/{account_id}/gifts")
async def give(credits: Credits, admin: Admin, account_id: int, gift: Gift) -> dict:
    owner = str(account_id)
    await credits.owner(OwnerIn(id=owner))
    return {"credits": await credits.give(owner, gift.amount, admin.id)}


@router.get("/accounts/{account_id}/history")
async def get_history_of(
    credits: Credits, _: Admin, account_id: int, limit: Limit = 20, offset: Offset = 0
) -> list[Line]:
    return await _history(credits, str(account_id), limit, offset)


@router.get("/settings")
async def get_settings(project: CurrentProject, _: Admin) -> dict:
    rules = await RulesService.current(project)
    return {
        "starting_credits": rules.starting_credits,
        "default_starting_credits": project.rules.starting_credits,
    }


@router.put("/settings")
async def change_settings(project: CurrentProject, admin: Admin, new: Settings) -> dict:
    rules = await RulesService.current(project)
    changed = rules.model_copy(update=new.model_dump())
    await RulesService.change(project, changed, admin.id)
    return await get_settings(project, admin)
