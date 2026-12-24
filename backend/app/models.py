from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


WorkspaceId = Literal["developer", "placement_trainer", "higher_studies", "hackathon_builder"]
ProgressStatus = Literal["planned", "active", "completed", "paused"]

ActionKind = Literal[
    "system.status",
    "files.list",
    "files.find_by_name",
    "files.scan_duplicates",
    "files.organize_preview",
    "files.create_text",
    "browser.read_public_page",
    "reminders.create",
]


class ActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ActionKind
    description: str = Field(min_length=1, max_length=240)
    rationale: str = Field(default="", max_length=500)
    args: dict[str, Any] = Field(default_factory=dict)


class PlanProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1000)
    actions: list[ActionProposal] = Field(default_factory=list, max_length=8)
    clarification: str | None = Field(default=None, max_length=500)


class CreateTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: str = Field(min_length=1, max_length=4000)
    workspace_id: WorkspaceId | None = None

    @field_validator("request")
    @classmethod
    def trim_request(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Request cannot be blank")
        return value


class CreateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=4000)
    scope: str = Field(default="user", min_length=1, max_length=60)
    workspace_id: WorkspaceId | None = None

    @field_validator("key", "value", "scope")
    @classmethod
    def trim_text(cls, value: str) -> str:
        result = value.strip()
        if not result:
            raise ValueError("Field cannot be blank")
        return result


class UpdateMemoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str | None = Field(default=None, min_length=1, max_length=120)
    value: str | None = Field(default=None, min_length=1, max_length=4000)
    scope: str | None = Field(default=None, min_length=1, max_length=60)
    workspace_id: WorkspaceId | None = None

    @field_validator("key", "value", "scope")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        result = value.strip()
        if not result:
            raise ValueError("Field cannot be blank")
        return result


class CreateWorkspaceProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=160)
    notes: str = Field(default="", max_length=2000)
    status: ProgressStatus = "planned"
    target_date: date | None = None

    @field_validator("title")
    @classmethod
    def trim_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank")
        return value

    @field_validator("notes")
    @classmethod
    def trim_notes(cls, value: str) -> str:
        return value.strip()


class UpdateWorkspaceProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=160)
    notes: str | None = Field(default=None, max_length=2000)
    status: ProgressStatus | None = None
    target_date: date | None = None

    @field_validator("title")
    @classmethod
    def trim_optional_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Title cannot be blank")
        return value

    @field_validator("notes")
    @classmethod
    def trim_optional_notes(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class FileScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=500)
    root: Literal["workspace", "downloads"] = "workspace"


class OrganizePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=500)
    root: Literal["workspace", "downloads"] = "workspace"
