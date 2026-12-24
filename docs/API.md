# JARVIS API reference

The supplied launcher binds the API to `http://127.0.0.1:8000`. `/health` is an unauthenticated liveness check. Every `/api/v1` endpoint requires:

```http
Authorization: Bearer YOUR_LOCAL_JARVIS_TOKEN
```

The token is generated locally and stored at `%LOCALAPPDATA%\JARVIS\api-token.txt` unless `JARVIS_API_TOKEN` is set. Do not share it. The frontend accepts only a loopback `VITE_API_URL` before sending the token.

FastAPI `/docs`, `/redoc`, and `/openapi.json` are unauthenticated but should remain bound to loopback. They expose API metadata, not task records. Most route responses use generic Python dictionaries rather than explicit Pydantic response models, so this manual reference is the stable human-readable contract; generated OpenAPI response schemas are incomplete.

## Authentication, CORS, and common responses

CORS allows only configured origins (the supplied local frontend origin by default), methods `GET`, `POST`, `PATCH`, `DELETE`, and headers `Authorization` and `Content-Type`. Workspace memory/progress `PATCH` and `DELETE` preflight were covered by a backend regression test.

| Status | Meaning |
|---|---|
| `200` | Read or state transition succeeded |
| `201` | Task, memory, or workspace progress item created |
| `204` | Memory or progress item deleted |
| `401` | Missing or invalid bearer token |
| `403` | Requested run operation is not eligible as read-only |
| `404` | Requested resource or workspace was not found |
| `409` | Current state does not allow the requested transition |
| `422` | Request validation or bounded file-policy failure |
| `500` | Unexpected server error; response does not include exception text |

Task planning currently runs synchronously inside `POST /api/v1/tasks` and can wait up to 120 seconds for local Ollama. If planning fails, the endpoint still returns the persisted task with `status: planning_failed`; retry via its task ID.

## Health and status

| Method and path | Purpose |
|---|---|
| `GET /health` | Unauthenticated liveness only |
| `GET /api/v1/system/status` | Current CPU, memory, disk, process count, platform, boot time, threshold findings, browser foundation status, and `filesystem_foundation` availability/reason; records a system-read audit event |
| `GET /api/v1/ollama/status` | Ollama connection, configured model availability, model names/details, safe error category |
| `GET /api/v1/settings` | Local paths and public configuration; never returns the API token |
| `GET /api/v1/integrations` | Ollama, browser package status with `public_page_read_enabled: false`, registry-backed filesystem `enabled`/`available_actions`/`disabled_actions`/`reason`, disabled Telegram status |

## Tasks, planning, and chat

| Method and path | Query/body | Purpose |
|---|---|---|
| `GET /api/v1/tasks?limit=20` | `limit`: 1–50, default 20 | List recent tasks |
| `POST /api/v1/tasks` | `{"request":"...","workspace_id":"developer"}`; `workspace_id` is optional | Persist request and create up to eight typed steps; valid IDs are listed below |
| `GET /api/v1/tasks/{task_id}` | None | Read task, workspace ID, actions, arguments, rationale, result, checkpoint, verification, and approval state |
| `POST /api/v1/tasks/{task_id}/resume-planning` | Empty body | Retry planning if no plan was persisted |
| `POST /api/v1/actions/{action_id}/run` | Empty body | Queue a registered local read-only step if predecessors succeeded |
| `GET /api/v1/chat/messages?limit=100` | `limit`: 1–500 | List stored user requests and assistant plan/clarification messages |

Task `request` is trimmed, nonblank, and at most 4,000 characters. Workspace ID must be one of `developer`, `placement_trainer`, `higher_studies`, or `hackathon_builder`; unknown IDs return `422`. Tasks without a workspace remain unassigned.

For an assigned task, the planner receives fixed code-defined guidance for that workspace and only matching explicit memory plus global memories. An unassigned task receives global memories only. Stored workspace progress records are **not** automatically inserted into the planner prompt. Workspace guidance does not create integrations or execution capabilities.

Task status values include `planning`, `planning_failed`, `planning_interrupted`, `needs_input`, `queued`, `running`, `retry_wait`, `awaiting_approval`, `needs_review`, `completed`, `failed`, and `blocked`. Step statuses include `planned`, `queued`, `running`, `retry_wait`, `pending_approval`, `approved`, `needs_review`, `succeeded`, `failed`, `rejected`, and `expired`.

## Workspaces and progress

All four routes require authentication.

| Method and path | Body/query | Purpose |
|---|---|---|
| `GET /api/v1/workspaces` | None | List the fixed four workspace profiles, focus areas, current foundations, and explicitly missing capabilities |
| `GET /api/v1/workspaces/{workspace_id}/progress` | None | List progress for one workspace |
| `POST /api/v1/workspaces/{workspace_id}/progress` | `{"title":"Finish arrays","notes":"Optional","status":"planned","target_date":"2027-01-15"}` | Create a locally stored goal/milestone; returns `201` |
| `PATCH /api/v1/workspaces/{workspace_id}/progress/{item_id}` | Any subset of editable fields | Update title, notes, status, or target date |
| `DELETE /api/v1/workspaces/{workspace_id}/progress/{item_id}` | None | Delete one progress item; returns `204` |

Valid status values are `planned`, `active`, `paused`, and `completed`. Title is trimmed and limited to 160 characters; notes are trimmed and limited to 2,000 characters; `target_date` is optional ISO date. Unknown workspace paths return `404`, invalid fields return `422`, and an empty update body is rejected. Progress items are filtered by workspace at the database query; create/update/delete operations emit local audit events.

## Approvals and restricted execution

