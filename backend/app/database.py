from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import Settings
from .state_paths import (
    StatePathError,
    assert_state_file_safe,
    ensure_private_data_dir,
    open_state_fd,
    read_regular_file_no_follow,
)


class Database:
    _MIGRATIONS: dict[str, dict[str, str]] = {
        "tasks": {
            "clarification": "TEXT",
            "plan_version": "INTEGER NOT NULL DEFAULT 1",
            "checkpoint_json": "TEXT NOT NULL DEFAULT '{}'",
            "workspace_id": "TEXT",
        },
        "actions": {
            "rationale": "TEXT NOT NULL DEFAULT ''",
            "attempt_count": "INTEGER NOT NULL DEFAULT 0",
            "max_attempts": "INTEGER NOT NULL DEFAULT 3",
            "next_attempt_at": "TEXT",
            "checkpoint_json": "TEXT",
            "verification_json": "TEXT",
            "started_at": "TEXT",
        },
        "memories": {
            "workspace_id": "TEXT",
        },
    }

    def __init__(self, settings: Settings):
        self.data_dir = ensure_private_data_dir(settings.data_dir)
        self.path = self.data_dir / "jarvis.db"
        self.schema_path = Path(__file__).with_name("schema.sql")

    def _validate_sqlite_paths(self, expected_db_identity: tuple[int, int] | None = None) -> None:
        names = ("jarvis.db", "jarvis.db-wal", "jarvis.db-shm")
        for name in names:
            info = assert_state_file_safe(self.data_dir, name, allow_missing=(name != "jarvis.db"))
            if name == "jarvis.db" and info is not None and expected_db_identity is not None:
                identity = (info.st_dev, info.st_ino)
                if identity != expected_db_identity:
                    raise StatePathError("The SQLite database changed identity during connection setup")

    def initialize(self) -> None:
        schema = read_regular_file_no_follow(self.schema_path, max_bytes=1_000_000).decode("utf-8")
        with self.connect() as connection:
            connection.executescript(schema)
            for table, columns in self._MIGRATIONS.items():
                existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                for name, definition in columns.items():
                    if name not in existing:
                        connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_actions_retry_at ON actions(status, next_attempt_at)")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_memories_workspace_updated ON memories(workspace_id, updated_at DESC)")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # Pre-create the main database through an exclusive no-follow file handle.
        descriptor = open_state_fd(
            self.data_dir,
            "jarvis.db",
            os.O_RDWR | os.O_CREAT,
            0o600,
        )
        try:
            info = os.fstat(descriptor)
            expected_identity = (info.st_dev, info.st_ino)
        finally:
            os.close(descriptor)

        # SQLite itself takes a pathname, so reject existing redirections both before
        # and immediately after connection creation, then validate WAL/SHM around WAL setup.
        self._validate_sqlite_paths(expected_identity)
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            self._validate_sqlite_paths(expected_identity)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 10000")
            self._validate_sqlite_paths(expected_identity)
            connection.execute("PRAGMA journal_mode = WAL")
            self._validate_sqlite_paths(expected_identity)
            yield connection
            self._validate_sqlite_paths(expected_identity)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
