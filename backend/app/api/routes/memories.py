from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ...api.deps import get_memory_manager, require_auth
from ...models import CreateMemoryRequest, UpdateMemoryRequest
from ...services.memory_manager import MemoryManager

router = APIRouter()


@router.get("/memories")
def list_memories(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    workspace_id: str | None = Query(default=None, max_length=60),
    _: str = Depends(require_auth),
    manager: MemoryManager = Depends(get_memory_manager),
) -> list[dict]:
    try:
        return manager.list(q, limit, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/memories", status_code=status.HTTP_201_CREATED)
def create_memory(
    body: CreateMemoryRequest,
    _: str = Depends(require_auth),
    manager: MemoryManager = Depends(get_memory_manager),
) -> dict:
    return manager.create(body.key, body.value, body.scope, body.workspace_id)


@router.patch("/memories/{memory_id}")
def update_memory(
    memory_id: str,
    body: UpdateMemoryRequest,
    _: str = Depends(require_auth),
    manager: MemoryManager = Depends(get_memory_manager),
) -> dict:
    try:
        updated = manager.update(memory_id, body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return updated


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    _: str = Depends(require_auth),
    manager: MemoryManager = Depends(get_memory_manager),
) -> Response:
    if not manager.delete(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
