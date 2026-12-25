from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from fastapi_async_sqlalchemy import db
from sqlalchemy import String, bindparam, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError

from src.config.env import Config
from src.config.projects import Project
from src.database.models.credit_model import EntryModel
from src.exceptions.http_exceptions import (
    AlreadyChargedException,
    CreditsBelowZeroException,
    DailyLimitException,
    NotEnoughCreditsException,
    TooBusyException,
)
from src.schemas.credit_schema import OwnerIn, OwnerOut
from src.schemas.rules import OwnerRules, Rules
from src.services.rules_service import RulesService


@dataclass(frozen=True)
class Times:
    """Where the day and the allowance began, and when they begin again."""

    day: datetime
    next_day: datetime
    period: datetime
    next_period: datetime


class CreditService:
    """
    Changes to the same owner are made one at a time: each one holds a lock until its
    line is saved. Without it, a thousand uses at once would all see the same credits
    and all be paid with them.
    """

    def __init__(self, project: Project):
        self.project = project

    async def owners(self, owners: list[OwnerIn]) -> list[OwnerOut]:
        """What each one can use. New ones get their first credits here."""
        if not owners:
            return []
        rules = await RulesService.current(self.project)
        await self._welcome(owners, rules.starting_credits)
        ids = [owner.id for owner in owners]
        own = await RulesService.of_owners(self.project, ids)
        times = await self._times(rules)
        rows = await db.session.execute(
            select(
                EntryModel.owner,
                func.sum(EntryModel.amount),
                func.coalesce(
                    func.sum(EntryModel.allowance).filter(
                        EntryModel.created_at >= _saved(times.period)
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(EntryModel.price).filter(
                        EntryModel.created_at >= _saved(times.day)
                    ),
                    0,
                ),
            )
            .where(EntryModel.project == self.project.id, EntryModel.owner.in_(ids))
            .group_by(EntryModel.owner)
        )
        sums = {owner: used for owner, *used in rows}
        return [
            _describe(id, sums[id], rules, own.get(id, OwnerRules()), times)
            for id in dict.fromkeys(ids)
        ]

    async def owner(self, owner: OwnerIn) -> OwnerOut:
        return (await self.owners([owner]))[0]

    async def use(self, owner: OwnerIn, action: str, reference: str) -> OwnerOut:
        """
        Pays for an action, first with the allowance. Can be repeated with the same
        reference only after it was given back.
        """
        await self._lock(owner.id)
        if await self._paid(owner.id, reference):
            raise AlreadyChargedException()
        rules = await RulesService.current(self.project)
        has = await self.owner(owner)
        price = rules.price_of(action)
        await self._check_limits(rules, has, price)
        from_allowance = from_credits = 0
        if not has.unlimited:
            from_allowance = min(price, has.allowance_left)
            from_credits = price - from_allowance
        if from_credits > has.credits:
            can_wait = price <= has.allowance
            raise NotEnoughCreditsException(
                price, has.allowance_resets_at if can_wait else None
            )
        await EntryModel.new(
            project=self.project.id,
            owner=owner.id,
            amount=-from_credits,
            allowance=from_allowance,
            price=price,
            reason="use",
            action=action,
            reference=reference,
        )
        return has.model_copy(
            update={
                "credits": has.credits - from_credits,
                "allowance_left": has.allowance_left - from_allowance,
                "used_today": has.used_today + price,
            }
        )

    async def refund(self, owner: str, reference: str) -> None:
        """Gives back what a use cost. Repeating it does nothing."""
        await self._lock(owner)
        paid = await self._paid(owner, reference)
        if paid:
            await EntryModel.new(
                project=self.project.id,
                owner=owner,
                amount=-paid.amount,
                allowance=-paid.allowance,
                price=-paid.price,
                reason="refund",
                action=paid.action,
                reference=reference,
            )

    async def write_cost(self, reference: str, cost_usd: Decimal) -> None:
        """What it really cost, to choose the prices. It changes no credits."""
        last = (
            select(func.max(EntryModel.id))
            .where(*self._of(reference), EntryModel.reason == "use")
            .scalar_subquery()
        )
        await db.session.execute(
            update(EntryModel).where(EntryModel.id == last).values(cost_usd=cost_usd)
        )

    async def give(self, owner: str, amount: int, given_by: str) -> int:
        """Returns what it has afterwards."""
        await self._lock(owner)
        # Without the first credits, as here it isn't known whose the owner is
        credits = await self._credits(owner) + amount
        if credits < 0:
            raise CreditsBelowZeroException()
        await EntryModel.new(
            project=self.project.id,
            owner=owner,
            amount=amount,
            reason="gift",
            given_by=given_by,
        )
        return credits

    async def history(self, owner: str, limit: int, offset: int) -> list[EntryModel]:
        """The newest first."""
        result = await db.session.scalars(
            select(EntryModel)
            .where(EntryModel.project == self.project.id, EntryModel.owner == owner)
            .order_by(EntryModel.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def used_today(self, rules: Rules) -> int:
        """By everyone in the project."""
        times = await self._times(rules)
        used = await db.session.scalar(
            select(func.coalesce(func.sum(EntryModel.price), 0)).where(
                EntryModel.project == self.project.id,
                EntryModel.created_at >= _saved(times.day),
            )
        )
        return max(0, used or 0)

    async def _check_limits(self, rules: Rules, has: OwnerOut, price: int) -> None:
        limit = has.daily_limit
        if not has.unlimited and limit is not None and has.used_today + price > limit:
            raise DailyLimitException("OWNER_DAILY_LIMIT", has.day_resets_at)
        if rules.project_daily_limit is None:
            return
        # Always after the lock of the owner, so two requests can't wait for each other
        await self._lock("", "project")
        if await self.used_today(rules) + price > rules.project_daily_limit:
            raise DailyLimitException("PROJECT_DAILY_LIMIT", has.day_resets_at)

    def _of(self, reference: str) -> tuple:
        return EntryModel.project == self.project.id, EntryModel.reference == reference

    async def _paid(self, owner: str, reference: str) -> EntryModel | None:
        """The use with this reference, unless it was given back."""
        last = await db.session.scalar(
            select(EntryModel)
            .where(*self._of(reference), EntryModel.owner == owner)
            .order_by(EntryModel.id.desc())
            .limit(1)
        )
        return last if last and last.reason == "use" else None

    async def _credits(self, owner: str) -> int:
        credits = await db.session.scalar(
            select(func.coalesce(func.sum(EntryModel.amount), 0)).where(
                EntryModel.project == self.project.id, EntryModel.owner == owner
            )
        )
        return credits or 0

    async def _welcome(self, owners: list[OwnerIn], credits: int) -> None:
        async def new_ones() -> list[OwnerIn]:
            known = await db.session.scalars(
                select(EntryModel.owner).where(
                    EntryModel.project == self.project.id,
                    EntryModel.owner.in_([owner.id for owner in owners]),
                    EntryModel.reason == "welcome",
                )
            )
            welcomed = set(known.all())
            return [owner for owner in owners if owner.id not in welcomed]

        if not await new_ones():
            return
        await self._lock("", "welcome")
        for owner in await new_ones():
            person = owner.person or owner.id
            line = {"project": self.project.id, "owner": owner.id, "reason": "welcome"}
            now = datetime.utcnow()
            line |= {"allowance": 0, "price": 0, "created_at": now, "updated_at": now}
            # The second one is for who already had them with another owner
            for more in (
                {"amount": credits, "person": person},
                {"amount": 0, "person": None},
            ):
                await db.session.execute(
                    insert(EntryModel).values(**line, **more).on_conflict_do_nothing()
                )

    @staticmethod
    async def _times(rules: Rules) -> Times:
        # In the database, which knows the time zones and has only one clock
        row = await db.session.execute(
            text("""
                SELECT day,
                       (day AT TIME ZONE :zone + interval '1 day') AT TIME ZONE :zone,
                       period,
                       (period AT TIME ZONE :zone + CASE :unit
                           WHEN 'month' THEN interval '1 month' ELSE interval '1 day'
                       END) AT TIME ZONE :zone
                FROM (SELECT date_trunc('day', now(), :zone) AS day,
                             date_trunc(:unit, now(), :zone) AS period) AS began
            """).bindparams(
                bindparam("zone", Config.TIME_ZONE, String),
                bindparam("unit", rules.allowance_period, String),
            )
        )
        return Times(*row.one())

    async def _lock(self, owner: str, kind: str = "owner") -> None:
        """Waits for its turn. The lock ends with the transaction."""
        try:
            await db.session.execute(text("SET LOCAL lock_timeout = '5s'"))
            await db.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"),
                {"name": f"{kind}:{self.project.id}:{owner}"},
            )
        except DBAPIError as error:
            raise TooBusyException() from error


def _saved(moment: datetime) -> datetime:
    """As it is in the tables, which have UTC without saying it"""
    return moment.astimezone(UTC).replace(tzinfo=None)


def _describe(
    id: str, sums: list[int], rules: Rules, own: OwnerRules, times: Times
) -> OwnerOut:
    credits, used_allowance, used_today = sums
    allowance = rules.allowance if own.allowance is None else own.allowance
    limit = rules.owner_daily_limit if own.daily_limit is None else own.daily_limit
    return OwnerOut(
        id=id,
        credits=credits,
        allowance=allowance,
        # Something of yesterday can be given back today
        allowance_left=max(0, allowance - max(0, used_allowance)),
        allowance_period=rules.allowance_period,
        allowance_resets_at=times.next_period,
        daily_limit=limit,
        used_today=max(0, used_today),
        day_resets_at=times.next_day,
        unlimited=own.unlimited,
        prices=rules.prices,
        own_rules=own,
    )
