"""How the project gives and charges credits."""

from fastapi import APIRouter, Query

from src.schemas.project_schema import UsageOut
from src.schemas.rules import Rules, RulesIn, RulesOut
from src.services.rules_service import RulesService
from src.utils.dependencies import Credits, CurrentProject

router = APIRouter()
usage = APIRouter()


@usage.get("")
async def get_usage(credits: Credits, days: int = Query(30, ge=1, le=366)) -> UsageOut:
    """What was used each day, and what it cost."""
    return await credits.usage(days)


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
    arrives after. Without `metered` or `session_allowance` they stay as they are, so that
    who doesn't know about them can't turn them off.
    """
    rules = Rules(**new.model_dump(exclude={"changed_by"}))
    unknown = {"metered", "session_allowance"} - new.model_fields_set
    if unknown:
        now = await RulesService.current(project)
        rules = rules.model_copy(update={key: getattr(now, key) for key in unknown})
    await RulesService.change(project, rules, new.changed_by)
    return await get_rules(project, credits)
