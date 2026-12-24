from fastapi import APIRouter

from . import approvals, dashboard, files, memories, reminders, system, tasks, workspaces

api_router = APIRouter(prefix="/api/v1")
for route_module in (system, tasks, approvals, files, memories, reminders, dashboard, workspaces):
    api_router.include_router(route_module.router)
