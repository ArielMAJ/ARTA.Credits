"""What a plan needs: a week for all, a session for each one, and credits that end."""

import asyncio
import random
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import NullPool, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.config.env import Config
from tests.e2e.entrypoints.test_credits import (
    AT_ONCE,
    METERED,
    Shop,
    codes,
    move_to_the_past,
)

pytestmark = pytest.mark.anyio


class Plans(Shop):
    async def use(self, by=None, reference=None, action="photo", owner="ana"):
        body = {"owner": {"id": owner}, "action": action}
        if by:
            body["by"] = by
        return await self.ask("POST", f"/uses/{reference or uuid4()}", **body)

    async def of(self, by):
        return (await self.ask("GET", f"/owners/ana?by={by}")).json()

    async def grant(self, reference, amount, days=30, kind="bonus", owner="ana"):
        return await self.ask(
            "POST",
            f"/owners/{owner}/grants",
            reference=reference,
            kind=kind,
            amount=amount,
            expires_at=(datetime.now(UTC) + timedelta(days=days)).isoformat(),
            given_by="billing",
        )

    async def revoke(self, reference):
        path = f"/owners/ana/grants/{reference}/revoke"
        return await self.ask("POST", path, revoked_by="billing")

    async def spending(self, enabled, limit=None):
        return await self.ask(
            "PUT",
            "/owners/ana/spending",
            enabled=enabled,
            monthly_limit=limit,
            changed_by="ana",
        )

    async def cost(self, reference, cents):
        """With METERED: the price is 5 more than 55 times each dollar cent"""
        return await self.ask("PUT", f"/uses/{reference}/cost", cost_usd=cents / 100)

    async def left(self):
        return {
            grant["reference"]: grant["left"] for grant in (await self.has())["grants"]
        }

    async def sql(self, query, **values):
        engine = create_async_engine(Config.DATABASE.DB_URL, poolclass=NullPool)
        async with engine.begin() as connection:
            await connection.execute(text(query), {"project": self.id, **values})
        await engine.dispose()

    async def end(self, reference):
        await self.sql(
            "UPDATE grants SET expires_at = now() AT TIME ZONE 'UTC' - interval '1 s'"
            " WHERE project = :project AND reference = :reference",
            reference=reference,
        )

    async def later(self, hours):
        await self.sql(
            "UPDATE entries SET created_at = created_at - make_interval(hours => :n),"
            " session_at = session_at - make_interval(hours => :n)"
            " WHERE project = :project",
            n=hours,
        )


@pytest.fixture
def plans(client, monkeypatch):
    return lambda **rules: Plans(client, monkeypatch, **rules)


async def test_the_week_begins_on_monday(plans):
    has = await plans(allowance=5, allowance_period="week").has()
    ends = datetime.fromisoformat(has["allowance_resets_at"])
    ends = ends.astimezone(ZoneInfo(Config.TIME_ZONE))
    assert (ends.weekday(), ends.hour, ends.minute) == (0, 0, 0)
    assert timedelta(0) < ends - datetime.now(UTC) <= timedelta(days=7)


async def test_nobody_uses_alone_what_is_of_all(plans):
    one = plans(allowance=10, allowance_period="week", session_allowance=4)
    assert (await one.of("bia"))["session"] == {
        "allowance": 4,
        "left": 4,
        "resets_at": None,
    }
    responses = await asyncio.gather(*(one.use("bia") for _ in range(50)))
    assert codes(responses) == {"OK": 4, "NO_CREDITS": 46}
    refused = (await one.use("bia")).json()["detail"]
    session = (await one.of("bia"))["session"]
    assert refused["limit"] == "session"
    assert datetime.fromisoformat(refused["resets_at"]) == datetime.fromisoformat(
        session["resets_at"]
    )
    # The others still have theirs, until the week ends for all
    assert codes([await one.use("leo") for _ in range(4)]) == {"OK": 4}
    assert codes([await one.use("eva") for _ in range(3)]) == {
        "OK": 2,
        "NO_CREDITS": 1,
    }
    refused = (await one.use("eva")).json()["detail"]
    assert refused["limit"] == "allowance"
    people = (await one.ask("GET", "/owners/ana/people")).json()
    assert people == [
        {"person": "bia", "used": 4},
        {"person": "leo", "used": 4},
        {"person": "eva", "used": 2},
    ]


