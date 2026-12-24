# JARVIS architecture

JARVIS is a local-first, single-user assistant. A local React dashboard sends authenticated requests to FastAPI. The backend can ask a local Ollama model for a strict typed plan, persists ordered steps in SQLite, executes only registered tools, verifies results, and pauses at approval gates. No model-generated command is executed.

![JARVIS component and data-flow diagram](docs/architecture.png)

Editable diagram source: [docs/architecture.mmd](docs/architecture.mmd).

## Runtime components

| Component | Technology | Responsibility |
|---|---|---|
| Dashboard | React, TypeScript, Vite, Tailwind | Tasks, approvals, system health, file previews, reminders, workspaces, memory and progress controls |
| API | FastAPI, Uvicorn | Authenticated loopback routes, CORS for configured local origins, app lifecycle |
| Workspace catalog | Fixed Python data | Four profile definitions, declared available/missing features, safe static planner guidance |
| Planner | Ollama over validated loopback HTTP | Strict structured plans and workspace guidance; public-page reading is disabled |
| Task manager | Python service | Persist requests/plans, workspace ID, validate typed tool inputs, maintain task state |
| Scheduler | Two-worker `ThreadPoolExecutor` | Sequential step execution, retry delay, durable checkpoints, restart recovery, reminder monitor |
| Tool registry | Pydantic argument models and closed executor table | Only route from a plan to a capability; fixed result verification |
| Memory manager | Python service + SQLite | Explicit global/workspace memory CRUD; matching context selection for planner tasks |
| Workspace manager | Python service + SQLite | Per-workspace progress CRUD with fixed ID validation and audit events |
| Persistence | SQLite with WAL and foreign keys | Tasks, actions, approvals, chat, memories, progress, reminders, settings, audit events |
| Local integrations | psutil, filesystem APIs, Playwright | System metrics and bounded POSIX read-only file metadata/hash operations; browser execution is disabled |
| Windows launchers | `setup.bat`, `start.bat`, `stop.bat` plus PowerShell | Dependency setup, health-checked manual start, tracked stop; no startup registration |

Default listeners are `127.0.0.1:8000` and `127.0.0.1:5173`. Data API routes require a bearer token generated locally or supplied by the operator. `/health` is unauthenticated and reports liveness only. FastAPI `/docs`, `/redoc`, and `/openapi.json` are also unauthenticated on loopback and expose API metadata, not task data.

## Request-to-result flow

1. `POST /api/v1/tasks` stores a user request and a `planning` task record. Planning currently happens synchronously in this HTTP request and can wait up to 120 seconds for local Ollama.
2. If a workspace ID is present, the task manager validates it against the four code-defined IDs, adds its fixed planning guidance, and passes only global memories plus memories matching that workspace. An unassigned task receives global memories only. Memories are untrusted preference context; the workspace tag is not an account-level security boundary.
3. Stored progress/milestone records are not automatically placed in the planner prompt. The workspace page reads/writes them separately through authenticated progress routes.
4. Ollama must return a JSON plan with at most eight ordered actions. Every action kind is a literal from the closed allowlist. Each tool has a strict Pydantic argument model that forbids extra fields.
5. The task manager persists all steps and the optional workspace ID. Read-only steps can queue; an approval-required step waits for permission. Later steps stay planned until earlier steps succeed and verify.
6. The scheduler executes one step at a time and records attempt/checkpoint/result/verification/activity. Only recognized transient failures on local read-only tools may retry, up to three attempts total.
7. The registered verifier—not model text—determines success. Failure stops the workflow. Rejected, expired, or ambiguous actions block automatic continuation.
8. On restart, queued work resumes. Interrupted local reads may retry within the remaining attempt limit. Interrupted writes and external requests become `needs_review` and are not replayed. Planning without a saved plan can be retried.
9. A requested resubmission that arrives while a worker is exiting is coalesced and retried after the active worker releases its claim.

## Registered tools

| Kind | Capability | Gate |
|---|---|---|
| `system.status` | Live psutil metrics and fixed threshold-based findings | Automatic read-only |
| `files.list` | Bounded metadata listing in `workspace` or `downloads` | Automatic read-only |
| `files.find_by_name` | Filename-only search | Automatic read-only |
| `files.scan_duplicates` | Exact duplicate groups using bounded SHA-256 hashing | Automatic read-only |
| `files.organize_preview` | Extension/name-based destination preview | Automatic read-only; never applies changes |
| `files.create_text` | Disabled on all platforms; directory-handle pinning cannot prevent a concurrent root/parent rename outside the configured location | Rejected by planner, registry, public settings, and executor; no approval is created |
| `browser.read_public_page` | Disabled pending connection-level SSRF protection; it is not offered by the planner | Blocked by planner, registry, and browser function; approval cannot enable it |
| `reminders.create` | Local one-time SQLite reminder with a definite future time | Exact approval and separate Execute |

