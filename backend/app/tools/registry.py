from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..config import Settings
from ..database import Database
from ..integrations.browser import BROWSER_DISABLED_REASON, validate_browser_url
from ..services.reminder_manager import ReminderManager
from ..models import ActionProposal
from .safe_fs import (
    FILESYSTEM_WRITE_DISABLED_REASON,
    _platform_unavailable_reason,
    filesystem_unavailable_reason,
)
from .files import (
    ToolError,
    create_new_text_file,
    discover_files,
    find_by_name,
    find_duplicates,
    list_workspace,
    organize_preview,
    verify_created_text,
)
from .system import get_system_status


class DisabledActionError(ValueError):
    """Raised when a typed action is intentionally unavailable for safety."""


FILESYSTEM_READ_ACTIONS = frozenset({
    "files.list",
    "files.find_by_name",
    "files.scan_duplicates",
    "files.organize_preview",
})
FILESYSTEM_WRITE_ACTIONS = frozenset({"files.create_text"})
FILESYSTEM_ACTIONS = FILESYSTEM_READ_ACTIONS | FILESYSTEM_WRITE_ACTIONS


def disabled_actions_for_platform(platform_name: str, primitives_available: bool) -> dict[str, str]:
    """Return the fail-closed action map for a supplied platform capability pair."""
    disabled = {
        "browser.read_public_page": BROWSER_DISABLED_REASON,
        "files.create_text": FILESYSTEM_WRITE_DISABLED_REASON,
    }
    unavailable = _platform_unavailable_reason(platform_name, primitives_available)
    if unavailable:
        disabled.update({kind: unavailable for kind in FILESYSTEM_ACTIONS})
    return disabled


DISABLED_ACTIONS = {
    "browser.read_public_page": BROWSER_DISABLED_REASON,
    "files.create_text": FILESYSTEM_WRITE_DISABLED_REASON,
}
_filesystem_reason = filesystem_unavailable_reason()
if _filesystem_reason:
    DISABLED_ACTIONS.update({kind: _filesystem_reason for kind in FILESYSTEM_ACTIONS})


def filesystem_capability_status() -> dict[str, Any]:
    unavailable = filesystem_unavailable_reason()
    disabled = {kind: DISABLED_ACTIONS[kind] for kind in FILESYSTEM_ACTIONS if kind in DISABLED_ACTIONS}
    available = sorted(FILESYSTEM_ACTIONS - disabled.keys())
    reason = unavailable or (next(iter(disabled.values()), None) if not available else None)
    return {
        "enabled": bool(available),
        "available_actions": available,
        "disabled_actions": disabled,
        "delete_move_rename_bulk_cleanup_enabled": False,
        "reason": reason,
    }


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ListFilesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=500)
    limit: int = Field(default=50, ge=1, le=100)
    root: Literal["workspace", "downloads"] = "workspace"


class FindByNameArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    terms: list[str] = Field(min_length=1, max_length=8)
    path: str = Field(default=".", min_length=1, max_length=500)
    root: Literal["workspace", "downloads"] = "workspace"
    max_files: int = Field(default=5000, ge=1, le=5000)
    max_depth: int = Field(default=10, ge=0, le=12)

    @field_validator("terms")
    @classmethod
    def validate_terms(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value]
        if not all(cleaned) or any(len(item) > 80 for item in cleaned):
            raise ValueError("Search terms must be non-empty and at most 80 characters")
        return cleaned


class FileScanArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=500)
    root: Literal["workspace", "downloads"] = "workspace"
    max_files: int = Field(default=2000, ge=1, le=5000)
    max_depth: int = Field(default=8, ge=0, le=12)


class OrganizeArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=500)
    root: Literal["workspace", "downloads"] = "workspace"
    max_files: int = Field(default=2000, ge=1, le=5000)


class CreateTextArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relative_path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=50_000)


class BrowserReadArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=8, max_length=2000)
    objective: str = Field(min_length=1, max_length=500)

    @field_validator("url")
    @classmethod
    def safe_public_url(cls, value: str) -> str:
        return validate_browser_url(value)


class ReminderCreateArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=240)
    due_at: datetime

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Reminder title cannot be blank")
        return value

    @field_validator("due_at")
    @classmethod
    def validate_due_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Reminder due_at must include a timezone offset")
        now = datetime.now(timezone.utc)
        normalized = value.astimezone(timezone.utc)
        if normalized <= now:
            raise ValueError("Reminder due_at must be in the future")
        if normalized > now + timedelta(days=365):
            raise ValueError("Reminders may be scheduled no more than one year ahead")
        return value


ARG_MODELS = {
    "system.status": EmptyArgs,
    "files.list": ListFilesArgs,
    "files.find_by_name": FindByNameArgs,
    "files.scan_duplicates": FileScanArgs,
    "files.organize_preview": OrganizeArgs,
    "files.create_text": CreateTextArgs,
    "browser.read_public_page": BrowserReadArgs,
    "reminders.create": ReminderCreateArgs,
}


