from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import PlanProposal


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
        api_token="workspace-test-token",
        cors_origins=("http://127.0.0.1:5173",),
        browser_data_dir=data / "browser-profile",
        downloads_dir=downloads,
    )


def headers() -> dict[str, str]:
    return {"Authorization": "Bearer workspace-test-token"}


def test_workspace_catalog_has_four_labeled_workspaces_and_requires_auth(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/workspaces").status_code == 401
        response = client.get("/api/v1/workspaces", headers=headers())
    assert response.status_code == 200
    items = response.json()
    assert [item["id"] for item in items] == ["developer", "placement_trainer", "higher_studies", "hackathon_builder"]
    assert all(item["name"] and item["available_now"] and item["not_yet_available"] for item in items)


def test_dashboard_cors_preflight_allows_workspace_patch_and_delete(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        for method in ("PATCH", "DELETE"):
            response = client.options(
                "/api/v1/workspaces/developer/progress/example",
                headers={
                    "Origin": "http://127.0.0.1:5173",
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
            assert method in response.headers["access-control-allow-methods"]


def test_progress_is_workspace_scoped_editable_persistent_and_deletable(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        created = client.post(
            "/api/v1/workspaces/developer/progress",
            json={"title": "Understand Python testing", "notes": "Review pytest fixtures", "status": "active", "target_date": "2027-01-15"},
            headers=headers(),
        )
        assert created.status_code == 201
        item = created.json()
        assert item["workspace_id"] == "developer"
        assert client.get("/api/v1/workspaces/higher_studies/progress", headers=headers()).json() == []
        updated = client.patch(
            f"/api/v1/workspaces/developer/progress/{item['id']}",
            json={"title": "Practice pytest", "notes": "Add fixtures and assertions", "status": "completed"},
            headers=headers(),
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "completed"
        assert updated.json()["title"] == "Practice pytest"

    with TestClient(create_app(settings)) as restarted:
        persisted = restarted.get("/api/v1/workspaces/developer/progress", headers=headers()).json()
        assert len(persisted) == 1 and persisted[0]["id"] == item["id"]
        assert persisted[0]["notes"] == "Add fixtures and assertions"
        assert restarted.delete(f"/api/v1/workspaces/developer/progress/{item['id']}", headers=headers()).status_code == 204
        assert restarted.get("/api/v1/workspaces/developer/progress", headers=headers()).json() == []
        assert restarted.delete(f"/api/v1/workspaces/developer/progress/{item['id']}", headers=headers()).status_code == 404


def test_memory_is_filterable_by_workspace_and_user_can_edit_or_delete(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        global_memory = client.post("/api/v1/memories", json={"key": "study_hours", "value": "2", "scope": "user"}, headers=headers()).json()
        developer_memory = client.post(
            "/api/v1/memories",
            json={"key": "editor_goal", "value": "Build a code portfolio", "scope": "learning", "workspace_id": "developer"},
            headers=headers(),
        ).json()
        placement_memory = client.post(
            "/api/v1/memories",
            json={"key": "target_role", "value": "Backend engineer", "workspace_id": "placement_trainer"},
            headers=headers(),
        ).json()

        developer = client.get("/api/v1/memories?workspace_id=developer", headers=headers()).json()
        global_only = client.get("/api/v1/memories?workspace_id=global", headers=headers()).json()
        assert {item["id"] for item in developer} == {global_memory["id"], developer_memory["id"]}
        assert {item["id"] for item in global_only} == {global_memory["id"]}
        assert placement_memory["id"] not in {item["id"] for item in developer}

        edited = client.patch(
            f"/api/v1/memories/{developer_memory['id']}",
            json={"value": "Read-only repository analysis first"},
            headers=headers(),
        )
        assert edited.status_code == 200
        assert edited.json()["value"] == "Read-only repository analysis first"
        moved = client.patch(
            f"/api/v1/memories/{developer_memory['id']}",
            json={"workspace_id": "higher_studies"},
            headers=headers(),
        )
        assert moved.status_code == 200
        assert moved.json()["workspace_id"] == "higher_studies"
        assert developer_memory["id"] not in {item["id"] for item in client.get("/api/v1/memories?workspace_id=developer", headers=headers()).json()}
        assert developer_memory["id"] in {item["id"] for item in client.get("/api/v1/memories?workspace_id=higher_studies", headers=headers()).json()}
        assert client.delete(f"/api/v1/memories/{developer_memory['id']}", headers=headers()).status_code == 204
        assert client.get(f"/api/v1/memories?workspace_id=developer", headers=headers()).json() == [global_memory]
        assert client.delete(f"/api/v1/memories/{developer_memory['id']}", headers=headers()).status_code == 404


def test_workspace_task_only_receives_global_and_matching_memories(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.task_manager as task_manager_module

    with TestClient(create_app(settings)) as client:
        for payload in (
            {"key": "global_pref", "value": "Concise explanations"},
            {"key": "dev_goal", "value": "Learn code review", "workspace_id": "developer"},
            {"key": "placement_goal", "value": "Practice interviews", "workspace_id": "placement_trainer"},
        ):
            assert client.post("/api/v1/memories", json=payload, headers=headers()).status_code == 201

        received: dict = {}

        def fake_plan(_settings, request, memories, *, workspace_id):
            received.update(request=request, memories=memories, workspace_id=workspace_id)
            return PlanProposal.model_validate({"summary": "A local workspace study plan", "actions": []})

        monkeypatch.setattr(task_manager_module, "create_plan", fake_plan)
        response = client.post(
            "/api/v1/tasks",
            json={"request": "Plan a code review learning session", "workspace_id": "developer"},
            headers=headers(),
        )
        assert response.status_code == 201
        task = response.json()
        assert task["workspace_id"] == "developer"
        assert received["workspace_id"] == "developer"
        assert received["request"] == "Plan a code review learning session"
        assert {memory["key"] for memory in received["memories"]} == {"global_pref", "dev_goal"}
        task_id = task["id"]

    with TestClient(create_app(settings)) as restarted:
        persisted = restarted.get(f"/api/v1/tasks/{task_id}", headers=headers())
        assert persisted.status_code == 200
        assert persisted.json()["workspace_id"] == "developer"


def test_unassigned_task_receives_global_memories_only(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.task_manager as task_manager_module

    with TestClient(create_app(settings)) as client:
        for payload in (
            {"key": "global_pref", "value": "Concise explanations"},
            {"key": "dev_goal", "value": "Learn code review", "workspace_id": "developer"},
        ):
            assert client.post("/api/v1/memories", json=payload, headers=headers()).status_code == 201

        received: dict = {}

        def fake_plan(_settings, request, memories):
            received.update(request=request, memories=memories)
            return PlanProposal.model_validate({"summary": "A general local plan", "actions": []})

        monkeypatch.setattr(task_manager_module, "create_plan", fake_plan)
        response = client.post("/api/v1/tasks", json={"request": "Plan a general study session"}, headers=headers())
        assert response.status_code == 201
        assert response.json().get("workspace_id") is None
        assert {memory["key"] for memory in received["memories"]} == {"global_pref"}


def test_invalid_workspace_ids_and_progress_fields_are_rejected(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/v1/tasks", json={"request": "test", "workspace_id": "unknown"}, headers=headers()).status_code == 422
        assert client.post("/api/v1/memories", json={"key": "x", "value": "y", "workspace_id": "unknown"}, headers=headers()).status_code == 422
        assert client.post("/api/v1/workspaces/unknown/progress", json={"title": "x"}, headers=headers()).status_code == 404
        assert client.post("/api/v1/workspaces/developer/progress", json={"title": "   ", "status": "unknown"}, headers=headers()).status_code == 422
        assert client.patch("/api/v1/workspaces/developer/progress/nope", json={}, headers=headers()).status_code == 422


def test_planner_adds_only_the_selected_fixed_workspace_guidance(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.planner import create_plan

    model_response = {"message": {"content": json.dumps({"summary": "Practice plan", "actions": []})}}
    requests: list[urllib.request.Request] = []

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self) -> bytes:
            return json.dumps(model_response).encode("utf-8")

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        requests.append(request)
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    create_plan(settings, "Practice a mock interview", [], workspace_id="placement_trainer")
    messages = json.loads(requests[0].data)["messages"]
    assert len(messages) == 3
    assert messages[1]["role"] == "system"
    assert "LeetCode" in messages[1]["content"] and "no LeetCode connector" in messages[1]["content"]
    assert json.loads(messages[2]["content"])["request"] == "Practice a mock interview"
