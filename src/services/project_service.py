from datetime import UTC, datetime

from fastapi_async_sqlalchemy import db
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.config.env import Config
from src.config.projects import Project, find_project, hash_key, new_key
from src.database.models.credit_model import EntryModel
from src.database.models.project_model import ProjectKeyModel, ProjectModel
from src.exceptions.http_exceptions import NotFoundException, TakenException
from src.schemas.project_schema import KeyOut, NewKeyOut, ProjectOut
from src.services.credit_service import CreditService
from src.services.rules_service import RulesService


class ProjectService:
    @staticmethod
    async def of_key(key: str) -> Project | None:
        """The one that has this key. The ones in the settings need no database."""
        if known := find_project(Config.PROJECTS, key):
            return known
        slug = await db.session.scalar(
            select(ProjectKeyModel.project).where(
                ProjectKeyModel.key_sha256 == hash_key(key),
                ProjectKeyModel.revoked_at.is_(None),
            )
        )
        return await ProjectService.get(slug) if slug else None

    @staticmethod
    async def get(slug: str) -> Project | None:
        for project in Config.PROJECTS:
            if project.id == slug:
                return project
        found = await db.session.scalar(
            select(ProjectModel.slug).where(ProjectModel.slug == slug)
        )
        return Project(id=found) if found else None

    @staticmethod
    async def all() -> list[ProjectOut]:
        in_settings = [project.id for project in Config.PROJECTS]
        added = await db.session.scalars(select(ProjectModel.slug))
        slugs = sorted({*in_settings, *added.all()})
        keys: dict[str, list[KeyOut]] = {}
        for key in await db.session.scalars(
            select(ProjectKeyModel)
            .where(ProjectKeyModel.revoked_at.is_(None))
            .order_by(ProjectKeyModel.id)
        ):
            keys.setdefault(key.project, []).append(KeyOut.model_validate(key))
        owners = dict(
            (
                await db.session.execute(
                    select(
                        EntryModel.project, func.count(EntryModel.owner.distinct())
                    ).group_by(EntryModel.project)
                )
            )
            .tuples()
            .all()
        )
        found = []
        for slug in slugs:
            project = await ProjectService.get(slug)
            rules = await RulesService.current(project)
            found.append(
                ProjectOut(
                    id=slug,
                    in_settings=slug in in_settings,
                    keys=keys.get(slug, []),
                    owners=owners.get(slug, 0),
                    used_today=await CreditService(project).used_today(rules),
                )
            )
        return found

    @staticmethod
    async def add(slug: str, by: str) -> NewKeyOut:
        if await ProjectService.get(slug):
            raise TakenException()
        try:
            await ProjectModel.new(slug=slug, created_by=by)
        except IntegrityError:
            # Someone else did it at the same time
            raise TakenException() from None
        return await ProjectService.add_key(slug, by)

    @staticmethod
    async def add_key(slug: str, by: str) -> NewKeyOut:
        """Another one, so that a project can change its key without stopping."""
        key = new_key()
        line = await ProjectKeyModel.new(
            project=slug, key_sha256=hash_key(key), created_by=by
        )
        known = KeyOut.model_validate(line)
        return NewKeyOut(**known.model_dump(), key=key)

    @staticmethod
    async def revoke_key(slug: str, id: int, by: str) -> None:
        key = await ProjectKeyModel.get(id=id, project=slug, revoked_at=None)
        if not key:
            raise NotFoundException()
        now = datetime.now(UTC).replace(tzinfo=None)
        await key.update(revoked_by=by, revoked_at=now)
