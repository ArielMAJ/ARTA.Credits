"""What an account can see and do with its own credits."""

from fastapi import APIRouter, Query

from src.schemas.credit_schema import Balance, CreditOut
from src.services.credit_service import CreditService
from src.utils.dependencies import CurrentOwner

router = APIRouter()


@router.get("", response_model=Balance)
async def get_balance(owner: CurrentOwner):
    """What is left. The first time, the account gets its first credits."""
    if owner.unlimited:
        return Balance(credits=None)
    return Balance(credits=await CreditService.balance(owner.id))


@router.get("/history", response_model=list[CreditOut])
async def get_history(
    owner: CurrentOwner,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Where the credits came from and went to, the newest first."""
    return await CreditService.history(owner.id, limit, offset)