async def test_a_session_lasts_five_hours_from_its_first_use(plans):
    one = plans(allowance=100, allowance_period="month", session_allowance=2)
    await one.use("bia")
    await one.later(4)
    await one.use("bia", "late")
    await one.ask("POST", "/uses/late/refund", owner="ana")
    assert (await one.of("bia"))["session"]["left"] == 1
    await one.use("bia", "late")
    has = await one.of("bia")
    # The second use doesn't make it longer
    left = datetime.fromisoformat(has["session"]["resets_at"]) - datetime.now(UTC)
    assert timedelta(minutes=59) < left <= timedelta(hours=1)
    assert (await one.use("bia")).status_code == 402
    await one.later(1)
    assert (await one.of("bia"))["session"]["left"] == 2
    assert (await one.use("bia")).is_success
    # What is given back goes to the session where it was used
    await one.ask("POST", "/uses/late/refund", owner="ana")
    assert (await one.of("bia"))["session"]["left"] == 1


async def test_credits_go_on_when_the_session_ends(plans):
    one = plans(
        starting_credits=2, allowance=10, allowance_period="week", session_allowance=1
    )
    assert codes([await one.use("bia") for _ in range(4)]) == {
        "OK": 3,
        "NO_CREDITS": 1,
    }
    has = await one.of("bia")
    assert (has["allowance_left"], has["credits"]) == (9, 0)


async def test_an_action_too_big_for_a_session_does_not_say_to_wait(plans):
    one = plans(allowance=10, session_allowance=1, prices={"photo": 3})
    refused = (await one.use("bia")).json()["detail"]
    assert (refused["limit"], refused["resets_at"]) == ("session", None)


async def test_the_session_of_one_owner(plans):
    one = plans(allowance=10, session_allowance=1)
    path = "/owners/ana/rules"
    await one.ask("PUT", path, session_allowance=3, changed_by="admin")
    assert (await one.of("bia"))["session"]["allowance"] == 3
    # Who doesn't know it doesn't take it out
    await one.ask("PUT", path, allowance=20, changed_by="admin")
    assert (await one.has())["own_rules"]["session_allowance"] == 3
    await one.ask("PUT", path, session_allowance=None, changed_by="admin")
    assert "session_allowance" not in (await one.has())["own_rules"]
    assert (await one.of("bia"))["session"]["allowance"] == 1


async def test_who_does_not_know_the_session_does_not_see_or_change_it(plans):
    one = plans(allowance=10)
    assert "session_allowance" not in (await one.ask("GET", "/rules")).json()
    assert (await one.has())["session"] is None
    new = {"allowance": 10, "changed_by": "ana"}
    await one.ask("PUT", "/rules", **new, session_allowance=4)
    assert (await one.ask("PUT", "/rules", **new)).json()["session_allowance"] == 4
    off = await one.ask("PUT", "/rules", **new, session_allowance=None)
    assert "session_allowance" not in off.json()


async def test_what_ends_first_is_used_first(plans):
    one = plans(starting_credits=5)
    await one.has()
    await one.grant("bought", 4, days=365, kind="bought")
    await one.grant("bonus", 2)
    has = await one.has()
    assert has["credits"] == 11
    assert [(g["reference"], g["kind"]) for g in has["grants"]] == [
        ("bonus", "bonus"),
        ("bought", "bought"),
    ]
    for _ in range(3):
        await one.use()
    assert await one.left() == {"bonus": 0, "bought": 3}
    await one.end("bought")
    # Only what nobody used is lost
    has = await one.has()
    assert (has["credits"], has["grants"][0]["left"]) == (5, 0)
    rows = (await one.ask("GET", "/owners")).json()
    assert [row["credits"] for row in rows] == [5]
    assert codes([await one.use() for _ in range(6)]) == {"OK": 5, "NO_CREDITS": 1}


