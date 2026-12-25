from typing import Annotated

from fastapi import Depends, Header, Path, Request

from src.config.env import Config
from src.config.projects import Project, find_project
from src.exceptions.http_exceptions import CredentialsException
from src.schemas.rules import Name
from src.services.credit_service import CreditService
from src.utils.rate_limits import PROJECT, WRONG_KEYS, address_of


def project_dependency(
    request: Request, api_key: str = Header("", alias="API-KEY")
) -> Project:
    """The key is the only thing that says which project it is."""
    project = find_project(Config.PROJECTS, api_key) if api_key else None
    if not project:
        WRONG_KEYS.consume(address_of(request))
        raise CredentialsException()
    # A refused refund would keep the credit of something that never happened
    if not request.url.path.endswith("/refund"):
        PROJECT.consume(project.id)
    return project


CurrentProject = Annotated[Project, Depends(project_dependency)]


def credits_dependency(project: CurrentProject) -> CreditService:
    return CreditService(project)


Credits = Annotated[CreditService, Depends(credits_dependency)]
OwnerId = Annotated[Name, Path()]
