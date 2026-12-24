from __future__ import annotations

from uuid import uuid4

from ..database import Database
from ..workspaces import get_workspace
from .audit import utc_now, write_event


class MemoryManager:
    def __init__(self, database: Database):
        self.database = database

    def list(self, query: str = "", limit: int = 50, workspace_id: str | None = None) -> list[dict]:
        clauses: list[str] = []
        values: list[object] = []
        if workspace_id == "global":
            clauses.append("workspace_id IS NULL")
        elif workspace_id:
            get_workspace(workspace_id)
            clauses.append("(workspace_id IS NULL OR workspace_id = ?)")
            values.append(workspace_id)
        if query.strip():
            pattern = f"%{query.strip()}%"
            clauses.append("(key LIKE ? OR value LIKE ?)")
            values.extend([pattern, pattern])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        values.append(limit)
        with self.database.connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM memories {where} ORDER BY updated_at DESC LIMIT ?",
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def create(self, key: str, value: str, scope: str = "user", workspace_id: str | None = None) -> dict:
        if workspace_id:
            get_workspace(workspace_id)
        memory_id = str(uuid4())
        now = utc_now()
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO memories(id, key, value, scope, source, created_at, updated_at, workspace_id) "
                "VALUES (?, ?, ?, ?, 'user', ?, ?, ?)",
                (memory_id, key, value, scope, now, now, workspace_id),
            )
            row = connection.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        write_event(self.database, "memory.created", "memory", memory_id, {"key": key, "scope": scope, "workspace_id": workspace_id})
        return dict(row)

    def update(self, memory_id: str, changes: dict) -> dict | None:
        allowed = {"key", "value", "scope", "workspace_id"}
        updates = {key: value for key, value in changes.items() if key in allowed and value is not None}
        if "workspace_id" in changes:
            updates["workspace_id"] = changes["workspace_id"]
        if not updates:
            raise ValueError("Provide at least one memory field to update")
        if updates.get("workspace_id"):
            get_workspace(updates["workspace_id"])
        now = utc_now()
        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = [*updates.values(), now, memory_id]
        with self.database.connect() as connection:
            changed = connection.execute(
                f"UPDATE memories SET {assignments}, updated_at = ? WHERE id = ?",
                values,
            ).rowcount
            if not changed:
                return None
            row = connection.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        write_event(self.database, "memory.updated", "memory", memory_id, {"fields": sorted(updates)})
        return dict(row)

    def delete(self, memory_id: str) -> bool:
        with self.database.connect() as connection:
            changed = connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount
        if changed:
            write_event(self.database, "memory.deleted", "memory", memory_id)
            return True
        return False