The historical browser action kind remains in a schema for compatibility, but is not an active capability. There is no shell/PowerShell, arbitrary Python, `eval`, application automation, file move/delete/rename/overwrite, installation, settings change, outbound message, upload, or purchase tool. Workspace profiles do not add tools. Unknown action kinds fail schema validation before execution.

## Approval and audit records

Approval is bound to a canonical digest of the validated action kind and arguments. It expires after ten minutes. The approval click records permission but does not execute. A separate Execute request consumes the approval once. Reject, approve, and expiry transitions use state-guarded database updates. The task/action mutation and audit row are not universally committed in one shared transaction; see [audit limitations](docs/ENGINEERING_SECURITY_AUDIT.md).

## SQLite persistence and migrations

Fresh installs use `backend/app/schema.sql`. `Database.initialize()` enables WAL, foreign keys, and a busy timeout, then adds missing checkpoint/retry/workspace columns to older task/action/memory tables. Existing memories without a workspace tag migrate as global (`workspace_id = NULL`).

- `tasks`: request, plan, optional `workspace_id`, state, version, aggregate checkpoint.
- `actions`: ordered typed steps, arguments, state, attempts, results, checkpoints, verification.
- `approvals`: exact payload digest, decision, expiry, consumption state.
- `chat_messages`: submitted requests and assistant plan/clarification text.
- `memories`: explicit key/value/label plus nullable workspace owner.
- `workspace_progress`: workspace ID, goal title/notes/status/target date and timestamps.
- `reminders`: local schedule and acknowledgement state.
- `settings`, `audit_events`: local configuration and activity records.

Progress and memories are user-manageable in the dashboard. SQLite is not encrypted. Use a private per-user location; do not point it to a shared folder.

## File/network boundaries

File tools accept only configured workspace or Downloads roots. Paths are relative; parent traversal, explicit hidden path components, symlinks/reparse points during enumeration, and resolved paths outside the root are rejected or skipped. Recursive work is bounded by file count, depth, and a 25,000-entry ceiling. Duplicate hashing enforces byte limits while reading. Windows handle-level race protection is not implemented, so concurrent path substitution and hard-link/hash-consistency limits remain unresolved.

Ollama configuration is parsed and restricted to plain HTTP on loopback without credentials or paths. Public-page browser reading is disabled in the current working tree: DNS checks do not pin Chromium's actual connection to the checked IP. Planner, registry, and browser entry points fail closed until connection-level SSRF protection is implemented and tested.

## Windows startup boundary

The launch scripts set up pinned dependencies, check ports and local readiness, and track launched process trees. The backend also acquires an OS-managed per-data-directory lock before database initialization and releases it after scheduler shutdown. No Windows service, scheduled task, registry run key, or automatic startup entry is created. Scripts and Windows lock behavior were not executed on Windows for this revision.

## Module map

| Path | Purpose |
|---|---|
| `backend/app/main.py` | FastAPI app, middleware, lifecycle, generic error response |
| `backend/app/api/routes/` | Tasks, approvals, files, memories, reminders, workspaces, dashboard/system |
| `backend/app/config.py` | Local paths, token creation, loopback Ollama URL validation |
| `backend/app/models.py` | Strict workspace/progress/memory/task and action schemas |
| `backend/app/database.py`, `schema.sql` | SQLite lifecycle and additive schema migration |
| `backend/app/workspaces.py` | Fixed workspace definitions and planner guidance |
| `backend/app/services/planner.py` | Ollama prompt and strict plan validation |
| `backend/app/services/task_manager.py` | Task planning, scoped memory selection, task persistence/checkpointing |
| `backend/app/services/workspace_manager.py` | Local workspace progress CRUD |
| `backend/app/services/memory_manager.py` | Explicit scoped memory CRUD |
| `backend/app/services/approval_manager.py` | Exact payload approval/rejection/expiry and separate execution |
| `backend/app/scheduler/background.py` | Sequential worker, retry, restart recovery, reminders |
| `backend/app/tools/registry.py` | Typed closed allowlist, fixed executors, verification |
| `frontend/src/WorkspacesPage.tsx` | Workspace profiles, local progress and workspace task composer |
| `frontend/src/App.tsx` | Dashboard, task/approval/memory and other controls |
| `setup.bat`, `start.bat`, `stop.bat`, `scripts/` | Beginner Windows launch/process scripts |
| `docs/` | API, security, feature status, roadmap, audit and diagram |

## Validation status

Current working-tree Linux checks: Python compilation passed; **74 backend tests passed** with one upstream Starlette/AnyIO deprecation warning; **3 frontend API-origin tests passed**; React TypeScript/Vite production build passed. No live Ollama inference or live public-page request was made. Windows setup/start/stop, ACLs/reparse points, the Windows lock branch, and full browser/UI interactions remain unverified. See [Phase 1 working status](docs/PHASE1_WORKING_STATUS.md), [feature status](docs/FEATURES.md), and [security notes](docs/SECURITY.md).
