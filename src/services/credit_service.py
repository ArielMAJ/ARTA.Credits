from datetime import datetime
from uuid import UUID

from fastapi_async_sqlalchemy import db
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError

from src.database.models.credit_model import CreditModel
from src.exceptions.http_exceptions import (
    AlreadyChargedException,
    CreditsBelowZeroException,
    NotEnoughCreditsException,
    TooBusyException,
)
from src.services.settings_service import SettingsService

COST_OF_A_RUN = 1


class CreditService:
    """
    Changes to the same account are made one at a time: each one holds a lock until its
    line is saved. Without it, a thousand runs at once would all see the same credits
    and all be paid with them.
    """

    @classmethod
    async def balances(cls, owner_ids: list[int]) -> dict[int, int]:
        """What each account has. New ones get their first credits here."""
        if not owner_ids:
            return {}
        await cls._welcome(owner_ids)
        result = await db.session.execute(
            select(CreditModel.owner_id, func.sum(CreditModel.amount))
            .where(CreditModel.owner_id.in_(owner_ids))
            .group_by(CreditModel.owner_id)
        )
        return dict(result.tuples().all())

    @classmethod
    async def balance(cls, owner_id: int) -> int:
        return (await cls.balances([owner_id]))[owner_id]

    @classmethod
    async def charge(cls, owner_id: int, run_uuid: UUID) -> None:
        """Can be repeated for a run only after what it cost was given back."""
        await cls._lock(owner_id)
        if await cls._cost(owner_id, run_uuid) > 0:
            raise AlreadyChargedException()
        if await cls.balance(owner_id) < COST_OF_A_RUN:
            raise NotEnoughCreditsException()
        await CreditModel.new(
            owner_id=owner_id, amount=-COST_OF_A_RUN, reason="run", run_uuid=run_uuid
        )

    @classmethod
    async def refund(cls, owner_id: int, run_uuid: UUID) -> None:
        """Gives back what a run cost. Repeating it does nothing."""
        await cls._lock(owner_id)
        cost = await cls._cost(owner_id, run_uuid)
        if cost > 0:
            await CreditModel.new(
                owner_id=owner_id, amount=cost, reason="refund", run_uuid=run_uuid
            )

    @classmethod
    async def give(cls, admin_id: int, owner_id: int, amount: int) -> int:
        """Returns what the account has afterwards."""
        await cls._lock(owner_id)
        balance = await cls.balance(owner_id) + amount
        if balance < 0:
            raise CreditsBelowZeroException()
        await CreditModel.new(
            owner_id=owner_id, amount=amount, reason="gift", given_by=admin_id
        )
        return balance

    @staticmethod
    async def history(owner_id: int, limit: int, offset: int) -> list[CreditModel]:
        """The newest first."""
        result = await db.session.execute(
            select(CreditModel)
            .where(CreditModel.owner_id == owner_id)
            .order_by(CreditModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    @staticmethod
    async def _cost(owner_id: int, run_uuid: UUID) -> int:
        """What a run cost and wasn't given back."""
        result = await db.session.execute(
            select(func.coalesce(func.sum(CreditModel.amount), 0)).where(
                CreditModel.owner_id == owner_id, CreditModel.run_uuid == run_uuid
            )
        )
        return -result.scalar_one()

    @staticmethod
    async def _welcome(owner_ids: list[int]) -> None:
        result = await db.session.execute(
            select(CreditModel.owner_id).where(
                CreditModel.owner_id.in_(owner_ids), CreditModel.reason == "welcome"
            )
        )
        new = set(owner_ids) - set(result.scalars().all())
        if not new:
            return
        now = datetime.utcnow()
        amount = (await SettingsService.current()).starting_credits
        await db.session.execute(
            insert(CreditModel)
            .values(
                [
                    {
                        "owner_id": owner_id,
                        "amount": amount,
                        "reason": "welcome",
                        "created_at": now,
                        "updated_at": now,
                    }
                    # Always in the same order, so two requests can't wait for each other
                    for owner_id in sorted(new)
                ]
            )
            .on_conflict_do_nothing()
        )

    @staticmethod
    async def _lock(owner_id: int) -> None:
        """Waits for its turn. The lock ends with the transaction."""
        try:
            await db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
            await db.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                {"name": f"credits:{owner_id}"},
            )
        except DBAPIError as error:
            raise TooBusyException() from error
