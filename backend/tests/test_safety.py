from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.database import Database
from app.main import create_app
from app.models import ActionProposal, PlanProposal
from app.services.permissions import action_digest, approval_required
from app.tools.files import ToolError, create_new_text_file, find_duplicates, list_workspace, organize_preview
from app.tools.safe_fs import filesystem_unavailable_reason, secure_relative_fs_available

SAFE_FS_SKIP_REASON = filesystem_unavailable_reason() or "This test requires POSIX handle-relative filesystem primitives"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    data = tmp_path / "data"
    workspace = tmp_path / "workspace"
    data.mkdir()
    workspace.mkdir()
    return Settings(
        data_dir=data,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:9",
        ollama_model="test-model",
        api_token="test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
    )


def wait_for_task(client: TestClient, headers: dict, task_id: str, expected: str = "completed") -> dict:
    deadline = time.monotonic() + 4
    latest = {}
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
        assert response.status_code == 200
        latest = response.json()
        if latest["status"] == expected:
            return latest
        time.sleep(0.025)
    return latest


def test_permission_policy_exact_hash_and_no_shell_kind() -> None:
    assert approval_required("files.create_text")
    assert not approval_required("system.status")
    assert not approval_required("files.scan_duplicates")
    first = action_digest("files.create_text", {"relative_path": "a.txt", "content": "one"})
    changed = action_digest("files.create_text", {"relative_path": "a.txt", "content": "two"})
    assert first != changed
    with pytest.raises(ValidationError):
        ActionProposal.model_validate({"kind": "powershell.run", "description": "run something", "args": {"command": "whoami"}})


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_file_tools_confine_paths_and_never_mutate_during_preview(settings: Settings) -> None:
    (settings.workspace_dir / "Documents").mkdir()
    (settings.workspace_dir / "report.txt").write_text("same", encoding="utf-8")
    (settings.workspace_dir / "copy.txt").write_text("same", encoding="utf-8")
    with pytest.raises(ToolError):
        list_workspace(settings, "../")
    duplicates = find_duplicates(settings)
    assert duplicates["duplicate_file_count"] == 2
    preview = organize_preview(settings)
    assert preview["mutations_performed"] is False
    assert {item["source"] for item in preview["suggestions"]} == {"report.txt", "copy.txt"}
    assert (settings.workspace_dir / "report.txt").exists()
    with pytest.raises(ToolError, match="disabled"):
        create_new_text_file(settings, "report.txt", "overwrite")


def test_database_schema_includes_chat_tasks_approvals_memory_and_audit(settings: Settings) -> None:
    database = Database(settings)
    database.initialize()
    with database.connect() as connection:
        names = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"tasks", "actions", "approvals", "chat_messages", "memories", "audit_events", "settings"} <= names


