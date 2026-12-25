"""How the project gives and charges credits."""

from fastapi import APIRouter

from src.schemas.rules import Rules, RulesIn, RulesOut
from src.services.rules_service import RulesService
from src.utils.dependencies import Credits, CurrentProject

router = APIRouter()


@router.get("")
async def get_rules(project: CurrentProject, credits: Credits) -> RulesOut:
    rules = await RulesService.current(project)
    return RulesOut(
        **rules.model_dump(),
        defaults=project.rules,
        used_today=await credits.used_today(rules),
    )


@router.put("")
async def change_rules(
    project: CurrentProject, credits: Credits, new: RulesIn
) -> RulesOut:
    """
    Replaces all of them, from the next request on. New first credits are only for who
    arrives after.
    """
    rules = Rules(**new.model_dump(exclude={"changed_by"}))
    await RulesService.change(project, rules, new.changed_by)
    return await get_rules(project, credits)
