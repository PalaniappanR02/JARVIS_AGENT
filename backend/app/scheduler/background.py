from __future__ import annotations

import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event, Lock, Thread
from typing import Any

from ..config import Settings
from ..database import Database
from ..services.audit import utc_now, write_event
from ..services.permissions import action_digest, approval_required, expires_at
from ..services.reminder_manager import ReminderManager
from ..services.task_manager import TaskManager
from ..tools.registry import READ_ONLY_ACTIONS, run_action, verify_action


class BackgroundTaskScheduler:
    def __init__(self, database: Database, settings: Settings, workers: int = 2):
        self.database = database
        self.settings = settings
        self.task_manager = TaskManager(database, settings)
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="jarvis-task")
        self._guard = Lock()
        self._scheduled: set[str] = set()
        self._pending_resubmits: set[str] = set()
        self._closed = False
        self._stop_event = Event()
        self._reminder_thread: Thread | None = None

    def submit_task(self, task_id: str) -> None:
        with self._guard:
            if self._closed:
                return
            if task_id in self._scheduled:
                self._pending_resubmits.add(task_id)
                return
            self._scheduled.add(task_id)
            self.pool.submit(self._run_task, task_id)

    def _finish_scheduled(self, task_id: str, *, resume: bool = False) -> None:
        with self._guard:
            self._scheduled.discard(task_id)
            requested = task_id in self._pending_resubmits
            self._pending_resubmits.discard(task_id)
            if not self._closed and (resume or requested):
                self._scheduled.add(task_id)
                self.pool.submit(self._run_task, task_id)

    def submit(self, action_id: str) -> None:
        """Compatibility adapter for callers holding a step ID."""
        with self.database.connect() as connection:
            row = connection.execute("SELECT task_id FROM actions WHERE id = ?", (action_id,)).fetchone()
        if row:
            self.submit_task(row["task_id"])

    def schedule_read_only(self, action_id: str) -> dict:
        with self.database.connect() as connection:
            action = connection.execute("SELECT * FROM actions WHERE id = ?", (action_id,)).fetchone()
            if action is None:
                raise ValueError("Action not found")
            if action["kind"] not in READ_ONLY_ACTIONS:
                raise PermissionError("Only registered local read-only steps can be queued without approval")
            earlier = connection.execute(
                "SELECT status FROM actions WHERE task_id = ? AND ordinal < ? ORDER BY ordinal",
                (action["task_id"], action["ordinal"]),
            ).fetchall()
            if any(row["status"] != "succeeded" for row in earlier):
                raise RuntimeError("This step is not eligible until all earlier steps have succeeded")
            if action["status"] not in {"planned", "queued"}:
                raise RuntimeError("Action is not in a queueable state")
            connection.execute("UPDATE actions SET status = 'queued' WHERE id = ? AND status = 'planned'", (action_id,))
            task_id = action["task_id"]
        write_event(self.database, "action.queued", "action", action_id, {"kind": action["kind"]})
        self.task_manager.refresh_task_status(task_id)
        self.submit_task(task_id)
        return {"action_id": action_id, "status": "queued"}

    def recover(self) -> None:
        now = utc_now()
        affected_tasks: set[str] = set()
        with self.database.connect() as connection:
            interrupted = connection.execute(
                "SELECT id, task_id, kind, attempt_count, max_attempts FROM actions WHERE status = 'running'"
            ).fetchall()
            for row in interrupted:
                affected_tasks.add(row["task_id"])
                if row["kind"] in READ_ONLY_ACTIONS and row["attempt_count"] < row["max_attempts"]:
                    next_state = "queued"
                    detail = {"phase": "recovered", "reason": "safe local read-only step interrupted", "attempt_count": row["attempt_count"]}
                    event = "step.recovered"
                else:
                    next_state = "needs_review"
                    detail = {"phase": "needs_review", "reason": "execution outcome may be ambiguous; automatic replay is disabled", "attempt_count": row["attempt_count"]}
                    event = "step.needs_review"
                connection.execute(
                    "UPDATE actions SET status = ?, result_json = ?, checkpoint_json = ?, completed_at = ? WHERE id = ? AND status = 'running'",
                    (next_state, json.dumps({"error": "Application restarted while this step was running", "recovery": next_state}), json.dumps(detail), now, row["id"]),
                )
            planning = connection.execute("SELECT id FROM tasks WHERE status = 'planning'").fetchall()
            for row in planning:
                connection.execute("UPDATE tasks SET status = 'planning_interrupted', updated_at = ? WHERE id = ?", (now, row["id"]))
            resumable = connection.execute(
                "SELECT id, status FROM tasks WHERE status IN ('queued', 'running', 'planned', 'retry_wait', 'planning_interrupted')"
            ).fetchall()
        for row in interrupted:
            write_event(self.database, "step.recovered" if row["kind"] in READ_ONLY_ACTIONS else "step.needs_review", "action", row["id"])
        for task_id in affected_tasks:
            self.task_manager.refresh_task_status(task_id)
        for row in resumable:
            if row["status"] == "planning_interrupted":
                self._submit_planning_resume(row["id"])
            else:
                self.submit_task(row["id"])
        self._start_reminder_monitor()

    def _submit_planning_resume(self, task_id: str) -> None:
        with self._guard:
            if self._closed or task_id in self._scheduled:
                return
            self._scheduled.add(task_id)
            self.pool.submit(self._resume_plan, task_id)

    def _resume_plan(self, task_id: str) -> None:
        resume_task = False
        try:
            task = self.task_manager.resume_planning(task_id)
            resume_task = bool(task and task["status"] in {"queued", "awaiting_approval"})
        except Exception:
            logging.exception("Could not resume planning for task %s", task_id)
        finally:
            self._finish_scheduled(task_id, resume=resume_task)

    def _start_reminder_monitor(self) -> None:
        with self._guard:
            if self._closed or (self._reminder_thread and self._reminder_thread.is_alive()):
                return
            self._reminder_thread = Thread(target=self._reminder_loop, name="jarvis-reminders", daemon=True)
            self._reminder_thread.start()

    def _reminder_loop(self) -> None:
        manager = ReminderManager(self.database)
        while not self._stop_event.is_set():
            try:
                manager.refresh_due()
            except Exception:
                logging.exception("Reminder monitor pass failed")
            self._stop_event.wait(10)

    def _request_approval(self, action: Any) -> None:
        action_id = action["id"]
        task_id = action["task_id"]
        now = utc_now()
        args = json.loads(action["args_json"])
        digest = action_digest(action["kind"], args)
        with self.database.connect() as connection:
            current = connection.execute("SELECT status FROM actions WHERE id = ?", (action_id,)).fetchone()
            if current is None or current["status"] != "planned":
                return
            connection.execute(
                "UPDATE actions SET status = 'pending_approval', checkpoint_json = ? WHERE id = ? AND status = 'planned'",
                (json.dumps({"phase": "waiting_approval", "ordinal": action["ordinal"]}), action_id),
            )
            connection.execute(
                "INSERT OR IGNORE INTO approvals(id, action_id, status, payload_hash, requested_at, expires_at) VALUES (?, ?, 'pending', ?, ?, ?)",
                (os.urandom(16).hex(), action_id, digest, now, expires_at()),
            )
        write_event(self.database, "approval.requested", "action", action_id, {"kind": action["kind"]})
        self.task_manager.refresh_task_status(task_id)

    def _run_task(self, task_id: str) -> None:
        try:
            while not self._stop_event.is_set():
                with self.database.connect() as connection:
                    task = connection.execute("SELECT id FROM tasks WHERE id = ?", (task_id,)).fetchone()
                    rows = connection.execute("SELECT * FROM actions WHERE task_id = ? ORDER BY ordinal", (task_id,)).fetchall()
                if task is None:
                    return
                if not rows:
                    self.task_manager.refresh_task_status(task_id)
                    return
                action = next((row for row in rows if row["status"] != "succeeded"), None)
                if action is None:
                    self.task_manager.refresh_task_status(task_id)
                    write_event(self.database, "task.completed", "task", task_id, {"step_count": len(rows)})
                    return
                state = action["status"]
                if state in {"pending_approval", "approved", "needs_review", "failed", "rejected", "expired"}:
                    self.task_manager.refresh_task_status(task_id)
                    return
                if state == "planned":
                    if approval_required(action["kind"]):
                        self._request_approval(action)
                        return
                    with self.database.connect() as connection:
                        connection.execute("UPDATE actions SET status = 'queued' WHERE id = ? AND status = 'planned'", (action["id"],))
                    state = "queued"
                if state == "retry_wait":
                    due_at = action["next_attempt_at"]
                    if due_at:
                        remaining = (datetime.fromisoformat(due_at) - datetime.now(timezone.utc)).total_seconds()
                        if remaining > 0 and self._stop_event.wait(remaining):
                            return
                    with self.database.connect() as connection:
                        connection.execute("UPDATE actions SET status = 'queued', next_attempt_at = NULL WHERE id = ? AND status = 'retry_wait'", (action["id"],))
                    state = "queued"
                if state != "queued":
                    self.task_manager.refresh_task_status(task_id)
                    return

                now = utc_now()
                checkpoint = {"phase": "running", "ordinal": action["ordinal"], "previous_attempts": action["attempt_count"], "started_at": now}
                with self.database.connect() as connection:
                    changed = connection.execute(
                        "UPDATE actions SET status = 'running', attempt_count = attempt_count + 1, started_at = ?, "
                        "checkpoint_json = ?, completed_at = NULL WHERE id = ? AND status = 'queued'",
                        (now, json.dumps(checkpoint), action["id"]),
                    ).rowcount
                if changed != 1:
                    return
                attempt = action["attempt_count"] + 1
                try:
                    write_event(self.database, "step.started", "action", action["id"], {"kind": action["kind"], "ordinal": action["ordinal"], "attempt": attempt})
                    args = json.loads(action["args_json"])
                    result: Any = run_action(self.settings, action["kind"], args)
                    verification = verify_action(self.settings, action["kind"], args, result)
                    status = "succeeded" if verification.get("status") == "passed" else "failed"
                    failure = None if status == "succeeded" else "Verification did not pass"
                except Exception as exc:
                    result = {"error": str(exc)[:500], "error_type": type(exc).__name__}
                    verification = {"status": "not_passed", "error": str(exc)[:300], "checked_at": utc_now()}
                    status = "failed"
                    failure = str(exc)

                if status == "failed" and action["kind"] in READ_ONLY_ACTIONS and attempt < action["max_attempts"] and self._transient_failure(failure):
                    delay = min(0.25 * (2 ** (attempt - 1)), 2.0)
                    retry_at = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat(timespec="seconds")
                    checkpoint = {"phase": "retry_wait", "ordinal": action["ordinal"], "attempt": attempt, "max_attempts": action["max_attempts"], "next_attempt_at": retry_at}
                    with self.database.connect() as connection:
                        connection.execute(
                            "UPDATE actions SET status = 'retry_wait', result_json = ?, verification_json = ?, checkpoint_json = ?, next_attempt_at = ? WHERE id = ? AND status = 'running'",
                            (json.dumps(result, ensure_ascii=False), json.dumps(verification), json.dumps(checkpoint), retry_at, action["id"]),
                        )
                    write_event(self.database, "step.retry_scheduled", "action", action["id"], {"attempt": attempt, "max_attempts": action["max_attempts"], "delay_seconds": delay})
                    self.task_manager.refresh_task_status(task_id)
                    if self._stop_event.wait(delay):
                        return
                    continue

                completed = utc_now()
                final_checkpoint = {
                    "phase": "completed" if status == "succeeded" else "failed",
                    "ordinal": action["ordinal"], "attempt": attempt, "max_attempts": action["max_attempts"],
                    "completed_at": completed,
                }
                with self.database.connect() as connection:
                    connection.execute(
                        "UPDATE actions SET status = ?, result_json = ?, verification_json = ?, checkpoint_json = ?, "
                        "next_attempt_at = NULL, completed_at = ? WHERE id = ? AND status = 'running'",
                        (status, json.dumps(result, ensure_ascii=False), json.dumps(verification, ensure_ascii=False), json.dumps(final_checkpoint), completed, action["id"]),
                    )
                event = "step.verified" if status == "succeeded" else "step.failed"
                write_event(self.database, event, "action", action["id"], {"kind": action["kind"], "status": status, "attempt": attempt})
                self.task_manager.refresh_task_status(task_id)
                if status != "succeeded":
                    return
        except Exception:
            logging.exception("Background workflow %s failed outside tool execution", task_id)
            try:
                self.task_manager.refresh_task_status(task_id)
            except Exception:
                logging.exception("Could not refresh workflow %s status", task_id)
        finally:
            self._finish_scheduled(task_id)

    @staticmethod
    def _transient_failure(message: str | None) -> bool:
        if not message:
            return False
        # The typed file tools report path/policy failures as ToolError and those are not retryable.
        # Only recognized transient OS/network interruption markers qualify.
        normalized = message.casefold()
        return any(marker in normalized for marker in (
            "temporarily unavailable", "resource busy", "resource temporarily unavailable",
            "timed out", "timeout", "connection reset", "try again", "interrupted system call",
        ))

    def close(self) -> None:
        with self._guard:
            self._closed = True
        self._stop_event.set()
        if self._reminder_thread and self._reminder_thread.is_alive():
            self._reminder_thread.join(timeout=1.0)
        self.pool.shutdown(wait=True, cancel_futures=False)
