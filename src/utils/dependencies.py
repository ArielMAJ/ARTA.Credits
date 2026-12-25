from hashlib import sha256
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, Header, Path, Request

from src.config.env import Config
from src.config.projects import Project
from src.exceptions.http_exceptions import CredentialsException, NotFoundException
from src.schemas.rules import Name
from src.services.credit_service import CreditService
from src.services.project_service import ProjectService
from src.utils.rate_limits import PROJECT, WRONG_KEYS, address_of

ApiKey = Annotated[str, Header(alias="API-KEY")]


def _is_admin(key: str) -> bool:
    """Whether the key is of who takes care of all the projects."""
    hashed = sha256(key.encode()).hexdigest()
    # Always all of them, so the time it takes says nothing
    return any([compare_digest(hashed, one) for one in Config.ADMIN_KEYS_SHA256])


def _refuse(request: Request) -> CredentialsException:
    WRONG_KEYS.consume(address_of(request))
    return CredentialsException()


def admin_dependency(request: Request, api_key: ApiKey = "") -> None:
    if not api_key or not _is_admin(api_key):
        raise _refuse(request)


async def project_dependency(
    request: Request,
    api_key: ApiKey = "",
    chosen: Annotated[str, Header(alias="X-PROJECT", max_length=40)] = "",
) -> Project:
    """
    The key says which project it is. Only who takes care of all of them can choose one,
    and a project that tries to is still itself.
    """
    if not api_key:
        raise _refuse(request)
    if _is_admin(api_key):
        project = await ProjectService.get(chosen)
        if not project:
            raise NotFoundException()
        return project
    project = await ProjectService.of_key(api_key)
    if not project:
        raise _refuse(request)
    # A refused refund would keep the credit of something that never happened
    if not request.url.path.endswith("/refund"):
        PROJECT.consume(project.id)
    return project


CurrentProject = Annotated[Project, Depends(project_dependency)]


def credits_dependency(project: CurrentProject) -> CreditService:
    return CreditService(project)


Credits = Annotated[CreditService, Depends(credits_dependency)]
OwnerId = Annotated[Name, Path()]