| Method and path | Purpose |
|---|---|
| `GET /api/v1/approvals` | List unexpired actions waiting for approval and sweep expired decisions |
| `POST /api/v1/actions/{action_id}/approve` | Approve the exact validated payload; this does not execute it |
| `POST /api/v1/actions/{action_id}/reject` | Reject an action still waiting for approval |
| `POST /api/v1/actions/{action_id}/execute` | Separately execute one enabled approved action (currently local reminder creation); approval is single-use and expires after 10 minutes |

Only `reminders.create` currently uses the approval plus separate Execute flow. `files.create_text` is disabled on every platform because the POSIX directory-descriptor model cannot guarantee location containment during a concurrent root/parent rename; the planner, registry, public settings, and executor all reject it. On Windows all filesystem actions are disabled. Read-only steps run sequentially. Approval/rejection state races return `409`. Public-page reading is disabled at planner, registry, and browser-function boundaries; it cannot be enabled by installing Chromium or approving a task.

## File endpoints

All file paths are relative to the configured `workspace` or `downloads` root; `path` defaults to `.`.

| Method and path | Body | Purpose |
|---|---|---|
| `POST /api/v1/files/discover` | `{"root":"workspace","path":"."}` | Read bounded file metadata; does not return file contents |
| `POST /api/v1/files/scan` | Same shape | Find exact duplicate groups by size and SHA-256; never deletes |
| `POST /api/v1/files/organize-preview` | Same shape | Return proposed categories/conflicts; never moves or renames |

On supported POSIX systems, paths reject absolute paths, parent traversal, explicit hidden components, links, and locations outside the selected configured directory. Traversal is relative to a pinned directory descriptor; cross-device descendants and hard-linked files are rejected, and traversal, depth, file counts, and bytes read are bounded. Results may report `truncated: true`.

On Windows in this build, all filesystem actions are disabled because tested handle-relative NTFS junction/reparse-point protection is not available. The planner omits those actions, the registry rejects them, and direct read-only file endpoints fail closed with `422`; `GET /api/v1/integrations` and `GET /api/v1/system/status` report the enabled list, per-action disabled reasons, and overall reason. This is a deliberate limitation, not evidence of Windows filesystem safety.

On supported POSIX systems, the active typed planner registry supports read-only `files.list`, filename-only `files.find_by_name`, `files.scan_duplicates`, and `files.organize_preview`, plus `system.status` and approved `reminders.create`. These are planner actions, not separate HTTP endpoints. `files.create_text` is disabled everywhere, rejected at the executor, and not included in the planner schema. File read/hash helpers compare identity and metadata before and after; they are not an OS-level snapshot against a hostile same-user writer. POSIX token, SQLite/WAL/SHM, schema, log, and lock paths use private-directory, no-follow, and identity checks where available; same-user rename races and Windows ACL/reparse-point verification remain limitations. See [SECURITY.md](SECURITY.md). The historical `browser.read_public_page` action kind remains in a compatibility schema but is blocked by validation and execution, and is not in the planner allowlist.

## Memories, reminders, and activity

| Method and path | Query/body | Purpose |
|---|---|---|
| `GET /api/v1/memories?q=&limit=50&workspace_id=` | `q` max 120, `limit` 1–100; workspace filter optional | List/search memories |
| `POST /api/v1/memories` | `{"key":"preferred_editor","value":"VS Code","scope":"user","workspace_id":"developer"}` | Create explicit memory; `workspace_id` optional/null |
| `PATCH /api/v1/memories/{memory_id}` | Any subset of `key`, `value`, `scope`, `workspace_id` | Edit memory or change ownership; explicit `workspace_id: null` moves it to global |
| `DELETE /api/v1/memories/{memory_id}` | None | Delete selected memory; returns `204` |
| `GET /api/v1/reminders` | None | List scheduled/due reminders, refreshing overdue state |
| `POST /api/v1/reminders/{reminder_id}/acknowledge` | Empty body | Acknowledge a due reminder |
| `GET /api/v1/activity?limit=50` | `limit` 1–200 | List local audit events |

Memory key max 120 characters, value max 4,000, and label (`scope`) max 60. Workspace ID must be a supported fixed ID or null. With no workspace filter, the list can include all memories. `workspace_id=global` returns only global memories; `workspace_id=<valid ID>` returns global plus that workspace's memories. The dashboard provides filters and explicit edit/delete controls; deletion asks for confirmation. Legacy memories migrate as global. Mutations emit audit events.

Memory workspace tags organize planner context but are not a separate user-account authorization boundary. Memory text remains untrusted. Reminder creation is an approved planner action, not a standalone create endpoint. Reminder title and timezone-aware future time are required; supported horizon is one year. Reminders are local only and do not send an OS notification.

## Supported planner actions and security boundary

On supported POSIX systems, the planner allowlist contains `system.status`, the five `files.*` actions, and `reminders.create`; on Windows the filesystem actions are filtered out. `browser.read_public_page` is unavailable pending connection-level SSRF protection. Each active action has a typed Pydantic model and fixed executor. No endpoint or tool accepts a shell command. Repository contents, test execution, Git operations, LeetCode, scholarly search, deployment, and third-party API integrations are not implemented.

## Windows Command Prompt examples

```bat
curl.exe -H "Authorization: Bearer YOUR_LOCAL_JARVIS_TOKEN" http://127.0.0.1:8000/api/v1/workspaces
curl.exe -X POST -H "Authorization: Bearer YOUR_LOCAL_JARVIS_TOKEN" -H "Content-Type: application/json" -d "{\"request\":\"Plan an arrays study session\",\"workspace_id\":\"placement_trainer\"}" http://127.0.0.1:8000/api/v1/tasks
```

Use `http://127.0.0.1:5173` for the dashboard. No paid API is required; first-time dependency/model/browser downloads may need internet.
