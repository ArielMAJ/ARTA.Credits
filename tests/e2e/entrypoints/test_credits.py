"""Credits must be right even when all the requests arrive at the same time."""

import asyncio
from collections import Counter
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import NullPool, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.config.env import Config
from tests.conftest import project

pytestmark = pytest.mark.anyio

AT_ONCE = 200


class Shop:
    """A project of its own for each test, so that they don't meet in the database."""

    def __init__(self, client, monkeypatch, **rules):
        self.id = f"shop-{uuid4().hex[:12]}"
        self.client = client
        projects = [*Config.PROJECTS, project(self.id, **rules)]
        monkeypatch.setattr(Config, "PROJECTS", projects)

    async def ask(self, method, path, **json):
        headers = {"API-KEY": self.id}
        body = {"json": json} if json else {}
        return await self.client.request(method, path, headers=headers, **body)

    async def has(self, owner="ana", person=None):
        query = f"?person={person}" if person else ""
        return (await self.ask("GET", f"/owners/{owner}{query}")).json()

    async def use(self, owner="ana", action="photo", reference=None):
        path = f"/uses/{reference or uuid4()}"
        return await self.ask("POST", path, owner={"id": owner}, action=action)

    async def refund(self, reference, owner="ana"):
        return await self.ask("POST", f"/uses/{reference}/refund", owner=owner)

    async def give(self, amount, owner="ana"):
        path = f"/owners/{owner}/gifts"
        return await self.ask("POST", path, amount=amount, given_by="admin")

    async def history(self, owner="ana"):
        lines = (await self.ask("GET", f"/owners/{owner}/history")).json()
        return [
            (line["reason"], line["amount"], line["allowance"])
            for line in reversed(lines)
        ]


@pytest.fixture
def shop(client, monkeypatch):
    return lambda **rules: Shop(client, monkeypatch, **rules)


async def move_to_the_past(shop, days):
    engine = create_async_engine(Config.DATABASE.DB_URL, poolclass=NullPool)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE entries SET created_at = created_at - make_interval(days => :n)"
                " WHERE project = :project"
            ),
            {"n": days, "project": shop.id},
        )
    await engine.dispose()


def codes(responses):
    return Counter(
        response.json()["detail"]["code"] if response.is_error else "OK"
        for response in responses
    )


async def test_nothing_without_a_key(client):
    for headers in ({"API-KEY": ""}, {"API-KEY": "wrong"}):
        response = await client.get("/owners/7", headers=headers)
        assert response.status_code == 401


async def test_each_project_only_has_its_own(shop):
    one, other = shop(starting_credits=3), shop(starting_credits=8)
    assert (await one.use(reference="same")).json()["credits"] == 2
    # The same owner and the same reference are others there
    assert (await other.use(reference="same")).json()["credits"] == 7
    await other.refund("same")
    assert (await one.has())["credits"] == 2
    await one.give(100)
    await one.ask("PUT", "/rules", starting_credits=50, changed_by="ana")
    await one.ask("PUT", "/owners/ana/rules", unlimited=True, changed_by="ana")
    has = await other.has()
    assert (has["credits"], has["unlimited"]) == (8, False)
    assert (await other.has("bia"))["credits"] == 8
    assert (await one.has("bia"))["credits"] == 50


async def test_first_credits_are_once_for_each_person(shop):
    one = shop(starting_credits=5)
    answers = await asyncio.gather(
        *(one.has(f"company-{n}", person="ana") for n in range(50))
    )
    assert sorted(answer["credits"] for answer in answers) == [0] * 49 + [5]
    assert (await one.has("other", person="bia"))["credits"] == 5


async def test_only_one_welcome(shop):
    one = shop(starting_credits=5)
    answers = await asyncio.gather(*(one.has() for _ in range(AT_ONCE)))
    assert {answer["credits"] for answer in answers} == {5}
    assert await one.history() == [("welcome", 5, 0)]


async def test_each_action_has_its_price(shop):
    one = shop(starting_credits=10, prices={"photo": 3, "help": 0})
    assert (await one.use(action="photo")).json()["credits"] == 7
    assert (await one.use(action="help")).json()["credits"] == 7
    # One, when nobody chose a price
    assert (await one.use(action="audio")).json()["credits"] == 6


