"""Paying for something, and giving it back."""

from typing import Annotated

from fastapi import APIRouter, Path

from src.schemas.credit_schema import CostIn, OwnerOut, PriceOut, RefundIn, UseIn
from src.schemas.rules import Name
from src.utils.dependencies import Credits

router = APIRouter()

Reference = Annotated[Name, Path()]
"""Chosen by the project, and different for each use"""


@router.post("/{reference}")
async def use(credits: Credits, reference: Reference, new: UseIn) -> OwnerOut:
    """
    Takes what the action costs. Call before doing it. Fails with 402 without credits, 429
    when a limit of the day was reached, and 409 if this was already charged.
    """
    return await credits.use(new.owner, new.action, reference, new.by)


@router.post("/{reference}/refund", status_code=204)
async def refund(credits: Credits, reference: Reference, of: RefundIn) -> None:
    """Gives back what it cost, when it didn't work. Can be repeated."""
    await credits.refund(of.owner, reference)


@router.put("/{reference}/cost")
async def write_cost(credits: Credits, reference: Reference, cost: CostIn) -> PriceOut:
    """
    What the project paid for it. With `metered` in the rules, the price becomes the one of
    this cost. Otherwise it is only to compare with the prices.
    """
    return PriceOut(price=await credits.write_cost(reference, cost.cost_usd))
