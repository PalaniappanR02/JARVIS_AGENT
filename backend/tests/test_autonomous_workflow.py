from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import Database
from app.main import create_app
from app.models import PlanProposal
from app.scheduler.background import BackgroundTaskScheduler
from app.services.task_manager import TaskManager
from app.tools.safe_fs import filesystem_unavailable_reason, secure_relative_fs_available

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
        api_token="workflow-test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
        downloads_dir=downloads,
    )


def _headers() -> dict[str, str]:
    return {"Authorization": "Bearer workflow-test-token"}


def _wait_task(client: TestClient, task_id: str, statuses: set[str], timeout: float = 6.0) -> dict:
    deadline = time.monotonic() + timeout
    latest: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/tasks/{task_id}", headers=_headers())
        assert response.status_code == 200
        latest = response.json()
        if latest["status"] in statuses:
            return latest
        time.sleep(0.02)
    return latest


def _proposal(summary: str, actions: list[dict], clarification: str | None = None) -> PlanProposal:
    return PlanProposal.model_validate({"summary": summary, "actions": actions, "clarification": clarification})


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_complete_ordered_workflow_uses_real_read_only_tools_and_verifies_each_step(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    (settings.workspace_dir / "copy-a.bin").write_bytes(b"identical bytes")
    (settings.workspace_dir / "copy-b.bin").write_bytes(b"identical bytes")
    (settings.workspace_dir / "Data-Certificate.pdf").write_bytes(b"sample certificate file")
    (settings.downloads_dir / "download-a.bin").write_bytes(b"download duplicate")
    (settings.downloads_dir / "download-b.bin").write_bytes(b"download duplicate")
    original = {p.name: p.read_bytes() for p in settings.workspace_dir.iterdir()}
    original_downloads = {p.name: p.read_bytes() for p in settings.downloads_dir.iterdir()}
    proposal = _proposal("Inspect files, locate certificate names, and check laptop health.", [
        {"kind": "files.scan_duplicates", "description": "Find exact duplicate files", "rationale": "A bounded size and SHA-256 scan identifies exact matches without deleting them.", "args": {"root": "workspace", "path": "."}},
        {"kind": "files.scan_duplicates", "description": "Check Downloads for exact duplicates", "rationale": "Scanning the separately configured Downloads root remains read-only and does not remove files.", "args": {"root": "downloads", "path": "."}},
        {"kind": "files.find_by_name", "description": "Find certificate files by filename", "rationale": "Filename matching finds likely certificate files without reading their contents.", "args": {"root": "workspace", "path": ".", "terms": ["certificate", "diploma"]}},
        {"kind": "files.organize_preview", "description": "Preview possible achievements organization", "rationale": "A preview can suggest categories while leaving every file unchanged.", "args": {"root": "workspace", "path": "."}},
        {"kind": "system.status", "description": "Check current laptop health metrics", "rationale": "Live psutil metrics provide evidence for health findings.", "args": {}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)

    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/tasks", json={"request": "Find duplicates, my certificates and check laptop health"}, headers=_headers())
        assert created.status_code == 201
        task = _wait_task(client, created.json()["id"], {"completed", "failed"})
        assert task["status"] == "completed"
        assert [step["ordinal"] for step in task["actions"]] == [0, 1, 2, 3, 4]
        assert [step["status"] for step in task["actions"]] == ["succeeded"] * 5
        assert all(step["verification"]["status"] == "passed" for step in task["actions"])
        assert task["actions"][0]["result"]["duplicate_file_count"] == 2
        assert task["actions"][1]["result"]["duplicate_file_count"] == 2
        assert task["actions"][2]["result"]["match_count"] == 1
        suggestions = task["actions"][3]["result"]["suggestions"]
        assert any(item["category"] == "Achievements" for item in suggestions)
        assert task["actions"][3]["result"]["mutations_performed"] is False
        assert task["actions"][4]["result"]["health_status"] in {"healthy", "attention_required"}
        assert task["checkpoint"]["completed_steps"] == [0, 1, 2, 3, 4]
        assert {p.name: p.read_bytes() for p in settings.workspace_dir.iterdir()} == original
        assert {p.name: p.read_bytes() for p in settings.downloads_dir.iterdir()} == original_downloads


def test_disabled_file_write_rejects_plan_before_steps_or_approval_are_created(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    proposal = _proposal("Check health, then create a note.", [
        {"kind": "system.status", "description": "Read health before the file operation", "rationale": "This is a safe local read.", "args": {}},
        {"kind": "files.create_text", "description": "Create a new report note", "rationale": "This is a disabled write action.", "args": {"relative_path": "approved-note.txt", "content": "approved content"}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)

    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/tasks", json={"request": "Check health then create a note"}, headers=_headers())
        task = created.json()
        assert task["status"] == "planning_failed"
        assert task["actions"] == []
        assert "disabled" in task["summary"]
        assert not (settings.workspace_dir / "approved-note.txt").exists()
        assert client.get("/api/v1/approvals", headers=_headers()).json() == []
        assert client.get("/api/v1/chat/messages", headers=_headers()).json()[-1]["content"].find("disabled") >= 0


def test_transient_read_only_failure_retries_with_a_hard_attempt_limit(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.scheduler.background as scheduler_module
    import app.services.task_manager as task_manager_module
    from app.tools.system import get_system_status

    proposal = _proposal("Read local laptop health.", [
        {"kind": "system.status", "description": "Read system metrics", "rationale": "This is a local read-only operation.", "args": {}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    calls: list[int] = []

    def flaky_read(_settings: Settings, kind: str, args: dict) -> dict:
        calls.append(1)
        if len(calls) < 3:
            raise OSError("Resource temporarily unavailable")
        return get_system_status()

    monkeypatch.setattr(scheduler_module, "run_action", flaky_read)
    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/tasks", json={"request": "Check health"}, headers=_headers())
        task = _wait_task(client, created.json()["id"], {"completed", "failed"})
        action = task["actions"][0]
        assert task["status"] == "completed"
        assert action["attempt_count"] == 3
        assert action["max_attempts"] == 3
        assert action["verification"]["status"] == "passed"
        assert len(calls) == 3
        events = client.get("/api/v1/activity?limit=50", headers=_headers()).json()
        assert sum(event["event_type"] == "step.retry_scheduled" for event in events) == 2


def test_public_browser_read_is_rejected_before_approval_or_execution(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    proposal = _proposal("Read one public page and summarize it locally.", [
        {"kind": "browser.read_public_page", "description": "Read the requested public page", "rationale": "This sends a request to the approved public website and extracts text only.", "args": {"url": "https://example.com/", "objective": "Identify what the page is about"}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/tasks", json={"request": "Open https://example.com and tell me what it is about"}, headers=_headers())
        task = created.json()
        assert task["status"] == "planning_failed"
        assert task["actions"] == []
        assert "temporarily disabled" in task["summary"]
        assert client.get("/api/v1/approvals", headers=_headers()).json() == []
        assert client.get("/api/v1/chat/messages", headers=_headers()).json()[-1]["content"].find("temporarily disabled") >= 0


def test_local_reminder_requires_approval_persists_and_surfaces_when_due(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module

    due = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(timespec="seconds")
    proposal = _proposal("Create a local reminder after approval.", [
        {"kind": "reminders.create", "description": "Add a local deadline reminder", "rationale": "This stores a persistent reminder locally and requires approval.", "args": {"title": "Submit report", "due_at": due}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    with TestClient(create_app(settings)) as client:
        created = client.post("/api/v1/tasks", json={"request": "Remind me to submit report at the scheduled time"}, headers=_headers())
        action = created.json()["actions"][0]
        assert action["status"] == "pending_approval"
        assert client.get("/api/v1/reminders", headers=_headers()).json() == []
        assert client.post(f"/api/v1/actions/{action['id']}/approve", headers=_headers()).status_code == 200
        result = client.post(f"/api/v1/actions/{action['id']}/execute", headers=_headers())
        assert result.status_code == 200 and result.json()["status"] == "succeeded"
        assert client.post(f"/api/v1/actions/{action['id']}/execute", headers=_headers()).status_code == 409
        reminders = client.get("/api/v1/reminders", headers=_headers()).json()
        assert len(reminders) == 1 and reminders[0]["status"] == "scheduled"
        reminder_id = reminders[0]["id"]
        database = Database(settings)
        with database.connect() as connection:
            connection.execute("UPDATE reminders SET due_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", reminder_id))
        due_list = client.get("/api/v1/reminders", headers=_headers()).json()
        assert due_list[0]["status"] == "due" and due_list[0]["fired_at"]
        acknowledged = client.post(f"/api/v1/reminders/{reminder_id}/acknowledge", headers=_headers())
        assert acknowledged.status_code == 200 and acknowledged.json()["status"] == "acknowledged"
        assert client.get("/api/v1/reminders", headers=_headers()).json() == []


def test_restart_resumes_queued_steps_but_marks_interrupted_write_for_review(settings: Settings) -> None:
    database = Database(settings)
    database.initialize()
    now = "2026-01-01T00:00:00+00:00"
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO tasks(id, request_text, plan_summary, status, created_at, updated_at) VALUES ('safe-task', 'resume', 'read-only', 'queued', ?, ?)",
            (now, now),
        )
        connection.execute(
            "INSERT INTO actions(id, task_id, ordinal, kind, args_json, description, status, created_at) VALUES ('step-one', 'safe-task', 0, 'system.status', '{}', 'first completed', 'succeeded', ?)",
            (now,),
        )
        connection.execute(
            "INSERT INTO actions(id, task_id, ordinal, kind, args_json, description, status, created_at) VALUES ('step-two', 'safe-task', 1, 'system.status', '{}', 'resume status check', 'queued', ?)",
            (now,),
        )
        connection.execute(
            "INSERT INTO tasks(id, request_text, plan_summary, status, created_at, updated_at) VALUES ('write-task', 'write', 'create note', 'running', ?, ?)",
            (now, now),
        )
        connection.execute(
            "INSERT INTO actions(id, task_id, ordinal, kind, args_json, description, status, attempt_count, created_at) VALUES ('write-step', 'write-task', 0, 'files.create_text', '{\"relative_path\": \"uncertain.txt\", \"content\": \"x\"}', 'uncertain write', 'running', 1, ?)",
            (now,),
        )

    scheduler = BackgroundTaskScheduler(database, settings, workers=1)
    scheduler.recover()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with database.connect() as connection:
            safe = connection.execute("SELECT status FROM actions WHERE id = 'step-two'").fetchone()["status"]
            uncertain = connection.execute("SELECT status FROM actions WHERE id = 'write-step'").fetchone()["status"]
        if safe == "succeeded" and uncertain == "needs_review":
            break
        time.sleep(0.02)
    scheduler.close()
    assert safe == "succeeded"
    assert uncertain == "needs_review"
    assert not (settings.workspace_dir / "uncertain.txt").exists()
    task = TaskManager(database, settings).get_task("safe-task")
    assert task["actions"][0]["status"] == "succeeded"
    assert task["actions"][1]["verification"]["status"] == "passed"


def test_interrupted_planning_is_recreated_and_then_runs_after_restart(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.task_manager as task_manager_module

    database = Database(settings)
    database.initialize()
    now = "2026-01-01T00:00:00+00:00"
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO tasks(id, request_text, plan_summary, status, created_at, updated_at) VALUES ('planning-task', 'check status', '', 'planning', ?, ?)",
            (now, now),
        )
        connection.execute(
            "INSERT INTO chat_messages(id, task_id, role, content, created_at) VALUES ('planning-message', 'planning-task', 'user', 'check status', ?)",
            (now,),
        )
    proposal = _proposal("Read local system health.", [
        {"kind": "system.status", "description": "Check local health", "rationale": "A local read-only status check answers the request.", "args": {}},
    ])
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    scheduler = BackgroundTaskScheduler(database, settings, workers=1)
    scheduler.recover()
    deadline = time.monotonic() + 5
    state = "planning_interrupted"
    while time.monotonic() < deadline:
        task = TaskManager(database, settings).get_task("planning-task")
        state = task["status"]
        if state == "completed":
            break
        time.sleep(0.02)
    scheduler.close()
    assert state == "completed"
