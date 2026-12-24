from pathlib import Path

from app.config import Settings
from app.database import Database
from app.models import CreateTaskRequest, PlanProposal
from app.services.memory_manager import MemoryManager
from app.services.task_manager import TaskManager


def test_task_planner_receives_explicit_memories(tmp_path: Path, monkeypatch) -> None:
    import app.services.task_manager as task_manager_module

    data_dir = tmp_path / "data"
    workspace = tmp_path / "workspace"
    data_dir.mkdir()
    workspace.mkdir()
    settings = Settings(
        data_dir=data_dir,
        workspace_dir=workspace,
        ollama_url="http://127.0.0.1:11434",
        ollama_model="test-model",
        api_token="local-test-token",
        cors_origins=(),
    )
    database = Database(settings)
    database.initialize()
    MemoryManager(database).create("preferred_editor", "VS Code")
    received = {}
    proposal = PlanProposal.model_validate({
        "summary": "Check status using saved preferences",
        "actions": [{"kind": "system.status", "description": "Read local system status", "args": {}}],
    })

    def fake_plan(_settings, request, memories):
        received["request"] = request
        received["memories"] = memories
        return proposal

    monkeypatch.setattr(task_manager_module, "create_plan", fake_plan)
    manager = TaskManager(database, settings)
    manager.create_task(CreateTaskRequest(request="Check system status"))
    assert received["request"] == "Check system status"
    assert received["memories"] == [{"key": "preferred_editor", "value": "VS Code", "scope": "user"}]