async def test_flood_of_uses(shop):
    one = shop(starting_credits=5, allowance=4, prices={"photo": 2})
    responses = await asyncio.gather(*(one.use() for _ in range(AT_ONCE)))
    # 4 of the allowance, and 4 of the 5 credits
    assert codes(responses) == {"OK": 4, "NO_CREDITS": AT_ONCE - 4}
    has = await one.has()
    assert (has["credits"], has["allowance_left"], has["used_today"]) == (1, 0, 8)


async def test_paid_with_both(shop):
    one = shop(starting_credits=5, allowance=2, prices={"photo": 3})
    await one.use(reference="a")
    assert await one.history() == [("welcome", 5, 0), ("use", -1, 2)]
    await one.refund("a")
    has = await one.has()
    assert (has["credits"], has["allowance_left"], has["used_today"]) == (5, 2, 0)


async def test_a_use_is_paid_and_given_back_once(shop):
    one = shop(starting_credits=5)
    responses = await asyncio.gather(*(one.use(reference="a") for _ in range(AT_ONCE)))
    assert codes(responses) == {"OK": 1, "ALREADY_CHARGED": AT_ONCE - 1}
    # Someone else can't get it
    await one.refund("a", owner="bia")
    assert (await one.has("bia"))["credits"] == 5
    await asyncio.gather(*(one.refund("a") for _ in range(AT_ONCE)))
    assert (await one.has())["credits"] == 5
    # It can then be tried again
    assert (await one.use(reference="a")).is_success
    assert (await one.has())["credits"] == 4


@pytest.mark.parametrize("period, days", [("day", 1), ("week", 7), ("month", 31)])
async def test_the_allowance_comes_back(shop, period, days):
    one = shop(allowance=2, allowance_period=period)
    assert codes([await one.use() for _ in range(3)]) == {"OK": 2, "NO_CREDITS": 1}
    refused = (await one.use()).json()["detail"]
    assert refused["resets_at"] == (await one.has())["allowance_resets_at"].replace(
        "Z", "+00:00"
    )
    await move_to_the_past(one, days)
    assert (await one.has())["allowance_left"] == 2
    # It doesn't add up
    await move_to_the_past(one, days)
    assert (await one.has())["allowance_left"] == 2


async def test_what_is_of_yesterday_does_not_give_more_today(shop):
    one = shop(allowance=2, owner_daily_limit=2)
    await one.use(reference="a")
    await move_to_the_past(one, 1)
    await one.refund("a")
    has = await one.has()
    assert (has["allowance_left"], has["used_today"]) == (2, 0)


async def test_limit_of_the_day(shop):
    one = shop(starting_credits=100, owner_daily_limit=5)
    responses = await asyncio.gather(*(one.use() for _ in range(50)))
    assert codes(responses) == {"OK": 5, "OWNER_DAILY_LIMIT": 45}
    assert {response.status_code for response in responses} == {200, 429}
    assert (await one.use("bia")).is_success
    await move_to_the_past(one, 1)
    assert (await one.use()).is_success


async def test_limit_of_the_whole_project(shop):
    one = shop(starting_credits=10, project_daily_limit=20)
    responses = await asyncio.gather(
        *(one.use(f"owner-{n % 40}") for n in range(AT_ONCE))
    )
    assert codes(responses) == {"OK": 20, "PROJECT_DAILY_LIMIT": AT_ONCE - 20}
    assert (await one.ask("GET", "/rules")).json()["used_today"] == 20


async def test_rules_of_one_owner(shop):
    one = shop(allowance=1, owner_daily_limit=1)
    path = "/owners/ana/rules"
    await one.ask("PUT", path, allowance=10, daily_limit=3, changed_by="admin")
    assert codes([await one.use() for _ in range(4)]) == {
        "OK": 3,
        "OWNER_DAILY_LIMIT": 1,
    }
    assert codes([await one.use("bia") for _ in range(2)]) == {
        "OK": 1,
        "OWNER_DAILY_LIMIT": 1,
    }
    await one.ask("PUT", path, unlimited=True, changed_by="admin")
    assert codes([await one.use() for _ in range(5)]) == {"OK": 5}
    has = await one.has()
    # Counted, and not charged
    assert (has["credits"], has["used_today"]) == (0, 8)
    # Back to the ones of everyone
    await one.ask("PUT", path, changed_by="admin")
    assert (await one.has())["own_rules"] == {
        "allowance": None,
        "daily_limit": None,
        "unlimited": False,
    }


