from fastapi import APIRouter, Depends

from ...api.deps import get_database, get_settings, require_auth
from ...config import Settings
from ...database import Database
from ...integrations.browser import browser_status
from ...integrations.ollama import check_ollama
from ...services.audit import write_event
from ...tools.registry import filesystem_capability_status
from ...tools.system import get_system_status

router = APIRouter()


@router.get("/system/status")
def system_status(
    _: str = Depends(require_auth),
    settings: Settings = Depends(get_settings),
    database: Database = Depends(get_database),
) -> dict:
    result = get_system_status()
    browser = browser_status(settings)
    result["browser_foundation"] = {
        "status": "disabled" if not browser["public_page_read_enabled"] else ("ready" if browser["chromium_installed"] else "unavailable"),
        "available": browser["chromium_installed"],
        "public_page_read_enabled": browser["public_page_read_enabled"],
        "automation_enabled": browser["automation_enabled"],
        "reason": browser["reason"],
    }
    filesystem = filesystem_capability_status()
    result["filesystem_foundation"] = {
        "status": "ready" if filesystem["enabled"] else "disabled",
        **filesystem,
        "available": filesystem["enabled"],
    }
    write_event(database, "system.status.read", "system", "local")
    return result


@router.get("/ollama/status")
def ollama_status(_: str = Depends(require_auth), settings: Settings = Depends(get_settings)) -> dict:
    return check_ollama(settings)
