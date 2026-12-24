from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from ..database import Database


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_event(
    database: Database,
    event_type: str,
    target_type: str,
    target_id: str,
    details: dict | None = None,
    actor: str = "local_user",
) -> None:
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO audit_events(id, actor, event_type, target_type, target_id, details_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                str(uuid4()),
                actor,
                event_type,
                target_type,
                target_id,
                json.dumps(details or {}, ensure_ascii=False, sort_keys=True),
                utc_now(),
            ),
        )


def list_events(database: Database, limit: int = 50) -> list[dict]:
    with database.connect() as connection:
        rows = connection.execute(
            "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json"))
        item["type"] = item["event_type"]
        item["title"] = item["event_type"].replace(".", " ").replace("_", " ").capitalize()
        item["description"] = f"{item['target_type']}: {item['target_id']}"
        item["status"] = next(
            (state for state in ("failed", "rejected", "expired", "approved", "succeeded", "executed") if state in item["event_type"]),
            None,
        )
        events.append(item)
    return events