async def test_rules_change_for_everyone(shop):
    one = shop(starting_credits=5)
    new = {"starting_credits": 9, "allowance": 3, "prices": {"photo": 2}}
    changed = (await one.ask("PUT", "/rules", **new, changed_by="admin")).json()
    assert changed["starting_credits"] == 9
    assert changed["defaults"]["starting_credits"] == 5
    has = (await one.use()).json()
    assert (has["credits"], has["allowance_left"]) == (9, 1)


async def test_give_and_take(shop):
    one = shop(starting_credits=5)
    await one.has()
    assert (await one.give(20)).status_code == 204
    assert (await one.give(-25)).status_code == 204
    assert (await one.give(-1)).status_code == 409
    for wrong in (0, 10**7, 1.5):
        assert (await one.give(wrong)).status_code == 422
    # Before it has arrived, it doesn't lose the first ones
    await one.give(2, owner="bia")
    assert (await one.has("bia"))["credits"] == 7


async def test_taking_at_once_never_goes_below_zero(shop):
    one = shop(starting_credits=5)
    await one.has()
    responses = await asyncio.gather(*(one.give(-1) for _ in range(AT_ONCE)))
    assert Counter(response.status_code for response in responses) == {
        204: 5,
        409: AT_ONCE - 5,
    }


async def test_many_owners_in_one_request(shop):
    one = shop(starting_credits=5)
    await one.use("bia")
    owners = [{"id": id, "person": "ana"} for id in ("a", "b")] + [{"id": "bia"}]
    found = (await one.ask("POST", "/owners/search", owners=owners)).json()
    assert [(owner["id"], owner["credits"]) for owner in found] == [
        ("a", 5),
        ("b", 0),
        ("bia", 4),
    ]


async def test_cost_changes_no_credits(shop):
    one = shop(starting_credits=5)
    await one.use(reference="a")
    response = await one.ask("PUT", "/uses/a/cost", cost_usd=0.0123)
    assert response.json() == {"price": 1}
    assert (await one.has())["credits"] == 4
    assert (await one.ask("PUT", "/uses/b/cost", cost_usd=1)).json() == {"price": None}


# 5 cents, and ten times the cost in a currency of which a dollar is 5.50
METERED = {"currency": "BRL", "rate": 5.5, "times": 10, "minimum": 5, "step": 5}


async def test_the_price_follows_the_cost(shop):
    one = shop(starting_credits=300, prices={"photo": 50}, metered=METERED)
    assert (await one.has())["currency"] == "BRL"
    for reference, cost, price in (
        ("dear", 0.02, 115),
        ("cheap", 0.001, 15),
        ("free", 0, 5),
    ):
        before = (await one.has())["credits"]
        assert (await one.use(reference=reference)).json()["credits"] == before - 50
        # Saying it twice doesn't charge it twice
        for _ in range(2):
            found = await one.ask("PUT", f"/uses/{reference}/cost", cost_usd=cost)
            assert found.json() == {"price": price}
        assert (await one.has())["credits"] == before - price
    # What is given back is what was paid in the end, and its cost changes nothing
    await one.refund("dear")
    late = await one.ask("PUT", "/uses/dear/cost", cost_usd=0.02)
    assert late.json() == {"price": None}
    has = await one.has()
    assert (has["credits"], has["used_today"]) == (280, 20)


async def test_nobody_ends_owing(shop):
    one = shop(starting_credits=60, prices={"photo": 50}, metered=METERED)
    await one.use(reference="a")
    assert (await one.ask("PUT", "/uses/a/cost", cost_usd=1)).json()["price"] == 5505
    assert (await one.has())["credits"] == 0
    assert (await one.use()).status_code == 402
    capped = shop(
        starting_credits=60, prices={"photo": 50}, metered={**METERED, "most": 55}
    )
    await capped.use(reference="a")
    await capped.ask("PUT", "/uses/a/cost", cost_usd=1)
    assert (await capped.has())["credits"] == 5


async def test_the_allowance_pays_the_difference_first(shop):
    one = shop(
        starting_credits=100, allowance=70, prices={"photo": 50}, metered=METERED
    )
    await one.use(reference="a")
    await one.ask("PUT", "/uses/a/cost", cost_usd=0.02)
    has = await one.has()
    assert (has["allowance_left"], has["credits"]) == (0, 55)


