from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi_async_sqlalchemy import db
from sqlalchemy import (
    Date,
    Function,
    String,
    bindparam,
    cast,
    func,
    or_,
    select,
    text,
    update,
)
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
from src.schemas.project_schema import DayOut, OwnerDay, OwnerRow, UsageOut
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
                func.max(EntryModel.belongs_to),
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

    async def write_cost(self, reference: str, cost_usd: Decimal) -> int | None:
        """
        What it really cost. When the price follows it, what was taken before is changed to
        that price, up to what the owner has: nobody ends owing.
        """
        owner = await db.session.scalar(
            select(EntryModel.owner).where(*self._of(reference)).limit(1)
        )
        if owner is None:
            return None
        await self._lock(owner)
        paid = await self._paid(owner, reference)
        if not paid:
            return None
        paid.cost_usd = cost_usd
        rules = await RulesService.current(self.project)
        if rules.metered:
            has = await self.owner(OwnerIn(id=owner))
            paid.price = rules.metered.price_of(cost_usd)
            if not has.unlimited:
                free = has.allowance_left + paid.allowance
                paid.allowance = min(paid.price, free)
                own = has.credits - paid.amount
                paid.amount = -min(paid.price - paid.allowance, own)
        await db.session.flush()
        return paid.price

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

    async def list_owners(
        self,
        search: str,
        days: int,
        limit: int,
        offset: int,
        people: list[str] | None = None,
    ) -> list[OwnerRow]:
        since = _saved(datetime.now(UTC) - timedelta(days=days))
        used = func.coalesce(
            func.sum(EntryModel.price).filter(EntryModel.created_at >= since), 0
        )
        last = func.max(EntryModel.created_at).filter(EntryModel.reason == "use")
        is_mine = EntryModel.project == self.project.id
        whose = func.max(EntryModel.belongs_to)
        query = select(
            EntryModel.owner, func.sum(EntryModel.amount), used, last, whose
        ).where(is_mine)
        if search or people:
            of_them = select(EntryModel.owner).where(
                is_mine, EntryModel.belongs_to.in_(people or [])
            )
            which = [EntryModel.owner.in_(people or []), EntryModel.owner.in_(of_them)]
            if search:
                which.append(EntryModel.owner.icontains(search, autoescape=True))
            query = query.where(or_(*which))
        rows = await db.session.execute(
            query.group_by(EntryModel.owner)
            .order_by(used.desc(), EntryModel.owner)
            .limit(limit)
            .offset(offset)
        )
        return [
            OwnerRow(
                id=owner,
                credits=credits,
                used=max(0, used),
                last_used_at=last,
                person=person,
            )
            for owner, credits, used, last, person in rows
        ]

    async def usage(self, days: int) -> UsageOut:
        since = _saved(datetime.now(UTC) - timedelta(days=days))
        # Of the day where it was used, as in the limits
        day = cast(self._day(), Date).label("day")
        is_use = EntryModel.reason == "use"
        uses = func.count().filter(is_use) - func.count().filter(~is_use)
        cost = func.coalesce(func.sum(EntryModel.cost_usd), 0)
        mine = [
            EntryModel.project == self.project.id,
            EntryModel.created_at >= since,
            EntryModel.reason.in_(["use", "refund"]),
        ]
        rows = await db.session.execute(
            select(day, EntryModel.action, uses, func.sum(EntryModel.price), cost)
            .where(*mine)
            .group_by(day, EntryModel.action)
            .order_by(day, EntryModel.action)
        )
        without = await db.session.scalar(
            select(func.count()).where(*mine, is_use, EntryModel.cost_usd.is_(None))
        )
        return UsageOut(
            days=[
                DayOut(
                    day=day,
                    action=action or "",
                    # Something of yesterday can be given back today
                    uses=max(0, uses),
                    credits=max(0, credits),
                    cost_usd=cost,
                )
                for day, action, uses, credits, cost in rows
            ],
            without_cost=without or 0,
        )

    async def usage_of(self, owner: str, month: str) -> list[OwnerDay]:
        day = cast(self._day(), Date).label("day")
        is_use = EntryModel.reason == "use"
        uses = func.count().filter(is_use) - func.count().filter(~is_use)
        rows = await db.session.execute(
            select(day, EntryModel.action, uses, func.sum(EntryModel.price))
            .where(
                EntryModel.project == self.project.id,
                EntryModel.owner == owner,
                EntryModel.reason.in_(["use", "refund"]),
                func.to_char(self._day(), "YYYY-MM") == month,
            )
            .group_by(day, EntryModel.action)
            .order_by(day, EntryModel.action)
        )
        return [
            OwnerDay(day=day, action=action or "", uses=uses, credits=credits)
            for day, action, uses, credits in rows
            if uses > 0 and credits > 0
        ]

    @staticmethod
    def _day() -> Function:
        """When a line was written, where the limits of the day are counted"""
        return func.timezone(
            Config.TIME_ZONE, func.timezone("UTC", EntryModel.created_at)
        )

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
        is_welcome = (
            EntryModel.project == self.project.id,
            EntryModel.reason == "welcome",
        )

        async def new_ones() -> list[OwnerIn]:
            known = await db.session.execute(
                select(EntryModel.owner, EntryModel.belongs_to).where(
                    *is_welcome, EntryModel.owner.in_([owner.id for owner in owners])
                )
            )
            welcomed = {owner: person for owner, person in known}
            for owner in owners:
                # Who looked at it first may not have said whose it is
                if owner.id in welcomed and owner.person not in (
                    None,
                    welcomed[owner.id],
                ):
                    await db.session.execute(
                        update(EntryModel)
                        .where(*is_welcome, EntryModel.owner == owner.id)
                        .values(belongs_to=owner.person)
                    )
            return [owner for owner in owners if owner.id not in welcomed]

        if not await new_ones():
            return
        await self._lock("", "welcome")
        for owner in await new_ones():
            person = owner.person or owner.id
            line = {"project": self.project.id, "owner": owner.id, "reason": "welcome"}
            now = datetime.utcnow()
            line["belongs_to"] = person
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
    id: str, sums: list, rules: Rules, own: OwnerRules, times: Times
) -> OwnerOut:
    credits, used_allowance, used_today, person = sums
    allowance = rules.allowance if own.allowance is None else own.allowance
    limit = rules.owner_daily_limit if own.daily_limit is None else own.daily_limit
    return OwnerOut(
        id=id,
        person=person,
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
        currency=rules.metered.currency if rules.metered else None,
        own_rules=own,
    )
