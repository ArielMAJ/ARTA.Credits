from fastapi.routing import APIRouter

from src.entrypoints import first_version, owners, rules, uses

router = APIRouter()
router.include_router(uses.router, prefix="/uses", tags=["Uses"])
router.include_router(owners.router, prefix="/owners", tags=["Owners"])
router.include_router(rules.router, prefix="/rules", tags=["Rules"])
router.include_router(rules.usage, prefix="/usage", tags=["Rules"])
router.include_router(first_version.router, tags=["First version"])

__all__ = ["router"]
