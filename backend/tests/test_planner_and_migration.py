from __future__ import annotations

import json
import sqlite3
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import Database
from app.main import create_app
from app.models import PlanProposal
from app.services.planner import create_plan
from app.tools.registry import FILESYSTEM_READ_ACTIONS, filesystem_capability_status


def _settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data"
    workspace = tmp_path / "workspace"
    downloads = tmp_path / "Downloads"
    data.mkdir()
    workspace.mkdir()
    downloads.mkdir()
    return Settings(
        data_dir=data, workspace_dir=workspace, ollama_url="http://127.0.0.1:11434", ollama_model="test-model",
        api_token="planner-test-token", cors_origins=(), downloads_dir=downloads,
    )


def test_planner_parses_ordered_tool_selection_and_sends_bounded_memory_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(tmp_path)
    filesystem = filesystem_capability_status()
    read_actions_available = FILESYSTEM_READ_ACTIONS.intersection(filesystem["available_actions"])
    proposed_actions = [
        {"kind": "files.find_by_name", "description": "Find certificate files", "rationale": "Filename-only search avoids opening private documents.", "args": {"root": "downloads", "path": ".", "terms": ["certificate"]}},
        {"kind": "files.organize_preview", "description": "Show an achievements folder preview", "rationale": "A non-mutating preview can label certificate-like names.", "args": {"root": "downloads", "path": "."}},
    ] if read_actions_available else []
    model_response = {
        "message": {"content": json.dumps({
            "summary": "Search Downloads for certificate filenames and preview a safe category.",
            "actions": proposed_actions,
        })},
    }
    requests: list[urllib.request.Request] = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps(model_response).encode("utf-8")

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        assert timeout == 120
        requests.append(request)
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    plan = create_plan(settings, "Find certificates in Downloads and show me an organization preview", [
        {"key": "preferred_root", "value": "Downloads", "scope": "user"},
    ])
    expected_kinds = [item["kind"] for item in proposed_actions]
    assert [step.kind for step in plan.actions] == expected_kinds
    assert all(step.rationale for step in plan.actions)
    body = json.loads(requests[0].data)
    user_payload = json.loads(body["messages"][1]["content"])
    assert user_payload["saved_memories"] == [{"key": "preferred_root", "value": "Downloads", "scope": "user"}]
    assert user_payload["available_file_roots"]["downloads"]["available"] is bool(read_actions_available)
    assert body["format"]["properties"]["actions"]["items"]["properties"]["kind"]["enum"]
    assert "actions" in body["format"]["properties"]


def test_unsupported_or_ambiguous_task_is_stored_as_clarification_not_fake_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    settings = _settings(tmp_path)
    proposal = PlanProposal.model_validate({
        "summary": "I cannot inspect your calendar because no calendar connector is enabled.",
        "actions": [],
        "clarification": "Give me the deadline and a reminder time, or connect a supported source in a later version.",
    })
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/v1/tasks", json={"request": "Find my upcoming deadlines in my calendar"},
            headers={"Authorization": "Bearer planner-test-token"},
        )
        assert response.status_code == 201
        task = response.json()
        assert task["status"] == "needs_input"
        assert task["actions"] == []
        assert task["clarification"]
        assert "calendar" in task["summary"].casefold()


def test_existing_sqlite_database_migrates_checkpoint_fields_without_losing_tasks(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    database = Database(settings)
    old = sqlite3.connect(database.path)
    old.executescript("""
        CREATE TABLE tasks (
          id TEXT PRIMARY KEY, request_text TEXT NOT NULL, plan_summary TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'planned', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE actions (
          id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          ordinal INTEGER NOT NULL, kind TEXT NOT NULL, args_json TEXT NOT NULL, description TEXT NOT NULL,
          status TEXT NOT NULL, result_json TEXT, created_at TEXT NOT NULL, completed_at TEXT,
          UNIQUE(task_id, ordinal)
        );
        CREATE TABLE memories (
          id TEXT PRIMARY KEY, key TEXT NOT NULL, value TEXT NOT NULL, scope TEXT NOT NULL DEFAULT 'user',
          source TEXT NOT NULL DEFAULT 'user', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT
        );
        INSERT INTO tasks VALUES ('legacy-task', 'remember me', 'old summary', 'completed', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00');
        INSERT INTO actions VALUES ('legacy-action', 'legacy-task', 0, 'system.status', '{}', 'old read', 'succeeded', '{"cpu_percent": 5}', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:01+00:00');
        INSERT INTO memories VALUES ('legacy-memory', 'editor', 'VS Code', 'user', 'user', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', NULL);
    """)
    old.commit()
    old.close()

    database.initialize()
    with database.connect() as connection:
        task = connection.execute("SELECT * FROM tasks WHERE id = 'legacy-task'").fetchone()
        action = connection.execute("SELECT * FROM actions WHERE id = 'legacy-action'").fetchone()
        memory = connection.execute("SELECT * FROM memories WHERE id = 'legacy-memory'").fetchone()
        task_columns = {row["name"] for row in connection.execute("PRAGMA table_info(tasks)")}
        action_columns = {row["name"] for row in connection.execute("PRAGMA table_info(actions)")}
        memory_columns = {row["name"] for row in connection.execute("PRAGMA table_info(memories)")}
        reminder_table = connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reminders'").fetchone()
    assert task["request_text"] == "remember me" and task["status"] == "completed"
    assert action["result_json"] == '{"cpu_percent": 5}' and action["attempt_count"] == 0
    assert memory["key"] == "editor" and memory["workspace_id"] is None
    assert {"checkpoint_json", "clarification", "plan_version"} <= task_columns
    assert "workspace_id" in task_columns and "workspace_id" in memory_columns
    assert {"checkpoint_json", "verification_json", "rationale", "attempt_count", "max_attempts"} <= action_columns
    assert reminder_table is not None
