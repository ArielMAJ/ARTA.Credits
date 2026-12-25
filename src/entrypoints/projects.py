"""For who takes care of all the projects, with a key that no project has."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from src.exceptions.http_exceptions import NotFoundException
from src.schemas.project_schema import (
    ByIn,
    NewKeyOut,
    ProjectId,
    ProjectIn,
    ProjectOut,
)
from src.services.project_service import ProjectService
from src.utils.dependencies import admin_dependency

router = APIRouter(dependencies=[Depends(admin_dependency)])


async def _known(project: Annotated[ProjectId, Path()]) -> str:
    found = await ProjectService.get(project)
    if not found:
        raise NotFoundException()
    return found.id


Known = Annotated[str, Depends(_known)]


@router.get("")
async def get_projects() -> list[ProjectOut]:
    return await ProjectService.all()


@router.post("", status_code=201)
async def add_project(new: ProjectIn) -> NewKeyOut:
    """Answers its first key, which can't be seen again."""
    return await ProjectService.add(new.id, new.by)


@router.post("/{project}/keys", status_code=201)
async def add_key(project: Known, new: ByIn) -> NewKeyOut:
    return await ProjectService.add_key(project, new.by)


@router.post("/{project}/keys/{key_id}/revoke", status_code=204)
async def revoke_key(project: Known, key_id: int, by: ByIn) -> None:
    """The next request with this key is refused."""
    await ProjectService.revoke_key(project, key_id, by.by)
