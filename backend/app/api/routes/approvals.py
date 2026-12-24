from fastapi import APIRouter, Depends, HTTPException

from ...api.deps import get_approval_manager, get_scheduler, require_auth
from ...scheduler.background import BackgroundTaskScheduler
from ...services.approval_manager import ApprovalError, ApprovalManager

router = APIRouter()


def _translate(exc: ApprovalError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/approvals")
def pending_approvals(_: str = Depends(require_auth), manager: ApprovalManager = Depends(get_approval_manager)) -> list[dict]:
    return manager.list_pending()


@router.post("/actions/{action_id}/approve")
def approve_action(action_id: str, _: str = Depends(require_auth), manager: ApprovalManager = Depends(get_approval_manager)) -> dict:
    try:
        return manager.approve(action_id)
    except ApprovalError as exc:
        raise _translate(exc) from exc


@router.post("/actions/{action_id}/reject")
def reject_action(action_id: str, _: str = Depends(require_auth), manager: ApprovalManager = Depends(get_approval_manager)) -> dict:
    try:
        return manager.reject(action_id)
    except ApprovalError as exc:
        raise _translate(exc) from exc


@router.post("/actions/{action_id}/execute")
def execute_approved_action(
    action_id: str,
    _: str = Depends(require_auth),
    manager: ApprovalManager = Depends(get_approval_manager),
    scheduler: BackgroundTaskScheduler = Depends(get_scheduler),
) -> dict:
    try:
        result = manager.execute(action_id)
    except ApprovalError as exc:
        raise _translate(exc) from exc
    scheduler.submit_task(result["task_id"])
    return result
