from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError

from ...api.deps import get_scheduler, get_task_manager, require_auth
from ...models import CreateTaskRequest
from ...scheduler.background import BackgroundTaskScheduler
from ...services.task_manager import TaskManager

router = APIRouter()


@router.get("/tasks")
def list_tasks(
    limit: int = Query(default=20, ge=1, le=50),
    _: str = Depends(require_auth),
    manager: TaskManager = Depends(get_task_manager),
) -> list[dict]:
    return manager.list_tasks(limit)


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    body: CreateTaskRequest,
    _: str = Depends(require_auth),
    manager: TaskManager = Depends(get_task_manager),
    scheduler: BackgroundTaskScheduler = Depends(get_scheduler),
) -> dict:
    try:
        task, _ = manager.create_task(body)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Planner returned an invalid plan: {exc}") from exc
    scheduler.submit_task(task["id"])
    return manager.get_task(task["id"])


@router.post("/tasks/{task_id}/resume-planning")
def resume_planning(
    task_id: str,
    _: str = Depends(require_auth),
    manager: TaskManager = Depends(get_task_manager),
    scheduler: BackgroundTaskScheduler = Depends(get_scheduler),
) -> dict:
    try:
        task = manager.resume_planning(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    scheduler.submit_task(task_id)
    return task


@router.get("/tasks/{task_id}")
def read_task(
    task_id: str,
    _: str = Depends(require_auth),
    manager: TaskManager = Depends(get_task_manager),
) -> dict:
    task = manager.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/actions/{action_id}/run")
def run_read_only_action(
    action_id: str,
    _: str = Depends(require_auth),
    scheduler: BackgroundTaskScheduler = Depends(get_scheduler),
) -> dict:
    try:
        return scheduler.schedule_read_only(action_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/chat/messages")
def list_chat_messages(
    limit: int = Query(default=100, ge=1, le=500),
    _: str = Depends(require_auth),
    manager: TaskManager = Depends(get_task_manager),
) -> list[dict]:
    with manager.database.connect() as connection:
        rows = connection.execute(
            "SELECT id, task_id, role, content, created_at FROM chat_messages ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]