async def test_a_grant_is_given_once(plans):
    one = plans()
    await asyncio.gather(*(one.grant("payment-1", 5) for _ in range(50)))
    assert (await one.has())["credits"] == 5
    # The same reference is another one for someone else
    await one.grant("payment-1", 3, owner="bia")
    assert (await one.has("bia"))["credits"] == 3


async def test_canceling_zeroes_only_that_one(plans):
    one = plans()
    await one.grant("bonus", 5)
    await one.grant("bought", 7, days=365, kind="bought")
    await one.use(reference="a")
    for _ in range(2):
        assert (await one.revoke("bonus")).status_code == 204
    assert (await one.has())["credits"] == 7
    # What it had paid doesn't come back as other credits
    await one.ask("POST", "/uses/a/refund", owner="ana")
    assert (await one.has())["credits"] == 7
    # Nor when it is given again
    await one.grant("bonus", 5)
    assert (await one.has())["credits"] == 7
    assert (await one.revoke("other")).status_code == 404


async def test_a_refund_goes_back_to_where_it_came_from(plans):
    one = plans(starting_credits=2)
    await one.has()
    await one.grant("bonus", 1)
    await one.use(reference="a")
    await one.use(reference="b")
    await one.ask("POST", "/uses/a/refund", owner="ana")
    assert await one.left() == {"bonus": 1}
    assert (await one.has())["credits"] == 2


async def test_taking_credits_begins_with_what_ends(plans):
    one = plans(starting_credits=3)
    await one.has()
    await one.grant("bonus", 5)
    assert (await one.give(-6)).status_code == 204
    assert await one.left() == {"bonus": 0}
    assert (await one.give(-3)).status_code == 409
    await one.grant("late", 5)
    await one.end("late")
    assert (await one.give(-3)).status_code == 409
    assert (await one.has())["credits"] == 2


async def test_credits_only_when_the_owner_wants(plans):
    one = plans(starting_credits=10, allowance=1, allowance_period="week")
    assert (await one.has())["spending"] == {
        "enabled": True,
        "monthly_limit": None,
        "used_this_month": 0,
    }
    await one.spending(False)
    assert codes([await one.use() for _ in range(3)]) == {"OK": 1, "NO_CREDITS": 2}
    await one.spending(True, 2)
    responses = await asyncio.gather(*(one.use() for _ in range(20)))
    assert codes(responses) == {"OK": 2, "NO_CREDITS": 18}
    has = await one.has()
    assert (has["credits"], has["spending"]["used_this_month"]) == (8, 2)
    await move_to_the_past(one, 31)
    assert (await one.has())["spending"]["used_this_month"] == 0


async def test_the_real_price_comes_from_the_same_places(plans):
    one = plans(
        allowance=100,
        allowance_period="week",
        session_allowance=60,
        prices={"photo": 5},
        metered=METERED,
    )
    await one.grant("bonus", 100)
    await one.grant("bought", 500, days=365, kind="bought")
    await one.use("bia", "first")
    # It goes over the session, and takes no credits while the week has something
    assert (await one.cost("first", 1.2)).json() == {"price": 75}
    has = await one.of("bia")
    assert (has["allowance_left"], has["session"]["left"]) == (25, 0)
    assert has["credits"] == 600
    # From then on credits pay, though the week isn't over
    await one.use("bia", "second")
    for _ in range(2):
        assert (await one.cost("second", 2.1)).json() == {"price": 125}
    assert await one.left() == {"bonus": 0, "bought": 475}
    has = await one.of("bia")
    assert (has["allowance_left"], has["credits"]) == (25, 475)
    # A lower price gives back to the right place too
    await one.cost("second", 1)
    assert await one.left() == {"bonus": 40, "bought": 500}


async def test_the_real_price_respects_what_the_owner_chose(plans):
    rules = {"allowance": 5, "prices": {"photo": 5}, "metered": METERED}
    one = plans(starting_credits=1000, **rules)
    await one.has()
    await one.spending(False)
    await one.use(reference="a")
    await one.cost("a", 5)
    assert (await one.has())["credits"] == 1000
    await one.spending(True, 50)
    await one.use(reference="b")
    await one.cost("b", 5)
    has = await one.has()
    assert (has["credits"], has["spending"]["used_this_month"]) == (950, 50)


