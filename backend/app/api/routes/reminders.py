from fastapi import APIRouter, Depends, HTTPException

from ...api.deps import get_reminder_manager, require_auth
from ...services.reminder_manager import ReminderError, ReminderManager

router = APIRouter()


@router.get("/reminders")
def list_reminders(_: str = Depends(require_auth), manager: ReminderManager = Depends(get_reminder_manager)) -> list[dict]:
    return manager.list_reminders()


@router.post("/reminders/{reminder_id}/acknowledge")
def acknowledge_reminder(
    reminder_id: str,
    _: str = Depends(require_auth),
    manager: ReminderManager = Depends(get_reminder_manager),
) -> dict:
    try:
        return manager.acknowledge(reminder_id)
    except ReminderError as exc:
        status_code = 404 if str(exc) == "Reminder not found" else 409
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
