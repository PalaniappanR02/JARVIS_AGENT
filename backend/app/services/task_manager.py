from __future__ import annotations

import json
import logging
from typing import Any
from uuid import uuid4

from ..config import Settings
from ..database import Database
from ..models import CreateTaskRequest, PlanProposal
from ..services.audit import utc_now, write_event
from ..services.permissions import action_digest, approval_required, expires_at
from ..services.planner import create_plan
from ..tools.registry import DisabledActionError, validate_action


def _decode(value: str | None, default: Any = None) -> Any:
    return default if value is None else json.loads(value)


class TaskManager:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings

    def create_task(self, body: CreateTaskRequest) -> tuple[dict, list[str]]:
        task_id = str(uuid4())
        now = utc_now()
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO tasks(id, request_text, plan_summary, workspace_id, status, created_at, updated_at, checkpoint_json) "
                "VALUES (?, ?, '', ?, 'planning', ?, ?, ?)",
                (task_id, body.request, body.workspace_id, now, now, json.dumps({"phase": "planning", "completed_steps": []})),
            )
            connection.execute(
                "INSERT INTO chat_messages(id, task_id, role, content, created_at) VALUES (?, ?, 'user', ?, ?)",
                (str(uuid4()), task_id, body.request, now),
            )
        write_event(self.database, "task.planning_started", "task", task_id)
        self._apply_plan(task_id)
        return self.get_task(task_id), []

    def resume_planning(self, task_id: str) -> dict:
        with self.database.connect() as connection:
            row = connection.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError("Task not found")
            if row["status"] not in {"planning", "planning_interrupted", "planning_failed"}:
                raise RuntimeError("Task is not waiting for a planning retry")
            existing = connection.execute("SELECT COUNT(*) AS count FROM actions WHERE task_id = ?", (task_id,)).fetchone()["count"]
            if existing:
                raise RuntimeError("A persisted plan already exists; it will resume from its checkpoint")
        self._apply_plan(task_id)
        return self.get_task(task_id)

    def _apply_plan(self, task_id: str) -> None:
        with self.database.connect() as connection:
            task = connection.execute("SELECT request_text, workspace_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if task is None:
                return
            if task["workspace_id"]:
                memories = connection.execute(
                    "SELECT key, value, scope FROM memories WHERE workspace_id IS NULL OR workspace_id = ? "
                    "ORDER BY updated_at DESC LIMIT 20",
                    (task["workspace_id"],),
                ).fetchall()
            else:
                memories = connection.execute(
                    "SELECT key, value, scope FROM memories WHERE workspace_id IS NULL ORDER BY updated_at DESC LIMIT 20"
                ).fetchall()
        try:
            memory_context = [dict(memory) for memory in memories]
            if task["workspace_id"]:
                proposal = create_plan(self.settings, task["request_text"], memory_context, workspace_id=task["workspace_id"])
            else:
                proposal = create_plan(self.settings, task["request_text"], memory_context)
            validated = [(item, validate_action(item)) for item in proposal.actions]
        except Exception as exc:
            now = utc_now()
            if isinstance(exc, DisabledActionError):
                message = str(exc)
                summary = message
            else:
                message = "I could not produce a valid plan. Check local Ollama status and choose Resume planning."
                summary = "Planning failed. Check local Ollama status, then choose Resume planning."
            error_type = type(exc).__name__
            logging.error("Planning failed for task %s (%s)", task_id, error_type)
            with self.database.connect() as connection:
                connection.execute(
                    "UPDATE tasks SET plan_summary = ?, status = 'planning_failed', updated_at = ?, "
                    "checkpoint_json = ? WHERE id = ? AND NOT EXISTS (SELECT 1 FROM actions WHERE task_id = ?)",
                    (summary, now, json.dumps({"phase": "planning_failed", "error_type": error_type}), task_id, task_id),
                )
                connection.execute(
                    "INSERT INTO chat_messages(id, task_id, role, content, created_at) VALUES (?, ?, 'assistant', ?, ?)",
                    (str(uuid4()), task_id, message, now),
                )
            write_event(self.database, "task.planning_failed", "task", task_id, {"error_type": error_type})
            return

        now = utc_now()
        clarification = proposal.clarification.strip() if proposal.clarification else None
        first_status = None
        with self.database.connect() as connection:
            existing = connection.execute("SELECT COUNT(*) AS count FROM actions WHERE task_id = ?", (task_id,)).fetchone()["count"]
            if existing:
                return
            if validated:
                first_status = "pending_approval" if approval_required(validated[0][0].kind) else "queued"
                task_status = "awaiting_approval" if first_status == "pending_approval" else "queued"
            elif clarification:
                task_status = "needs_input"
            else:
                task_status = "completed"
            connection.execute(
                "UPDATE tasks SET plan_summary = ?, clarification = ?, status = ?, plan_version = 1, updated_at = ?, checkpoint_json = ? WHERE id = ?",
                (proposal.summary, clarification, task_status, now, json.dumps({"phase": "planned", "completed_steps": [], "current_step": 0}), task_id),
            )
            for ordinal, (item, args) in enumerate(validated):
                action_id = str(uuid4())
                needs_approval = approval_required(item.kind)
                action_status = first_status if ordinal == 0 else "planned"
                connection.execute(
                    "INSERT INTO actions(id, task_id, ordinal, kind, args_json, description, rationale, status, created_at, checkpoint_json) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        action_id, task_id, ordinal, item.kind,
                        json.dumps(args, ensure_ascii=False, sort_keys=True),
                        item.description, item.rationale, action_status, now,
                        json.dumps({"phase": "planned", "ordinal": ordinal}),
                    ),
                )
                if ordinal == 0 and needs_approval:
                    connection.execute(
                        "INSERT INTO approvals(id, action_id, status, payload_hash, requested_at, expires_at) "
                        "VALUES (?, ?, 'pending', ?, ?, ?)",
                        (str(uuid4()), action_id, action_digest(item.kind, args), now, expires_at()),
                    )
            assistant_text = proposal.summary
            if clarification:
                assistant_text = f"{proposal.summary}\n\nClarification needed: {clarification}"
            connection.execute(
                "INSERT INTO chat_messages(id, task_id, role, content, created_at) VALUES (?, ?, 'assistant', ?, ?)",
                (str(uuid4()), task_id, assistant_text, now),
            )
        write_event(self.database, "task.planned", "task", task_id, {"step_count": len(validated), "needs_clarification": bool(clarification)})
        self.refresh_task_status(task_id)

    def get_task(self, task_id: str) -> dict | None:
        with self.database.connect() as connection:
            task = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if task is None:
                return None
            actions = connection.execute(
                "SELECT a.*, p.status AS approval_status, p.expires_at, p.decided_at "
                "FROM actions a LEFT JOIN approvals p ON p.action_id = a.id "
                "WHERE a.task_id = ? ORDER BY a.ordinal",
                (task_id,),
            ).fetchall()
        serialized = []
        for row in actions:
            approval = None
            if row["approval_status"] is not None:
                approval = {"status": row["approval_status"], "expires_at": row["expires_at"], "decided_at": row["decided_at"]}
            serialized.append({
                "id": row["id"], "task_id": row["task_id"], "ordinal": row["ordinal"], "kind": row["kind"],
                "args": _decode(row["args_json"], {}), "description": row["description"],
                "rationale": row["rationale"] or "", "status": row["status"],
                "attempt_count": row["attempt_count"], "max_attempts": row["max_attempts"],
                "next_attempt_at": row["next_attempt_at"],
                "checkpoint": _decode(row["checkpoint_json"]),
                "verification": _decode(row["verification_json"]),
                "result": _decode(row["result_json"]), "created_at": row["created_at"],
                "started_at": row["started_at"], "completed_at": row["completed_at"], "approval": approval,
            })
        return {
            "id": task["id"], "request": task["request_text"], "summary": task["plan_summary"],
            "workspace_id": task["workspace_id"],
            "clarification": task["clarification"], "plan_version": task["plan_version"],
            "checkpoint": _decode(task["checkpoint_json"], {}),
            "status": task["status"], "created_at": task["created_at"], "updated_at": task["updated_at"], "actions": serialized,
        }

    def list_tasks(self, limit: int = 20) -> list[dict]:
        with self.database.connect() as connection:
            ids = connection.execute("SELECT id FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self.get_task(row["id"]) for row in ids]

    def refresh_task_status(self, task_id: str) -> None:
        with self.database.connect() as connection:
            task = connection.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if task is None:
                return
            rows = connection.execute("SELECT id, ordinal, kind, status FROM actions WHERE task_id = ? ORDER BY ordinal", (task_id,)).fetchall()
            states = [row["status"] for row in rows]
            completed = [row["ordinal"] for row in rows if row["status"] == "succeeded"]
            current = next((row["ordinal"] for row in rows if row["status"] != "succeeded"), None)
            if not rows:
                status = task["status"] if task["status"] in {"planning", "planning_interrupted", "planning_failed", "needs_input", "completed"} else "completed"
            elif "running" in states:
                status = "running"
            elif "queued" in states:
                status = "queued"
            elif "retry_wait" in states:
                status = "retry_wait"
            elif "pending_approval" in states or "approved" in states:
                status = "awaiting_approval"
            elif "needs_review" in states:
                status = "needs_review"
            elif "failed" in states:
                status = "failed"
            elif "rejected" in states or "expired" in states:
                status = "blocked"
            elif all(state == "succeeded" for state in states):
                status = "completed"
            elif "planned" in states:
                status = "planned"
            else:
                status = "blocked"
            checkpoint = {
                "phase": status,
                "completed_steps": completed,
                "current_step": current,
                "step_count": len(rows),
                "updated_at": utc_now(),
            }
            connection.execute(
                "UPDATE tasks SET status = ?, updated_at = ?, checkpoint_json = ? WHERE id = ?",
                (status, checkpoint["updated_at"], json.dumps(checkpoint), task_id),
            )