def enabled_action_kinds() -> list[str]:
    return sorted(kind for kind in ARG_MODELS if kind not in DISABLED_ACTIONS)


READ_ONLY_ACTIONS = frozenset({
    "system.status",
    "files.list",
    "files.find_by_name",
    "files.scan_duplicates",
    "files.organize_preview",
})


def validate_action(action: ActionProposal) -> dict[str, Any]:
    if action.kind in DISABLED_ACTIONS:
        raise DisabledActionError(DISABLED_ACTIONS[action.kind])
    model = ARG_MODELS.get(action.kind)
    if model is None:
        raise ValueError(f"Unsupported action kind: {action.kind}")
    try:
        parsed = model.model_validate(action.args)
    except ValidationError as exc:
        raise ValueError(f"Invalid arguments for {action.kind}: {exc}") from exc
    return parsed.model_dump(mode="json")


def run_action(settings: Settings, kind: str, args: dict[str, Any]) -> dict:
    if kind in DISABLED_ACTIONS:
        raise ToolError(DISABLED_ACTIONS[kind])
    if kind == "system.status":
        return get_system_status()
    if kind == "files.list":
        return list_workspace(settings, **args)
    if kind == "files.find_by_name":
        return find_by_name(settings, **args)
    if kind == "files.scan_duplicates":
        return find_duplicates(settings, **args)
    if kind == "files.organize_preview":
        return organize_preview(settings, **args)
    if kind == "files.create_text":
        return create_new_text_file(settings, **args)
    if kind == "browser.read_public_page":
        raise ToolError(DISABLED_ACTIONS[kind])
    if kind == "reminders.create":
        database = Database(settings)
        database.initialize()
        return ReminderManager(database).create(**args)
    raise ToolError(f"No executor is registered for action kind: {kind}")


def verify_action(settings: Settings, kind: str, args: dict[str, Any], result: Any) -> dict:
    if kind in DISABLED_ACTIONS:
        raise ValueError(DISABLED_ACTIONS[kind])
    if not isinstance(result, dict) or result.get("error"):
        raise ValueError("Tool did not return a structured success result")
    checks: list[str] = []
    if kind == "system.status":
        required = ("cpu_percent", "memory_percent", "disk_percent", "disk_free_bytes", "health_findings")
        if any(key not in result for key in required) or not isinstance(result["health_findings"], list):
            raise ValueError("System status result is incomplete")
        checks.append("system metric fields and health findings are present")
    elif kind == "files.list":
        if not isinstance(result.get("items"), list) or result.get("root_name") != args["root"]:
            raise ValueError("File listing result does not match the requested root")
        checks.append("listing is bounded and scoped to the selected root")
    elif kind == "files.find_by_name":
        matches = result.get("matches")
        if not isinstance(matches, list) or result.get("searched_filenames_only") is not True:
            raise ValueError("Filename search did not return its read-only evidence")
        terms = [term.casefold() for term in args["terms"]]
        if any(not any(term in str(item.get("name", "")).casefold() for term in terms) for item in matches):
            raise ValueError("Filename search result contains a non-matching item")
        checks.append("all returned matches satisfy the filename filter")
    elif kind == "files.scan_duplicates":
        if result.get("read_only") is not True or not isinstance(result.get("duplicates"), list):
            raise ValueError("Duplicate scan did not confirm read-only results")
        checks.append("duplicate evidence returned without filesystem mutation")
    elif kind == "files.organize_preview":
        if result.get("mutations_performed") is not False or not isinstance(result.get("suggestions"), list):
            raise ValueError("Organization preview did not confirm that it is non-mutating")
        checks.append("preview contains suggestions and reports no mutations")
    elif kind == "files.create_text":
        relative = args["relative_path"]
        if result.get("created") is not True or not verify_created_text(settings, relative, args["content"]):
            raise ValueError("Created file content does not match the approved payload")
        checks.append("new file exists within the workspace with exact approved content")
    elif kind == "browser.read_public_page":
        final_url = validate_browser_url(str(result.get("final_url", "")))
        if not result.get("read_only") or not result.get("page_text") or result.get("external_request_approved") is not True:
            raise ValueError("Public-page read result is missing approval or page evidence")
        if not isinstance(result.get("summary"), (str, type(None))):
            raise ValueError("Local page summary has an invalid type")
        checks.append(f"public page text extracted from {final_url}")
        if result.get("summary"):
            checks.append("summary produced by the configured local model")
    elif kind == "reminders.create":
        reminder_id = result.get("id")
        reminder = ReminderManager(Database(settings)).get(str(reminder_id)) if reminder_id else None
        if reminder is None or reminder["title"] != args["title"]:
            raise ValueError("Reminder was not found in the local database after creation")
        if reminder["due_at"] != datetime.fromisoformat(args["due_at"]).astimezone(timezone.utc).isoformat(timespec="seconds"):
            raise ValueError("Stored reminder time does not match the approved plan")
        checks.append("reminder is present in SQLite with the approved title and due time")
    else:
        raise ValueError(f"No verification procedure is registered for {kind}")
    return {"status": "passed", "checks": checks, "verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
