"""What only admins can do."""

from fastapi import APIRouter, Query

from src.schemas.credit_schema import (
    Balance,
    BalancesOut,
    BalancesQuery,
    CreditOut,
    Gift,
    SettingsChange,
    SettingsOut,
)
from src.services.credit_service import CreditService
from src.services.settings_service import SettingsService
from src.utils.dependencies import Admin

router = APIRouter()


@router.post("/balances", response_model=BalancesOut)
async def get_balances(_: Admin, query: BalancesQuery):
    """What many accounts have. It is a POST as the list can be long."""
    return BalancesOut(balances=await CreditService.balances(query.owner_ids))


@router.post("/accounts/{account_id}/gifts", response_model=Balance)
async def give(admin: Admin, account_id: int, gift: Gift):
    """Gives credits or, with a negative amount, takes them back."""
    return Balance(credits=await CreditService.give(admin.id, account_id, gift.amount))


@router.get("/accounts/{account_id}/history", response_model=list[CreditOut])
async def get_history_of(
    _: Admin,
    account_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await CreditService.history(account_id, limit, offset)


@router.get("/settings", response_model=SettingsOut)
async def get_settings(_: Admin):
    return await SettingsService.current()


@router.put("/settings", response_model=SettingsOut)
async def change_settings(admin: Admin, settings: SettingsChange):
    """Applies to accounts that are new to this service from now on."""
    await SettingsService.change(admin.id, settings.starting_credits)
    return await SettingsService.current()
