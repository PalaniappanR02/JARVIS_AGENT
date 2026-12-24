from fastapi import APIRouter, Depends, HTTPException, Response, status

from ...api.deps import get_workspace_manager, require_auth
from ...models import CreateWorkspaceProgressRequest, UpdateWorkspaceProgressRequest
from ...services.workspace_manager import WorkspaceManager
from ...workspaces import list_workspaces

router = APIRouter()


@router.get("/workspaces")
def read_workspaces(_: str = Depends(require_auth)) -> list[dict]:
    return list_workspaces()


@router.get("/workspaces/{workspace_id}/progress")
def list_workspace_progress(
    workspace_id: str,
    _: str = Depends(require_auth),
    manager: WorkspaceManager = Depends(get_workspace_manager),
) -> list[dict]:
    try:
        return manager.list_progress(workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/workspaces/{workspace_id}/progress", status_code=status.HTTP_201_CREATED)
def create_workspace_progress(
    workspace_id: str,
    body: CreateWorkspaceProgressRequest,
    _: str = Depends(require_auth),
    manager: WorkspaceManager = Depends(get_workspace_manager),
) -> dict:
    try:
        return manager.create_progress(workspace_id, body.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/workspaces/{workspace_id}/progress/{item_id}")
def update_workspace_progress(
    workspace_id: str,
    item_id: str,
    body: UpdateWorkspaceProgressRequest,
    _: str = Depends(require_auth),
    manager: WorkspaceManager = Depends(get_workspace_manager),
) -> dict:
    try:
        updated = manager.update_progress(workspace_id, item_id, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Workspace progress item not found")
    return updated


@router.delete("/workspaces/{workspace_id}/progress/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace_progress(
    workspace_id: str,
    item_id: str,
    _: str = Depends(require_auth),
    manager: WorkspaceManager = Depends(get_workspace_manager),
) -> Response:
    try:
        deleted = manager.delete_progress(workspace_id, item_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Workspace progress item not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
