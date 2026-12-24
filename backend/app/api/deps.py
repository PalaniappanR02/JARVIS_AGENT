from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def require_auth(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A JARVIS bearer token is required")
    settings = request.app.state.settings
    if not secrets.compare_digest(credentials.credentials, settings.api_token):
        raise HTTPException(status_code=401, detail="Invalid JARVIS bearer token")
    return "local_user"


def get_database(request: Request):
    return request.app.state.database


def get_settings(request: Request):
    return request.app.state.settings


def get_task_manager(request: Request):
    return request.app.state.task_manager


def get_scheduler(request: Request):
    return request.app.state.scheduler


def get_approval_manager(request: Request):
    return request.app.state.approval_manager


def get_memory_manager(request: Request):
    return request.app.state.memory_manager


def get_reminder_manager(request: Request):
    return request.app.state.reminder_manager


def get_workspace_manager(request: Request):
    return request.app.state.workspace_manager
