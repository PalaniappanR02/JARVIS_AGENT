from __future__ import annotations

from uuid import uuid4

from ..database import Database
from ..workspaces import get_workspace
from .audit import utc_now, write_event


class WorkspaceManager:
    def __init__(self, database: Database):
        self.database = database

    def list_progress(self, workspace_id: str) -> list[dict]:
        get_workspace(workspace_id)
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM workspace_progress WHERE workspace_id = ? "
                "ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'planned' THEN 1 WHEN 'paused' THEN 2 ELSE 3 END, "
                "COALESCE(target_date, '9999-12-31'), updated_at DESC",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_progress(self, workspace_id: str, values: dict) -> dict:
        get_workspace(workspace_id)
        item_id = str(uuid4())
        now = utc_now()
        target_date = values.get("target_date")
        if target_date is not None:
            target_date = target_date.isoformat() if hasattr(target_date, "isoformat") else str(target_date)
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO workspace_progress(id, workspace_id, title, notes, status, target_date, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (item_id, workspace_id, values["title"], values.get("notes", ""), values.get("status", "planned"), target_date, now, now),
            )
            row = connection.execute("SELECT * FROM workspace_progress WHERE id = ?", (item_id,)).fetchone()
        write_event(self.database, "workspace.progress_created", "workspace_progress", item_id, {"workspace_id": workspace_id, "status": values.get("status", "planned")})
        return dict(row)

    def update_progress(self, workspace_id: str, item_id: str, changes: dict) -> dict | None:
        get_workspace(workspace_id)
        allowed = {"title", "notes", "status", "target_date"}
        updates = {key: value for key, value in changes.items() if key in allowed}
        if not updates:
            raise ValueError("Provide at least one progress field to update")
        if "target_date" in updates and updates["target_date"] is not None:
            target_date = updates["target_date"]
            updates["target_date"] = target_date.isoformat() if hasattr(target_date, "isoformat") else str(target_date)
        now = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self.database.connect() as connection:
            changed = connection.execute(
                f"UPDATE workspace_progress SET {assignments}, updated_at = ? WHERE id = ? AND workspace_id = ?",
                [*updates.values(), now, item_id, workspace_id],
            ).rowcount
            if not changed:
                return None
            row = connection.execute("SELECT * FROM workspace_progress WHERE id = ?", (item_id,)).fetchone()
        write_event(self.database, "workspace.progress_updated", "workspace_progress", item_id, {"workspace_id": workspace_id, "fields": sorted(updates)})
        return dict(row)

    def delete_progress(self, workspace_id: str, item_id: str) -> bool:
        get_workspace(workspace_id)
        with self.database.connect() as connection:
            changed = connection.execute(
                "DELETE FROM workspace_progress WHERE id = ? AND workspace_id = ?",
                (item_id, workspace_id),
            ).rowcount
        if changed:
            write_event(self.database, "workspace.progress_deleted", "workspace_progress", item_id, {"workspace_id": workspace_id})
            return True
        return False
