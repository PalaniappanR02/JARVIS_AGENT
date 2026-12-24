from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import api_router
from .config import Settings, load_settings
from .database import Database
from .instance_lock import DataDirectoryLock
from .logging_config import configure_logging
from .scheduler.background import BackgroundTaskScheduler
from .services.approval_manager import ApprovalManager
from .services.memory_manager import MemoryManager
from .services.task_manager import TaskManager
from .services.reminder_manager import ReminderManager
from .services.workspace_manager import WorkspaceManager

logger = logging.getLogger("jarvis.api")


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or load_settings()
    configure_logging(config.data_dir)
    database = Database(config)
    instance_lock = DataDirectoryLock(config.data_dir)
    task_manager = TaskManager(database, config)
    scheduler = BackgroundTaskScheduler(database, config, workers=2)
    approval_manager = ApprovalManager(database, config, task_manager)
    memory_manager = MemoryManager(database)
    reminder_manager = ReminderManager(database)
    workspace_manager = WorkspaceManager(database)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        instance_lock.acquire()
        try:
            database.initialize()
            scheduler.recover()
            logger.info("JARVIS API started on loopback; automatic startup is not configured")
            yield
        finally:
            try:
                scheduler.close()
            finally:
                instance_lock.release()
                logger.info("JARVIS API stopped")

    app = FastAPI(title="JARVIS local API", version="0.3.0", lifespan=lifespan)
    app.state.settings = config
    app.state.database = database
    app.state.task_manager = task_manager
    app.state.scheduler = scheduler
    app.state.approval_manager = approval_manager
    app.state.memory_manager = memory_manager
    app.state.reminder_manager = reminder_manager
    app.state.workspace_manager = workspace_manager
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        response = await call_next(request)
        logger.info("%s %s -> %s", request.method, request.url.path, response.status_code)
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.exception("Unhandled request error for %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal JARVIS error; see the local log for details."})

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "jarvis-local-api"}

    app.include_router(api_router)
    return app


app = create_app()