def test_auth_read_only_automatic_execution_and_persistent_chat(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.task_manager as task_manager_module

    proposal = PlanProposal.model_validate({
        "summary": "Check local system status",
        "actions": [{"kind": "system.status", "description": "Read laptop health metrics", "args": {}}],
    })
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/system/status").status_code == 401
        headers = {"Authorization": "Bearer test-token"}
        created = client.post("/api/v1/tasks", json={"request": "Check system status"}, headers=headers)
        assert created.status_code == 201
        task_id = created.json()["id"]
        task = wait_for_task(client, headers, task_id)
        assert task["status"] == "completed"
        assert task["actions"][0]["status"] == "succeeded"
        assert "cpu_percent" in task["actions"][0]["result"]
        messages = client.get("/api/v1/chat/messages", headers=headers).json()
        assert [message["role"] for message in messages] == ["user", "assistant"]


def test_disabled_file_write_cannot_be_planned_approved_or_executed(
    settings: Settings, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.task_manager as task_manager_module
    from app.tools.registry import run_action, validate_action

    proposal = PlanProposal.model_validate({
        "summary": "Create a local note",
        "actions": [{
            "kind": "files.create_text",
            "description": "Create a new note in the workspace",
            "args": {"relative_path": "note.txt", "content": "hello from JARVIS"},
        }],
    })
    monkeypatch.setattr(task_manager_module, "create_plan", lambda _settings, _request, _memories=None: proposal)
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-token"}
        created = client.post("/api/v1/tasks", json={"request": "Create a note"}, headers=headers)
        assert created.status_code == 201
        task = created.json()
        assert task["status"] == "planning_failed"
        assert task["actions"] == []
        assert "disabled" in task["summary"]
        assert not (settings.workspace_dir / "note.txt").exists()
        assert client.get("/api/v1/approvals", headers=headers).json() == []
        with pytest.raises(ValueError, match="disabled"):
            validate_action(proposal.actions[0])
        with pytest.raises(ToolError, match="disabled"):
            run_action(settings, "files.create_text", proposal.actions[0].args)
        with pytest.raises(ToolError, match="disabled"):
            create_new_text_file(settings, "note.txt", "hello from JARVIS")
        assert not (settings.workspace_dir / "note.txt").exists()


@pytest.mark.skipif(not secure_relative_fs_available(), reason=SAFE_FS_SKIP_REASON)
def test_file_scan_and_organization_preview_endpoints_are_read_only(settings: Settings) -> None:
    (settings.workspace_dir / "a.txt").write_text("identical", encoding="utf-8")
    (settings.workspace_dir / "b.txt").write_text("identical", encoding="utf-8")
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-token"}
        scan = client.post("/api/v1/files/scan", json={"path": "."}, headers=headers)
        assert scan.status_code == 200
        assert scan.json()["duplicate_groups"][0]["duplicate_count"] == 2
        discovery = client.post("/api/v1/files/discover", json={"path": "."}, headers=headers)
        assert discovery.status_code == 200 and discovery.json()["file_count"] == 2
        preview = client.post("/api/v1/files/organize-preview", json={"path": "."}, headers=headers)
        assert preview.status_code == 200 and preview.json()["mutations_performed"] is False
        assert all((settings.workspace_dir / name).exists() for name in ("a.txt", "b.txt"))
        outside = client.post("/api/v1/files/scan", json={"path": "../"}, headers=headers)
        assert outside.status_code == 422


def test_memory_create_search_and_activity_audit(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-token"}
        created = client.post("/api/v1/memories", json={"key": "editor", "value": "VS Code"}, headers=headers)
        assert created.status_code == 201
        memory_id = created.json()["id"]
        found = client.get("/api/v1/memories?q=VS%20Code", headers=headers).json()
        assert len(found) == 1 and found[0]["key"] == "editor"
        events = client.get("/api/v1/activity", headers=headers).json()
        assert any(event["event_type"] == "memory.created" and event["target_id"] == memory_id for event in events)


def test_ollama_status_reports_unavailable_model_without_faking_connection(settings: Settings) -> None:
    from app.integrations.ollama import check_ollama

    result = check_ollama(settings)
    assert result["connected"] is False
    assert result["model_available"] is False
    assert result["error"]


def test_browser_url_policy_blocks_local_targets() -> None:
    from app.integrations.browser import validate_browser_url

    assert validate_browser_url("https://example.com/path") == "https://example.com/path"
    for unsafe in ("file:///C:/Users", "http://127.0.0.1:8000", "http://192.168.1.10", "javascript:alert(1)"):
        with pytest.raises(ValueError):
            validate_browser_url(unsafe)


def test_public_browser_execution_is_disabled_at_all_tool_entry_points(settings: Settings) -> None:
    from app.integrations.browser import BROWSER_DISABLED_REASON, browser_status, read_public_page
    from app.services.planner import ALLOWED_ACTIONS
    from app.tools.registry import run_action, validate_action

    action = ActionProposal.model_validate({
        "kind": "browser.read_public_page",
        "description": "Read a public page",
        "args": {"url": "https://example.com/", "objective": "Summarize the page"},
    })
    assert "browser.read_public_page" not in ALLOWED_ACTIONS
    with pytest.raises(ValueError, match="temporarily disabled"):
        validate_action(action)
    with pytest.raises(ToolError, match="temporarily disabled"):
        run_action(settings, action.kind, action.args)
    with pytest.raises(RuntimeError, match="temporarily disabled"):
        read_public_page(settings, "https://example.com/", "Summarize the page")
    status = browser_status(settings)
    assert status["public_page_read_enabled"] is False
    assert status["automation_enabled"] is False
    assert BROWSER_DISABLED_REASON in status["reason"]


def test_filesystem_actions_are_advertised_only_when_safe_primitives_exist(settings: Settings) -> None:
    from app.services.planner import active_system_prompt, allowed_action_kinds
    from app.tools.registry import (
        DISABLED_ACTIONS, FILESYSTEM_ACTIONS, FILESYSTEM_READ_ACTIONS,
        filesystem_capability_status, validate_action,
    )

    supported = secure_relative_fs_available()
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-token"}
        integrations = client.get("/api/v1/integrations", headers=headers).json()
        status = client.get("/api/v1/system/status", headers=headers).json()["filesystem_foundation"]
    capability = filesystem_capability_status()
    assert integrations["filesystem"]["enabled"] is capability["enabled"] is supported
    assert integrations["filesystem"]["available_actions"] == capability["available_actions"]
    assert status["available_actions"] == capability["available_actions"]
    assert integrations["filesystem"]["delete_move_rename_bulk_cleanup_enabled"] is False
    assert status["available"] is supported
    assert status["delete_move_rename_bulk_cleanup_enabled"] is False
    assert "files.create_text" in DISABLED_ACTIONS
    assert "files.create_text" not in allowed_action_kinds()
    if supported:
        assert FILESYSTEM_READ_ACTIONS <= set(allowed_action_kinds())
        assert set(capability["available_actions"]) == FILESYSTEM_READ_ACTIONS
        assert "- files.list:" in active_system_prompt()
        assert "- files.create_text:" not in active_system_prompt()
    else:
        assert FILESYSTEM_ACTIONS <= DISABLED_ACTIONS.keys()
        assert not (FILESYSTEM_ACTIONS & set(allowed_action_kinds()))
        assert integrations["filesystem"]["reason"]
        assert all(name not in active_system_prompt() for name in FILESYSTEM_ACTIONS)
        action = ActionProposal.model_validate({"kind": "files.list", "description": "List files", "args": {}})
        with pytest.raises(ValueError, match="Filesystem tools are disabled"):
            validate_action(action)
        with pytest.raises(ToolError, match="Filesystem tools are disabled"):
            list_workspace(settings)


def test_simulated_windows_registry_rejects_filesystem_actions_and_planner_hides_them(
    monkeypatch: pytest.MonkeyPatch, settings: Settings,
) -> None:
    from app.services.planner import active_system_prompt, allowed_action_kinds, build_plan_schema
    from app.tools.registry import (
        DISABLED_ACTIONS, FILESYSTEM_ACTIONS, disabled_actions_for_platform,
        filesystem_capability_status, run_action, validate_action,
    )

    windows_policy = disabled_actions_for_platform("nt", False)
    for kind in FILESYSTEM_ACTIONS:
        monkeypatch.setitem(DISABLED_ACTIONS, kind, windows_policy[kind])

    capability = filesystem_capability_status()
    assert capability["enabled"] is False
    assert capability["available_actions"] == []
    assert set(capability["disabled_actions"]) == FILESYSTEM_ACTIONS
    assert not (FILESYSTEM_ACTIONS & set(allowed_action_kinds()))
    schema_kinds = build_plan_schema()["properties"]["actions"]["items"]["properties"]["kind"]["enum"]
    assert not (FILESYSTEM_ACTIONS & set(schema_kinds))
    assert all(f"- {kind}:" not in active_system_prompt() for kind in FILESYSTEM_ACTIONS)

    for kind, args in (
        ("files.list", {}),
        ("files.create_text", {"relative_path": "note.txt", "content": "x"}),
    ):
        action = ActionProposal.model_validate({"kind": kind, "description": "disabled test", "args": args})
        with pytest.raises(ValueError, match="Filesystem tools are disabled"):
            validate_action(action)
        with pytest.raises(ToolError, match="Filesystem tools are disabled"):
            run_action(settings, kind, args)


def test_windows_filesystem_disable_reason_is_explicit_without_running_windows_behavior() -> None:
    from app.tools.safe_fs import FILESYSTEM_DISABLED_REASON, FILESYSTEM_UNSUPPORTED_REASON, _platform_unavailable_reason

    # This exercises only reason selection for a supplied platform label; it is not a Windows runtime test.
    assert _platform_unavailable_reason("nt", False) == FILESYSTEM_DISABLED_REASON
    assert _platform_unavailable_reason("posix", False) == FILESYSTEM_UNSUPPORTED_REASON
    assert _platform_unavailable_reason("nt", True) is None


def test_settings_and_integrations_report_real_state_without_exposing_token(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        headers = {"Authorization": "Bearer test-token"}
        public_settings = client.get("/api/v1/settings", headers=headers)
        assert public_settings.status_code == 200
        assert "test-token" not in public_settings.text
        advertised = public_settings.json()["enabled_action_kinds"]
        assert "files.create_text" not in advertised
        assert "browser.read_public_page" not in advertised
        assert "files.list" in advertised if secure_relative_fs_available() else "files.list" not in advertised
        integrations = client.get("/api/v1/integrations", headers=headers)
        assert integrations.status_code == 200
        data = integrations.json()
        assert data["ollama"]["connected"] is False
        assert data["browser"]["automation_enabled"] is False
        assert data["browser"]["public_page_read_enabled"] is False
        assert "temporarily disabled" in data["browser"]["reason"]
        assert data["filesystem"]["enabled"] is secure_relative_fs_available()
        assert data["filesystem"]["delete_move_rename_bulk_cleanup_enabled"] is False
        assert data["telegram"]["enabled"] is False


def test_scheduler_recovers_a_persisted_queued_read_only_action(settings: Settings) -> None:
    import json
    from app.scheduler.background import BackgroundTaskScheduler

    database = Database(settings)
    database.initialize()
    task_id, action_id = str(uuid.uuid4()), str(uuid.uuid4())
    now = "2026-01-01T00:00:00+00:00"
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO tasks(id, request_text, plan_summary, status, created_at, updated_at) VALUES (?, ?, ?, 'queued', ?, ?)",
            (task_id, "Recover status", "Read system status", now, now),
        )
        connection.execute(
            "INSERT INTO actions(id, task_id, ordinal, kind, args_json, description, status, created_at) VALUES (?, ?, 0, 'system.status', ?, ?, 'queued', ?)",
            (action_id, task_id, json.dumps({}), "Read system status", now),
        )
    scheduler = BackgroundTaskScheduler(database, settings, workers=1)
    scheduler.recover()
    deadline = time.monotonic() + 4
    state = "queued"
    while time.monotonic() < deadline:
        with database.connect() as connection:
            row = connection.execute("SELECT status FROM actions WHERE id = ?", (action_id,)).fetchone()
        state = row["status"]
        if state in {"succeeded", "failed"}:
            break
        time.sleep(0.025)
    scheduler.close()
    assert state == "succeeded"
