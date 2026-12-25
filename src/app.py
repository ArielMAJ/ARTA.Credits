from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi_async_sqlalchemy import SQLAlchemyMiddleware
from loguru import logger

from src.config.env import Config
from src.config.loguru import logger_config
from src.entrypoints import monitoring, projects, router
from src.middleware.logger_middleware import LoggerMiddleware
from src.utils.dependencies import project_dependency

logger.configure(**logger_config())


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("starting up")
    if not Config.PROJECTS and not Config.ADMIN_KEYS_SHA256:
        logger.error(
            "PROJECTS and ADMIN_KEYS_SHA256 are missing, so nobody can use this service"
        )
    yield
    logger.info("shutting down")


def get_app() -> FastAPI:
    """
    Get FastAPI application.

    This is the main constructor of an application.

    :return: application.
    """
    # Only other services call this one, never a browser, so it has no CORS headers.
    # The documentation is only for development.
    _app = FastAPI(
        openapi_url="/openapi.json" if Config.ENABLE_DOCS else None,
        title="ARTA.Credits",
        description="Credits and limits of use, for any project.",
        lifespan=lifespan,
    )

    _app.add_middleware(
        SQLAlchemyMiddleware,
        db_url=Config.DATABASE.DB_URL,
        engine_args=Config.DATABASE.ENGINE_ARGS,
        commit_on_exit=True,
    )
    _app.add_middleware(
        LoggerMiddleware,
        logger=logger,
    )
    _app.include_router(monitoring.router, tags=["Monitoring"])
    _app.include_router(
        router=router,
        dependencies=[Depends(project_dependency)],
    )
    _app.include_router(projects.router, prefix="/projects", tags=["Projects"])

    return _app
