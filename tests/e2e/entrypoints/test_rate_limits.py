import pytest

from src.utils import dependencies
from src.utils.rate_limits import RateLimit

pytestmark = pytest.mark.anyio


async def test_wrong_keys_are_counted(client, monkeypatch):
    monkeypatch.setattr(dependencies, "WRONG_KEYS", RateLimit(2))
    wrong = {"API-KEY": "wrong"}
    answers = [await client.get("/owners/7", headers=wrong) for _ in range(3)]
    assert [answer.status_code for answer in answers] == [401, 401, 429]
    assert int(answers[2].headers["Retry-After"]) > 0
    # Who has the right key is not affected
    assert (await client.get("/owners/7")).status_code == 200


async def test_what_must_arrive_is_never_refused(client, monkeypatch):
    monkeypatch.setattr(dependencies, "PROJECT", RateLimit(0))
    assert (await client.get("/owners/7")).status_code == 429
    response = await client.post("/uses/a/refund", json={"owner": "7"})
    assert response.status_code == 204
