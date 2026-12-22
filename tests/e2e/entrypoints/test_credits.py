"""Credits must be right even when all the requests arrive at the same time."""

import asyncio
import random
from collections import Counter
from uuid import uuid4

import pytest
from sqlalchemy import NullPool, delete
from sqlalchemy.ext.asyncio import create_async_engine

from src.config.env import Config
from src.database.models.settings_model import SettingsModel

pytestmark = pytest.mark.anyio

AT_ONCE = 200


@pytest.fixture(autouse=True)
async def settings(monkeypatch):
    """The tests share the database, and a change is for everyone."""
    monkeypatch.setattr(Config, "STARTING_CREDITS", 5)
    engine = create_async_engine(Config.DATABASE.DB_URL, poolclass=NullPool)

    async def forget():
        async with engine.begin() as connection:
            await connection.execute(delete(SettingsModel))

    await forget()
    yield
    await forget()


def new_owner():
    return {"X-OWNER-ID": str(random.randint(10**6, 10**12))}


@pytest.fixture
def owner():
    return new_owner()


@pytest.fixture
def admin():
    return {**new_owner(), "X-OWNER-UNLIMITED": "true"}


async def credits(client, owner):
    return (await client.get("/me", headers=owner)).json()["credits"]


async def history(client, owner):
    lines = (await client.get("/me/history?limit=100", headers=owner)).json()
    return [(line["reason"], line["amount"]) for line in reversed(lines)]


async def give(client, admin, owner, amount):
    path = f"/accounts/{owner['X-OWNER-ID']}/gifts"
    return await client.post(path, json={"amount": amount}, headers=admin)


async def test_nothing_without_the_key(client, owner):
    response = await client.get("/me", headers={**owner, "API-KEY": "wrong"})
    assert response.status_code == 401


async def test_only_one_welcome(client, owner):
    answers = await asyncio.gather(*(credits(client, owner) for _ in range(AT_ONCE)))
    assert set(answers) == {5}
    assert await history(client, owner) == [("welcome", 5)]


async def test_flood_of_runs(client, owner):
    responses = await asyncio.gather(
        *(client.post(f"/runs/{uuid4()}/charge", headers=owner) for _ in range(AT_ONCE))
    )
    codes = Counter(response.status_code for response in responses)
    assert codes == {204: 5, 402: AT_ONCE - 5}
    assert await credits(client, owner) == 0


async def test_a_run_is_paid_once(client, owner):
    path = f"/runs/{uuid4()}/charge"
    responses = await asyncio.gather(
        *(client.post(path, headers=owner) for _ in range(AT_ONCE))
    )
    codes = Counter(response.status_code for response in responses)
    assert codes == {204: 1, 409: AT_ONCE - 1}
    assert await credits(client, owner) == 4


async def test_a_run_is_refunded_once(client, owner):
    run = uuid4()
    await client.post(f"/runs/{run}/charge", headers=owner)
    # Someone else can't get it
    other = new_owner()
    await client.post(f"/runs/{run}/refund", headers=other)
    assert await credits(client, other) == 5
    responses = await asyncio.gather(
        *(client.post(f"/runs/{run}/refund", headers=owner) for _ in range(AT_ONCE))
    )
    assert {response.status_code for response in responses} == {204}
    assert await credits(client, owner) == 5
    # It can then be tried again
    assert (await client.post(f"/runs/{run}/charge", headers=owner)).status_code == 204
    assert await history(client, owner) == [
        ("welcome", 5),
        ("run", -1),
        ("refund", 1),
        ("run", -1),
    ]


async def test_refund_of_a_run_that_was_never_paid(client, owner):
    await client.post(f"/runs/{uuid4()}/refund", headers=owner)
    assert await credits(client, owner) == 5


async def test_admins_give_and_take(client, owner, admin):
    assert (await give(client, admin, owner, 20)).json() == {"credits": 25}
    assert (await give(client, admin, owner, -25)).json() == {"credits": 0}
    assert (await give(client, admin, owner, -1)).status_code == 409
    for wrong in (0, 10**7, 1.5):
        assert (await give(client, admin, owner, wrong)).status_code == 422
    path = f"/accounts/{owner['X-OWNER-ID']}/history"
    lines = (await client.get(path, headers=admin)).json()
    assert [line["amount"] for line in lines] == [-25, 20, 5]


async def test_taking_at_once_never_goes_below_zero(client, owner, admin):
    responses = await asyncio.gather(
        *(give(client, admin, owner, -1) for _ in range(AT_ONCE))
    )
    codes = Counter(response.status_code for response in responses)
    assert codes == {200: 5, 409: AT_ONCE - 5}


async def test_only_admins(client, owner):
    assert (await give(client, owner, owner, 5)).status_code == 403
    path = f"/accounts/{owner['X-OWNER-ID']}/history"
    assert (await client.get(path, headers=owner)).status_code == 403
    for response in (
        await client.get("/settings", headers=owner),
        await client.put("/settings", json={"starting_credits": 9}, headers=owner),
        await client.post("/balances", json={"owner_ids": [1]}, headers=owner),
    ):
        assert response.status_code == 403
    assert await credits(client, owner) == 5


async def test_admins_do_not_use_credits(client, admin):
    assert await credits(client, admin) is None
    response = await client.post(f"/runs/{uuid4()}/charge", headers=admin)
    assert response.status_code == 204
    assert await history(client, admin) == []


async def test_new_settings_are_for_new_accounts(client, owner, admin):
    assert await credits(client, owner) == 5
    changed = await client.put("/settings", json={"starting_credits": 0}, headers=admin)
    assert changed.json() == {"starting_credits": 0, "default_starting_credits": 5}
    new = new_owner()
    ids = [int(owner["X-OWNER-ID"]), int(new["X-OWNER-ID"])]
    found = await client.post("/balances", json={"owner_ids": ids}, headers=admin)
    assert found.json()["balances"] == {str(ids[0]): 5, str(ids[1]): 0}
    response = await client.post(f"/runs/{uuid4()}/charge", headers=new)
    assert response.status_code == 402