async def test_nothing_is_lost_or_made_in_any_order(plans):
    """Many random changes, compared with a simple count made here."""
    one = plans(starting_credits=50, allowance=30, prices={"photo": 5}, metered=METERED)
    chance = random.Random(7)
    await one.has()
    uses: list[str] = []
    given = 0
    for n in range(120):
        what = chance.choice(["use"] * 4 + ["cost"] * 3 + ["refund", "grant", "end"])
        if what == "grant":
            given += 1
            await one.grant(f"g-{given}", chance.randint(1, 60), chance.randint(1, 90))
        elif what == "end" and given:
            await one.end(f"g-{chance.randint(1, given)}")
        elif what == "use":
            if (await one.use(reference=f"u-{n}")).is_success:
                uses.append(f"u-{n}")
        elif uses and what == "cost":
            await one.cost(chance.choice(uses), chance.random())
        elif uses and what == "refund":
            await one.ask("POST", f"/uses/{chance.choice(uses)}/refund", owner="ana")
        has = await one.has()
        lasting = has["credits"] - sum(grant["left"] for grant in has["grants"])
        assert lasting >= 0
        assert all(0 <= g["left"] <= g["amount"] for g in has["grants"])
        assert 0 <= has["allowance_left"] <= 30
    # Without anything that ends, only what never does is left
    for n in range(1, given + 1):
        await one.end(f"g-{n}")
    assert (await one.has())["credits"] == lasting


async def test_flood_with_everything(plans):
    one = plans(starting_credits=3, allowance=4, session_allowance=2)
    await one.has()
    await one.grant("bonus", 5)
    people = ("bia", "leo", "eva")
    responses = await asyncio.gather(*(one.use(people[n % 3]) for n in range(AT_ONCE)))
    assert codes(responses)["OK"] == 12
    has = await one.has()
    assert (has["credits"], has["allowance_left"]) == (0, 0)


async def test_impossible_grants(plans):
    one = plans()
    good = {
        "reference": "a",
        "kind": "bonus",
        "amount": 5,
        "expires_at": "2099-01-01T00:00:00Z",
        "given_by": "billing",
    }
    for wrong in (
        {"amount": 0},
        {"amount": -5},
        {"amount": 10**7},
        {"kind": "Bonus!"},
        {"reference": "a\x00"},
        {"expires_at": "2020-01-01T00:00:00Z"},
        {"expires_at": "2099-01-01T00:00:00"},
        {"more": 1},
    ):
        response = await one.ask("POST", "/owners/ana/grants", **{**good, **wrong})
        assert response.status_code == 422
    for wrong in ({"enabled": True, "monthly_limit": -1}, {"enabled": "maybe"}):
        body = {**wrong, "changed_by": "ana"}
        response = await one.ask("PUT", "/owners/ana/spending", **body)
        assert response.status_code == 422


async def test_grants_are_of_each_project(plans):
    one, other = plans(), plans()
    await one.grant("bonus", 5)
    assert (await other.revoke("bonus")).status_code == 404
    assert (await other.has())["grants"] == []
    assert await one.left() == {"bonus": 5}


async def test_the_day_does_not_end_before_the_session(plans):
    """Who sees that a part of the session is left can use it, and what they bought."""
    one = plans(starting_credits=3, session_allowance=4, allowance=10)
    path = "/owners/ana/rules"
    await one.ask("PUT", "/rules", **DAILY, changed_by="admin")
    assert (await one.of("bia"))["daily_limit"] is None
    assert codes([await one.use("bia") for _ in range(8)]) == {
        "OK": 7,
        "NO_CREDITS": 1,
    }
    # The one that was chosen for this owner still counts
    await one.ask("PUT", path, daily_limit=7, changed_by="admin")
    assert codes([await one.use("leo")]) == {"OWNER_DAILY_LIMIT": 1}


DAILY = {
    "starting_credits": 3,
    "session_allowance": 4,
    "allowance": 10,
    "allowance_period": "week",
    "owner_daily_limit": 1,
}
