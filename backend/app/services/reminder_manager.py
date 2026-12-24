from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from ..database import Database
from .audit import utc_now, write_event


class ReminderError(Exception):
    pass


class ReminderManager:
    def __init__(self, database: Database):
        self.database = database

    def create(self, title: str, due_at: str, source_action_id: str | None = None) -> dict:
        parsed = datetime.fromisoformat(due_at)
        if parsed.tzinfo is None:
            raise ValueError("Reminder due_at must include a timezone")
        normalized = parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
        now = utc_now()
        reminder_id = str(uuid4())
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO reminders(id, title, due_at, status, created_at, source_action_id) VALUES (?, ?, ?, 'scheduled', ?, ?)",
                (reminder_id, title.strip(), normalized, now, source_action_id),
            )
        write_event(self.database, "reminder.created", "reminder", reminder_id, {"due_at": normalized})
        return self.get(reminder_id)

    def get(self, reminder_id: str) -> dict | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT id, title, due_at, status, created_at, fired_at, acknowledged_at FROM reminders WHERE id = ?",
                (reminder_id,),
            ).fetchone()
        return dict(row) if row else None

    def refresh_due(self) -> int:
        now = utc_now()
        transitioned = []
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT id, due_at FROM reminders WHERE status = 'scheduled' AND due_at <= ?",
                (now,),
            ).fetchall()
            for row in rows:
                changed = connection.execute(
                    "UPDATE reminders SET status = 'due', fired_at = ? WHERE id = ? AND status = 'scheduled'",
                    (now, row["id"]),
                ).rowcount
                if changed == 1:
                    transitioned.append(row)
        for row in transitioned:
            write_event(self.database, "reminder.due", "reminder", row["id"], {"due_at": row["due_at"]})
        return len(transitioned)

    def list_reminders(self, limit: int = 100) -> list[dict]:
        self.refresh_due()
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT id, title, due_at, status, created_at, fired_at, acknowledged_at "
                "FROM reminders WHERE status IN ('scheduled', 'due') ORDER BY due_at ASC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def acknowledge(self, reminder_id: str) -> dict:
        now = utc_now()
        with self.database.connect() as connection:
            row = connection.execute("SELECT status FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            if row is None:
                raise ReminderError("Reminder not found")
            if row["status"] != "due":
                raise ReminderError("Only due reminders can be acknowledged")
            changed = connection.execute(
                "UPDATE reminders SET status = 'acknowledged', acknowledged_at = ? WHERE id = ? AND status = 'due'",
                (now, reminder_id),
            ).rowcount
            if changed != 1:
                raise ReminderError("Reminder state changed; refresh and try again")
        write_event(self.database, "reminder.acknowledged", "reminder", reminder_id)
        result = self.get(reminder_id)
        assert result is not None
        return result
