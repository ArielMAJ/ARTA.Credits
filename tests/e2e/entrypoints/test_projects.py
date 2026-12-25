"""Who takes care of all the projects, and what a project can't do."""

from uuid import uuid4

import pytest

from src.config.env import Config
from src.config.projects import hash_key

pytestmark = pytest.mark.anyio


@pytest.fixture
def root(client, monkeypatch):
    monkeypatch.setattr(Config, "ADMIN_KEYS_SHA256", (hash_key("root"),))

    async def ask(method, path, project="", key="root", **json):
        headers = {"API-KEY": key, **({"X-PROJECT": project} if project else {})}
        body = {"json": json} if json else {}
        return await client.request(method, path, headers=headers, **body)

    return ask


def name():
    return f"app-{uuid4().hex[:12]}"


async def use(root, key, project="", action="photo", reference=None):
    path = f"/uses/{reference or uuid4()}"
    owner = {"id": "ana"}
    return await root("POST", path, project, key=key, owner=owner, action=action)


async def test_a_new_project_works_at_once(root):
    slug = name()
    made = await root("POST", "/projects", id=slug, by="1")
    assert made.status_code == 201
    key = made.json()["key"]
    # Nobody gets anything until someone chooses the rules
    assert (await use(root, key)).status_code == 402
    rules = {"starting_credits": 5, "prices": {"photo": 2}, "changed_by": "1"}
    assert (await root("PUT", "/rules", slug, **rules)).status_code == 200
    given = await root("POST", "/owners/ana/gifts", slug, amount=9, given_by="1")
    assert given.status_code == 204
    # The first ones were given before the rules, when they were zero
    assert (await use(root, key)).json()["credits"] == 7

    [found] = [
        one for one in (await root("GET", "/projects")).json() if one["id"] == slug
    ]
    assert (found["owners"], found["used_today"], found["in_settings"]) == (1, 2, False)
    assert [one["created_by"] for one in found["keys"]] == ["1"]
    assert "key" not in found["keys"][0]


async def test_the_same_id_twice(root):
    slug = name()
    await root("POST", "/projects", id=slug, by="1")
    for taken in (slug, "edgesimpy"):
        again = await root("POST", "/projects", id=taken, by="1")
        assert again.status_code == 409
    for wrong in ("", "Ana", "a b", "a" * 41, "../x"):
        refused = await root("POST", "/projects", id=wrong, by="1")
        assert refused.status_code == 422


async def test_changing_a_key_without_stopping(root):
    slug = name()
    old = (await root("POST", "/projects", id=slug, by="1")).json()
    new = (await root("POST", f"/projects/{slug}/keys", by="1")).json()
    for key in (old["key"], new["key"]):
        assert (await root("GET", "/rules", key=key)).status_code == 200
    path = f"/projects/{slug}/keys/{old['id']}/revoke"
    assert (await root("POST", path, by="1")).status_code == 204
    assert (await root("GET", "/rules", key=old["key"])).status_code == 401
    assert (await root("GET", "/rules", key=new["key"])).status_code == 200
    assert (await root("POST", path, by="1")).status_code == 404
    # The key of one can't be taken with the name of another
    other = f"/projects/edgesimpy/keys/{new['id']}/revoke"
    assert (await root("POST", other, by="1")).status_code == 404


async def test_a_project_can_not_do_what_is_of_the_admin(root):
    slug, other = name(), name()
    key = (await root("POST", "/projects", id=slug, by="1")).json()["key"]
    await root("POST", "/projects", id=other, by="1")
    for wrong in (key, "edgesimpy", "wrong", ""):
        assert (await root("GET", "/projects", key=wrong)).status_code == 401
        made = await root("POST", "/projects", key=wrong, id=name(), by="1")
        assert made.status_code == 401
    # Asking for another project changes nothing: it is still itself
    mine = {"starting_credits": 3, "changed_by": "1"}
    await root("PUT", "/rules", other, key=key, **mine)
    assert (await root("GET", "/rules", slug)).json()["starting_credits"] == 3
    assert (await root("GET", "/rules", other)).json()["starting_credits"] == 0


async def test_the_admin_has_to_say_which_project(root):
    for project in ("", "nobody", "../x"):
        assert (await root("GET", "/rules", project)).status_code == 404


async def test_what_was_used(root):
    slug = name()
    key = (await root("POST", "/projects", id=slug, by="1")).json()["key"]
    rules = {"starting_credits": 50, "prices": {"photo": 2}, "changed_by": "1"}
    await root("PUT", "/rules", slug, **rules)
    for reference, action in (("a", "photo"), ("b", "photo"), ("c", "text")):
        await use(root, key, action=action, reference=reference)
    await root("PUT", "/uses/a/cost", key=key, cost_usd=0.004)
    await root("POST", "/uses/b/refund", key=key, owner="ana")
    usage = (await root("GET", "/usage", slug)).json()
    assert [
        (one["action"], one["uses"], one["credits"], one["cost_usd"])
        for one in usage["days"]
    ] == [("photo", 1, 2, 0.004), ("text", 1, 1, 0.0)]
    owners = (await root("GET", "/owners?search=AN", slug)).json()
    assert [(one["id"], one["credits"], one["used"]) for one in owners] == [
        ("ana", 47, 3)
    ]
    assert (await root("GET", "/owners?search=%25", slug)).json() == []


def test_the_admin_keys_are_only_hashes():
    from src.config.projects import read_admin_keys

    assert read_admin_keys("") == ()
    assert read_admin_keys(f"{'a' * 64}, {'b' * 64}") == ("a" * 64, "b" * 64)
    with pytest.raises(ValueError) as error:
        read_admin_keys("my-secret")
    assert "my-secret" not in str(error.value)


async def test_times_say_that_they_are_in_utc(root):
    """Without it, browsers show them hours late."""
    id = name()
    key = (await root("POST", "/projects", id=id, by="7")).json()
    await root("PUT", "/rules", id, starting_credits=5, changed_by="7")
    await use(root, "root", id)
    [row] = (await root("GET", "/owners", id)).json()
    history = (await root("GET", f"/owners/{row['id']}/history", id)).json()
    for time in (key["created_at"], row["last_used_at"], history[0]["created_at"]):
        assert time.endswith("Z")
