from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, load_settings, validate_ollama_url
from app.database import Database
from app.main import create_app
from app.models import PlanProposal
from app.scheduler.background import BackgroundTaskScheduler
from app.tools.files import ToolError, discover_files, list_workspace
from app.tools.safe_fs import FileTooLargeError, SafeRoot, filesystem_unavailable_reason, secure_relative_fs_available, sha256_open_file

SAFE_FS_SKIP_REASON = filesystem_unavailable_reason() or "This test requires POSIX handle-relative filesystem primitives"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data"
    workspace = tmp_path / "workspace"
    downloads = tmp_path / "Downloads"
    data.mkdir()
    workspace.mkdir()
    downloads.mkdir()
    return Settings(
        data_dir=data,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:9",
        ollama_model="test-model",
        api_token="hardening-test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
        downloads_dir=downloads,
    )


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer hardening-test-token"}


def test_ollama_url_accepts_only_plain_loopback_origins() -> None:
    assert validate_ollama_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert validate_ollama_url("http://localhost:11434") == "http://localhost:11434"
    assert validate_ollama_url("http://[::1]:11434") == "http://[::1]:11434"
    for value in (
        "http://localhost:@collector.example",
        "http://localhost:11434@collector.example",
        "http://127.0.0.1.evil.example:11434",
        "http://user@localhost:11434",
        "https://localhost:11434",
        "http://localhost:11434/api",
        "http://localhost:11434/?next=evil",
    ):
        with pytest.raises(ValueError):
            validate_ollama_url(value)


def test_bad_ollama_url_is_rejected_before_creating_local_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = tmp_path / "not-created"
    monkeypatch.setenv("JARVIS_DATA_DIR", str(data))
    monkeypatch.setenv("JARVIS_OLLAMA_URL", "http://localhost:@collector.example")
    with pytest.raises(ValueError):
        load_settings()
    assert not data.exists()


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_filesystem_roots_are_bounded_by_entry_count_and_reject_profile_ancestors(settings: Settings) -> None:
    for index in range(8):
        (settings.workspace_dir / f"file-{index}.txt").write_text(str(index), encoding="utf-8")
    limited = discover_files(settings, max_files=20, max_entries=3)
    assert limited["entries_examined"] == 3
    assert limited["truncated"] is True
    assert len(limited["files"]) <= 3

    broad = replace(settings, workspace_dir=Path(Path.home().anchor))
    with pytest.raises(ToolError, match="too broad"):
        list_workspace(broad)


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_hidden_paths_are_not_directly_selectable(settings: Settings) -> None:
    hidden = settings.workspace_dir / ".private"
    hidden.mkdir()
    (hidden / "visible-name.txt").write_text("metadata must not escape hidden root", encoding="utf-8")
    with pytest.raises(ToolError, match="hidden paths"):
        discover_files(settings, ".private")


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_hashing_enforces_byte_budget_on_open_handle(settings: Settings) -> None:
    candidate = settings.workspace_dir / "candidate.bin"
    candidate.write_bytes(b"12345")
    with SafeRoot(settings.workspace_dir) as root:
        descriptor = root.open_file(("candidate.bin",))
        try:
            with pytest.raises(FileTooLargeError, match="byte budget"):
                sha256_open_file(descriptor, 4)
        finally:
            os.close(descriptor)


def test_malformed_ollama_json_returns_unavailable_status(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.integrations.ollama as ollama_module

    monkeypatch.setattr(ollama_module, "_get_json", lambda _url: [])
    result = ollama_module.check_ollama(settings)
    assert result["connected"] is False
    assert result["model_available"] is False
    assert "ValueError" in result["error"]


def test_memory_persists_across_fresh_app_instances(settings: Settings) -> None:
    with TestClient(create_app(settings)) as first_client:
        created = first_client.post(
            "/api/v1/memories",
            json={"key": "preferred_editor", "value": "VS Code"},
            headers=_headers(),
        )
        assert created.status_code == 201
        memory_id = created.json()["id"]

    with TestClient(create_app(settings)) as second_client:
        response = second_client.get("/api/v1/memories", headers=_headers())
        assert response.status_code == 200
        memories = response.json()
        assert any(memory["id"] == memory_id and memory["value"] == "VS Code" for memory in memories)


def test_rejected_write_cannot_be_approved_or_executed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    proposal = PlanProposal.model_validate({
        "summary": "Propose a local note",
        "actions": [{
            "kind": "files.create_text",
            "description": "Create a new note",
            "args": {"relative_path": "rejected.txt", "content": "must not be written"},
        }],
    })
    monkeypatch.setattr(task_manager_module, "create_plan", lambda *_args: proposal)
    with TestClient(create_app(settings)) as client:
        task = client.post("/api/v1/tasks", json={"request": "Create a note"}, headers=_headers()).json()
        assert task["status"] == "planning_failed"
        assert task["actions"] == []
        assert "disabled" in task["summary"]
        assert not (settings.workspace_dir / "rejected.txt").exists()


def test_approved_action_expiry_is_swept_and_timestamped(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    due = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(timespec="seconds")
    proposal = PlanProposal.model_validate({
        "summary": "Propose a local reminder",
        "actions": [{
            "kind": "reminders.create",
            "description": "Create a local reminder",
            "args": {"title": "Disposable test reminder", "due_at": due},
        }],
    })
    monkeypatch.setattr(task_manager_module, "create_plan", lambda *_args: proposal)
    with TestClient(create_app(settings)) as client:
        task = client.post("/api/v1/tasks", json={"request": "Create a note"}, headers=_headers()).json()
        action_id = task["actions"][0]["id"]
        assert client.post(f"/api/v1/actions/{action_id}/approve", headers=_headers()).status_code == 200
        database = Database(settings)
        with database.connect() as connection:
            connection.execute("UPDATE approvals SET expires_at = '2000-01-01T00:00:00+00:00' WHERE action_id = ?", (action_id,))
        assert client.get("/api/v1/approvals", headers=_headers()).status_code == 200
        current = client.get(f"/api/v1/tasks/{task['id']}", headers=_headers()).json()
        assert current["actions"][0]["status"] == "expired"
        assert current["actions"][0]["approval"]["status"] == "expired"
        assert current["actions"][0]["approval"]["decided_at"] is not None
        assert client.get("/api/v1/reminders", headers=_headers()).json() == []


def test_scheduler_preserves_resubmit_requested_while_worker_is_active(settings: Settings) -> None:
    scheduler = BackgroundTaskScheduler(Database(settings), settings, workers=1)
    ran = Event()
    scheduler._run_task = lambda _task_id: ran.set()  # type: ignore[method-assign]
    with scheduler._guard:
        scheduler._scheduled.add("task-being-finished")
    scheduler.submit_task("task-being-finished")
    assert "task-being-finished" in scheduler._pending_resubmits
    scheduler._finish_scheduled("task-being-finished")
    assert ran.wait(2)
    scheduler.close()


def test_planner_exception_details_are_not_persisted_to_chat_or_checkpoint(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    def secret_error(*_args):
        raise RuntimeError("private-marker-should-not-appear")

    monkeypatch.setattr(task_manager_module, "create_plan", secret_error)
    with TestClient(create_app(settings)) as client:
        task = client.post("/api/v1/tasks", json={"request": "Plan a task"}, headers=_headers()).json()
        assert task["status"] == "planning_failed"
        assert "private-marker-should-not-appear" not in str(task)
        assert task["checkpoint"]["error_type"] == "RuntimeError"
        messages = client.get("/api/v1/chat/messages", headers=_headers()).json()
        assert "private-marker-should-not-appear" not in str(messages)
