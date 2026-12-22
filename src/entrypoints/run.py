from uuid import UUID

from fastapi import APIRouter

from src.services.credit_service import CreditService
from src.utils.dependencies import CurrentOwner

router = APIRouter()


@router.post("/{uuid}/charge", status_code=204)
async def charge_run(owner: CurrentOwner, uuid: UUID) -> None:
    """
    Takes what a run costs. Call before starting it. Fails with 402 without credits,
    and with 409 if the run was already paid.
    """
    if not owner.unlimited:
        await CreditService.charge(owner.id, uuid)


@router.post("/{uuid}/refund", status_code=204)
async def refund_run(owner: CurrentOwner, uuid: UUID) -> None:
    """Gives back what a run cost, when it didn't start. Can be repeated."""
    await CreditService.refund(owner.id, uuid)
