from fastapi import APIRouter, Depends, Query

from ...api.deps import get_database, get_settings, require_auth
from ...config import Settings
from ...database import Database
from ...integrations.browser import browser_status
from ...integrations.ollama import check_ollama
from ...services.audit import list_events
from ...services.settings_manager import public_settings
from ...tools.registry import filesystem_capability_status

router = APIRouter()


@router.get("/activity")
def activity(
    limit: int = Query(default=50, ge=1, le=200),
    _: str = Depends(require_auth),
    database: Database = Depends(get_database),
) -> list[dict]:
    return list_events(database, limit)


@router.get("/settings")
def settings_view(_: str = Depends(require_auth), settings: Settings = Depends(get_settings)) -> dict:
    return public_settings(settings)


@router.get("/integrations")
def integrations_view(_: str = Depends(require_auth), settings: Settings = Depends(get_settings)) -> dict:
    return {
        "ollama": check_ollama(settings),
        "browser": browser_status(settings),
        "filesystem": filesystem_capability_status(),
        "telegram": {"enabled": False, "configured": False, "reason": "Telegram delivery is not enabled in this MVP."},
    }
