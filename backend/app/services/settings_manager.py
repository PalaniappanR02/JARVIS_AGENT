from __future__ import annotations

from ..config import Settings
from ..tools.registry import DISABLED_ACTIONS, enabled_action_kinds


def public_settings(settings: Settings) -> dict:
    return {
        "data_directory": str(settings.data_dir),
        "workspace_directory": str(settings.workspace_dir),
        "downloads_directory": str(settings.downloads_dir) if settings.downloads_dir else None,
        "ollama_url": settings.ollama_url,
        "ollama_model": settings.ollama_model,
        "api_token_configured": bool(settings.api_token),
        "api_token_exposed": False,
        "maximum_parallel_tasks": 2,
        "workflow_execution": "sequential within each task",
        "maximum_steps_per_plan": 8,
        "automatic_startup_enabled": False,
        "enabled_action_kinds": enabled_action_kinds(),
        "disabled_capabilities": [
            "PowerShell or shell execution",
            "arbitrary Python or eval",
            "browser login, clicking, forms, downloads, uploads, or purchases",
            "public-page reading: " + DISABLED_ACTIONS["browser.read_public_page"],
            "Telegram sending",
            "file moves, renames, overwrites, or deletes",
            "files.create_text: " + DISABLED_ACTIONS["files.create_text"],
            "Windows settings changes and installations",
        ],
    }
