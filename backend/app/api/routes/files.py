from fastapi import APIRouter, Depends, HTTPException

from ...api.deps import get_database, get_settings, require_auth
from ...config import Settings
from ...database import Database
from ...models import FileScanRequest, OrganizePreviewRequest
from ...services.audit import write_event
from ...tools.files import ToolError, discover_files, find_duplicates, organize_preview

router = APIRouter()


def _tool_result(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except ToolError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=422, detail=f"File scan failed: {type(exc).__name__}") from exc


@router.post("/files/discover")
def discover(
    body: FileScanRequest,
    _: str = Depends(require_auth),
    settings: Settings = Depends(get_settings),
    database: Database = Depends(get_database),
) -> dict:
    result = _tool_result(discover_files, settings, body.path, root=body.root)
    write_event(database, "files.discovered", body.root, body.path, {"file_count": result["file_count"], "truncated": result["truncated"]})
    return result


@router.post("/files/scan")
def scan_duplicates(
    body: FileScanRequest,
    _: str = Depends(require_auth),
    settings: Settings = Depends(get_settings),
    database: Database = Depends(get_database),
) -> dict:
    result = _tool_result(find_duplicates, settings, body.path, root=body.root)
    write_event(database, "files.duplicates_scanned", body.root, body.path, {"duplicate_groups": len(result["duplicate_groups"]), "files_scanned": result["files_scanned"]})
    return result


@router.post("/files/organize-preview")
def preview_organization(
    body: OrganizePreviewRequest,
    _: str = Depends(require_auth),
    settings: Settings = Depends(get_settings),
    database: Database = Depends(get_database),
) -> dict:
    result = _tool_result(organize_preview, settings, body.path, root=body.root)
    write_event(database, "files.organization_previewed", body.root, body.path, {"suggestion_count": result["suggestion_count"], "mutations_performed": False})
    return result
