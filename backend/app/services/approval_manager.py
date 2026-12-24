from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from ..config import Settings
from ..database import Database
from ..services.audit import utc_now, write_event
from ..services.permissions import action_digest, approval_required, is_expired
from ..tools.registry import run_action, verify_action
from .task_manager import TaskManager


@dataclass
class ApprovalError(Exception):
    status_code: int
    detail: str


class ApprovalManager:
    def __init__(self, database: Database, settings: Settings, tasks: TaskManager):
        self.database = database
        self.settings = settings
        self.tasks = tasks

    def list_pending(self) -> list[dict]:
        expired_rows = []
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT p.action_id, p.expires_at, a.task_id FROM approvals p JOIN actions a ON a.id = p.action_id "
                "WHERE p.status IN ('pending', 'approved')"
            ).fetchall()
            for row in rows:
                if is_expired(row["expires_at"]):
                    now = utc_now()
                    changed = connection.execute(
                        "UPDATE approvals SET status = 'expired', decided_at = ? WHERE action_id = ? AND status IN ('pending', 'approved')",
                        (now, row["action_id"]),
                    ).rowcount
                    if changed == 1:
                        connection.execute(
                            "UPDATE actions SET status = 'expired', completed_at = ? WHERE id = ? AND status IN ('pending_approval', 'approved')",
                            (now, row["action_id"]),
                        )
                        expired_rows.append((row["action_id"], row["task_id"]))
            pending = connection.execute(
                "SELECT a.*, p.status AS approval_status, p.expires_at, p.decided_at, "
                "t.request_text, t.plan_summary "
                "FROM approvals p JOIN actions a ON a.id = p.action_id "
                "JOIN tasks t ON t.id = a.task_id WHERE p.status = 'pending' "
                "ORDER BY p.requested_at ASC"
            ).fetchall()
        for action_id, task_id in expired_rows:
            write_event(self.database, "approval.expired", "action", action_id)
            self.tasks.refresh_task_status(task_id)
        return [{
            "id": row["id"], "action_id": row["id"], "task_id": row["task_id"],
            "task_request": row["request_text"], "task_summary": row["plan_summary"],
            "kind": row["kind"], "args": json.loads(row["args_json"]),
            "description": row["description"], "rationale": row["rationale"], "status": row["status"],
            "attempt_count": row["attempt_count"], "max_attempts": row["max_attempts"],
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "verification": json.loads(row["verification_json"]) if row["verification_json"] else None,
            "approval": {"status": row["approval_status"], "expires_at": row["expires_at"], "decided_at": row["decided_at"]},
        } for row in pending]

    def approve(self, action_id: str) -> dict:
        now = utc_now()
        expired = False
        task_id = ""
        with self.database.connect() as connection:
            action = connection.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
            if action is None:
                raise ApprovalError(404, "Action not found")
            if not approval_required(action["kind"]):
                raise ApprovalError(409, "This action does not require approval")
            approval = connection.execute("SELECT * FROM approvals WHERE action_id = ?", (action_id,)).fetchone()
            if approval is None or approval["status"] != "pending" or action["status"] != "pending_approval":
                raise ApprovalError(409, "Action is not awaiting approval")
            if is_expired(approval["expires_at"]):
                changed = connection.execute(
                    "UPDATE approvals SET status = 'expired', decided_at = ? WHERE action_id = ? AND status = 'pending'",
                    (now, action_id),
                ).rowcount
                if changed != 1:
                    raise ApprovalError(409, "Approval state changed; reload the task")
                action_changed = connection.execute(
                    "UPDATE actions SET status = 'expired', completed_at = ? WHERE id = ? AND status = 'pending_approval'",
                    (now, action_id),
                ).rowcount
                if action_changed != 1:
                    raise ApprovalError(409, "Action state changed; reload the task")
                task_id = action["task_id"]
                expired = True
            else:
                args = json.loads(action["args_json"])
                expected = action_digest(action["kind"], args)
                if not secrets.compare_digest(approval["payload_hash"], expected):
                    raise ApprovalError(409, "Action changed; create a new plan")
                changed = connection.execute(
                    "UPDATE approvals SET status = 'approved', decided_at = ? WHERE action_id = ? AND status = 'pending'",
                    (now, action_id),
                ).rowcount
                if changed != 1:
                    raise ApprovalError(409, "Approval state changed; reload the task")
                action_changed = connection.execute(
                    "UPDATE actions SET status = 'approved' WHERE id = ? AND status = 'pending_approval'",
                    (action_id,),
                ).rowcount
                if action_changed != 1:
                    raise ApprovalError(409, "Action state changed; reload the task")
                expiration = approval["expires_at"]
        if expired:
            write_event(self.database, "approval.expired", "action", action_id)
            self.tasks.refresh_task_status(task_id)
            raise ApprovalError(409, "Approval request expired; create a new plan")
        write_event(self.database, "action.approved", "action", action_id, {"expires_at": expiration})
        self.tasks.refresh_task_status(action["task_id"])
        return {"action_id": action_id, "status": "approved", "expires_at": expiration}

    def reject(self, action_id: str) -> dict:
        now = utc_now()
        with self.database.connect() as connection:
            action = connection.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
            if action is None:
                raise ApprovalError(404, "Action not found")
            approval = connection.execute("SELECT * FROM approvals WHERE action_id = ?", (action_id,)).fetchone()
            if approval is None or approval["status"] != "pending" or action["status"] != "pending_approval":
                raise ApprovalError(409, "Action is not awaiting approval")
            changed = connection.execute(
                "UPDATE approvals SET status = 'rejected', decided_at = ? WHERE action_id = ? AND status = 'pending'",
                (now, action_id),
            ).rowcount
            if changed != 1:
                raise ApprovalError(409, "Approval state changed; reload the task")
            action_changed = connection.execute(
                "UPDATE actions SET status = 'rejected', completed_at = ?, checkpoint_json = ? WHERE id = ? AND status = 'pending_approval'",
                (now, json.dumps({"phase": "rejected"}), action_id),
            ).rowcount
            if action_changed != 1:
                raise ApprovalError(409, "Action state changed; reload the task")
            task_id = action["task_id"]
        write_event(self.database, "action.rejected", "action", action_id)
        self.tasks.refresh_task_status(task_id)
        return {"action_id": action_id, "status": "rejected"}

    def execute(self, action_id: str) -> dict:
        task_id = ""
        with self.database.connect() as connection:
            action = connection.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
            if action is None:
                raise ApprovalError(404, "Action not found")
            if not approval_required(action["kind"]):
                raise ApprovalError(409, "Local read-only steps are scheduled automatically")
            approval = connection.execute("SELECT * FROM approvals WHERE action_id = ?", (action_id,)).fetchone()
            if approval is None or approval["status"] != "approved" or action["status"] != "approved":
                raise ApprovalError(409, "Action has no active approval")
            if is_expired(approval["expires_at"]):
                now = utc_now()
                connection.execute(
                    "UPDATE approvals SET status = 'expired', decided_at = ? WHERE action_id = ? AND status = 'approved'",
                    (now, action_id),
                )
                connection.execute("UPDATE actions SET status = 'expired', completed_at = ? WHERE id = ? AND status = 'approved'", (now, action_id))
                task_id = action["task_id"]
                expired = True
            else:
                args = json.loads(action["args_json"])
                expected = action_digest(action["kind"], args)
                if not secrets.compare_digest(approval["payload_hash"], expected):
                    raise ApprovalError(409, "Approved action payload no longer matches")
                now = utc_now()
                changed = connection.execute(
                    "UPDATE actions SET status = 'running', attempt_count = attempt_count + 1, started_at = ?, checkpoint_json = ? "
                    "WHERE id = ? AND status = 'approved'",
                    (now, json.dumps({"phase": "running_after_approval", "started_at": now}), action_id),
                ).rowcount
                if changed != 1:
                    raise ApprovalError(409, "Action is not in an executable state")
                connection.execute("UPDATE approvals SET status = 'consumed' WHERE action_id = ? AND status = 'approved'", (action_id,))
                task_id = action["task_id"]
                kind = action["kind"]
                request_args: dict[str, Any] = args
                expired = False
        if expired:
            write_event(self.database, "approval.expired", "action", action_id)
            self.tasks.refresh_task_status(task_id)
            raise ApprovalError(409, "Approval expired; create a new plan")

        write_event(self.database, "step.started", "action", action_id, {"kind": kind, "approved": True})
        try:
            result = run_action(self.settings, kind, request_args)
            verification = verify_action(self.settings, kind, request_args, result)
            state = "succeeded" if verification.get("status") == "passed" else "failed"
            if state != "succeeded":
                result = {"error": "Verification did not pass", "result": result}
        except Exception as exc:
            result = {"error": str(exc)[:500], "error_type": type(exc).__name__}
            verification = {"status": "not_passed", "error": str(exc)[:300], "checked_at": utc_now()}
            state = "failed"
        completed_at = utc_now()
        checkpoint = {"phase": "completed" if state == "succeeded" else "failed", "attempt": 1, "completed_at": completed_at}
        with self.database.connect() as connection:
            connection.execute(
                "UPDATE actions SET status = ?, result_json = ?, verification_json = ?, checkpoint_json = ?, completed_at = ? WHERE id = ? AND status = 'running'",
                (state, json.dumps(result, ensure_ascii=False), json.dumps(verification, ensure_ascii=False), json.dumps(checkpoint), completed_at, action_id),
            )
        write_event(self.database, "step.verified" if state == "succeeded" else "step.failed", "action", action_id, {"kind": kind, "status": state, "approved": True})
        self.tasks.refresh_task_status(task_id)
        return {"action_id": action_id, "task_id": task_id, "status": state, "result": result, "verification": verification}