async def test_who_does_not_know_the_meter_does_not_turn_it_off(shop):
    one = shop(metered=METERED)
    changed = await one.ask("PUT", "/rules", starting_credits=7, changed_by="ana")
    assert changed.json()["metered"]["times"] == 10
    off = {"metered": None, "changed_by": "ana"}
    assert (await one.ask("PUT", "/rules", **off)).json()["metered"] is None
    for wrong in ({"rate": 0}, {"times": 0.5}, {"step": 0}, {"currency": "R$"}):
        bad = {"metered": {**METERED, **wrong}, "changed_by": "ana"}
        assert (await one.ask("PUT", "/rules", **bad)).status_code == 422


async def test_impossible_values(shop):
    one = shop()
    for path, body in (
        ("/uses/a", {"owner": {"id": "a\x00"}, "action": "photo"}),
        ("/uses/a", {"owner": {"id": ""}, "action": "photo"}),
        ("/uses/a", {"owner": {"id": "a" * 81}, "action": "photo"}),
        ("/uses/a", {"owner": {"id": "a"}, "action": "Photo; DROP"}),
        (f"/uses/{'a' * 81}", {"owner": {"id": "a"}, "action": "photo"}),
        ("/uses/%00", {"owner": {"id": "a"}, "action": "photo"}),
    ):
        assert (await one.ask("POST", path, **body)).status_code == 422
    for rules in (
        {"allowance": -1},
        {"session_allowance": -1},
        {"allowance_period": "year"},
        {"prices": {"photo": -1}},
        {"starting_credits": 10**9},
        {"something": 1},
    ):
        response = await one.ask("PUT", "/rules", **rules, changed_by="ana")
        assert response.status_code == 422


async def test_whose_each_owner_is(shop):
    one, other = shop(starting_credits=5), shop()
    owners = [{"id": id, "person": "7"} for id in ("c-1", "c-2")] + [{"id": "8"}]
    await one.ask("POST", "/owners/search", owners=owners)
    await other.ask("POST", "/owners/search", owners=[{"id": "x", "person": "7"}])

    async def find(query: str) -> dict:
        found = (await one.ask("GET", f"/owners?{query}")).json()
        return {row["id"]: row["person"] for row in found}

    assert await find("") == {"c-1": "7", "c-2": "7", "8": "8"}
    # The second company got no credits, and is of the same person
    assert await find("people=7") == {"c-1": "7", "c-2": "7"}
    assert await find("people=8&people=9") == {"8": "8"}
    assert await find("search=C-1&people=8") == {"c-1": "7", "8": "8"}
    assert await find("search=nobody") == {}
    many = "&".join(f"people={n}" for n in range(101))
    assert (await one.ask("GET", f"/owners?{many}")).status_code == 422


async def test_whose_it_is_can_be_known_later(shop):
    one = shop(starting_credits=5)
    # Someone opens it in the backoffice before the project uses it
    first = (await one.ask("GET", "/owners/c-9")).json()
    again = (await one.ask("GET", "/owners/c-9?person=7")).json()
    assert (first["person"], again["person"]) == ("c-9", "7")
    assert again["credits"] == first["credits"]
    # Who doesn't say it doesn't change it
    assert (await one.ask("GET", "/owners/c-9")).json()["person"] == "7"


async def test_the_month_of_an_owner(shop):
    one = shop(starting_credits=900, prices={"photo": 50}, metered=METERED)
    for reference, action in (("a", "photo"), ("b", "photo"), ("c", "text")):
        await one.use(reference=reference, action=action)
    await one.ask("PUT", "/uses/a/cost", cost_usd=0.02)
    await one.refund("b")
    await one.use("bia")
    today = datetime.now(ZoneInfo(Config.TIME_ZONE)).date().isoformat()
    path = f"/owners/ana/usage?month={today[:7]}"
    assert (await one.ask("GET", path)).json() == [
        {"day": today, "action": "photo", "uses": 1, "credits": 115},
        {"day": today, "action": "text", "uses": 1, "credits": 5},
    ]
    assert (await one.ask("GET", "/owners/ana/usage?month=2020-01")).json() == []
    for wrong in ("", "2026-13", "2026-1", "x"):
        response = await one.ask("GET", f"/owners/ana/usage?month={wrong}")
        assert response.status_code == 422
