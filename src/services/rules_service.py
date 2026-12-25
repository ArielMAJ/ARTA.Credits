from fastapi_async_sqlalchemy import db
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on

from src.config.projects import Project
from src.database.models.credit_model import OwnerRulesModel, RulesModel
from src.schemas.rules import OwnerRules, Rules


class RulesService:
    """Read every time, so a change applies to the next request of every instance."""

    @staticmethod
    async def current(project: Project) -> Rules:
        changed = await db.session.scalar(
            select(RulesModel.values)
            .where(RulesModel.project == project.id)
            .order_by(RulesModel.id.desc())
            .limit(1)
        )
        return project.rules if changed is None else Rules(**changed)

    @staticmethod
    async def change(project: Project, rules: Rules, changed_by: str) -> None:
        await RulesModel.new(
            project=project.id, changed_by=changed_by, values=rules.model_dump()
        )

    @staticmethod
    async def of_owners(project: Project, owners: list[str]) -> dict[str, OwnerRules]:
        """Only the ones that have something of their own."""
        rows = await db.session.scalars(
            select(OwnerRulesModel)
            .where(
                OwnerRulesModel.project == project.id, OwnerRulesModel.owner.in_(owners)
            )
            .ext(distinct_on(OwnerRulesModel.owner))
            .order_by(OwnerRulesModel.owner, OwnerRulesModel.id.desc())
        )
        return {row.owner: OwnerRules.model_validate(row) for row in rows}

    @staticmethod
    async def change_owner(
        project: Project, owner: str, rules: OwnerRules, changed_by: str
    ) -> None:
        await OwnerRulesModel.new(
            project=project.id,
            owner=owner,
            changed_by=changed_by,
            **rules.model_dump(),
        )
