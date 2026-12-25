"""Tests need a migrated Postgres database: `make up-database migrate test`."""

import pytest
from httpx import ASGITransport, AsyncClient

from src.app import get_app
from src.config.env import Config
from src.config.projects import Project, hash_key
from src.schemas.rules import Rules


@pytest.fixture(scope="session")
def anyio_backend():
    """This fixture sets up asyncio as the async backend."""
    return "asyncio"


@pytest.fixture(scope="session")
async def app():
    """One for all the tests, as each app connects to the database by itself."""
    return get_app()


def project(id: str, **rules) -> Project:
    """Its key is its id."""
    return Project(id=id, keys_sha256=[hash_key(id)], rules=Rules(**rules))


@pytest.fixture
async def client(app, monkeypatch):
    first = project("edgesimpy", starting_credits=5)
    monkeypatch.setattr(Config, "PROJECTS", [first])
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"API-KEY": "edgesimpy"},
    ) as client:
        yield client
