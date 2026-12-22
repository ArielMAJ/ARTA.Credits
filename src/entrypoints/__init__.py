from fastapi.routing import APIRouter

from src.entrypoints import account, admin, run

router = APIRouter()
router.include_router(account.router, prefix="/me", tags=["Account"])
router.include_router(run.router, prefix="/runs", tags=["Runs"])
router.include_router(admin.router, tags=["Admin"])

__all__ = ["router"]
