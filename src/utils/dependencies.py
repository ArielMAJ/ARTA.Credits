import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from src.config.env import Config
from src.exceptions.http_exceptions import AdminOnlyException, CredentialsException


def api_key_dependency(api_key: str | None = Header(None, alias="API-KEY")):
    """
    Dependency to validate the API-KEY header.
    """
    if (
        not api_key
        or not Config.API_KEY
        or not secrets.compare_digest(api_key.encode(), Config.API_KEY.encode())
    ):
        raise CredentialsException()


@dataclass(frozen=True)
class Owner:
    """
    The account behind the request. Set by the BFF after validating the login, and only
    trusted because every request also needs the API-KEY.
    """

    id: int
    unlimited: bool
    """Admins don't use credits."""


def current_owner_dependency(
    owner_id: int = Header(alias="X-OWNER-ID"),
    unlimited: bool = Header(False, alias="X-OWNER-UNLIMITED"),
) -> Owner:
    return Owner(owner_id, unlimited)


CurrentOwner = Annotated[Owner, Depends(current_owner_dependency)]


def admin_dependency(owner: CurrentOwner) -> Owner:
    if not owner.unlimited:
        raise AdminOnlyException()
    return owner


Admin = Annotated[Owner, Depends(admin_dependency)]
