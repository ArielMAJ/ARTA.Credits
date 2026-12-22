from fastapi_async_sqlalchemy import db
from sqlalchemy import select

from src.config.env import Config
from src.database.models.settings_model import SettingsModel
from src.schemas.credit_schema import SettingsOut


class SettingsService:
    """Read every time, so a change applies to the next request of every instance."""

    @staticmethod
    async def current() -> SettingsOut:
        result = await db.session.execute(
            select(SettingsModel.starting_credits)
            .order_by(SettingsModel.id.desc())
            .limit(1)
        )
        changed = result.scalar_one_or_none()
        return SettingsOut(
            starting_credits=Config.STARTING_CREDITS if changed is None else changed,
            default_starting_credits=Config.STARTING_CREDITS,
        )

    @staticmethod
    async def change(admin_id: int, starting_credits: int) -> None:
        await SettingsModel.new(changed_by=admin_id, starting_credits=starting_credits)
