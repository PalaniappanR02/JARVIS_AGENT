# JARVIS feature status — Phase 1 working tree

This file describes the current working tree, which is based on the R3 recovery checkpoint but is not packaged as a new release. Critical-remediation Linux evidence (2026-12-24): Python compilation passed; **74 backend tests passed** with one upstream Starlette/AnyIO deprecation warning; **3 frontend API-origin tests passed** and the production build succeeded. New tests cover fail-closed file creation and internal-state-path redirection in disposable directories. Windows setup/start/stop, effective ACLs, NTFS reparse points, and the Windows lock branch remain unverified; all Windows filesystem actions are disabled.

## Implemented and tested in the current environment

| Feature | Current implementation | Evidence and limits |
|---|---|---|
| Local task planning | Ollama structured JSON plan with up to eight typed steps, explanations, workspace guidance, and clarification responses | Planner/request tests use simulated Ollama responses; live Ollama not run. Planning is synchronous and can wait up to 120 seconds. |
| Sequential workflows | Ordered, persisted actions with per-step result verification and checkpoints | TestClient workflow and local tool tests. |
| Restart recovery | Queued reads resume; interrupted ambiguous writes become `needs_review`; interrupted planning can be replanned | Simulated restart/recovery tests; not a Windows process-kill test. |
| Single-instance ownership | Nonblocking OS lock on the configured data directory; acquired before database initialization/recovery and released after scheduler shutdown | Same-process, competing FastAPI startup, and forced-process-termination tests passed on Linux. Windows `msvcrt` branch is unverified. |
| Permission workflow | Exact payload digest, approval/rejection/expiry, separate Execute, bounded retry/expiry gates | Backend tests; no adversarial multi-process stress test. |
| System status | CPU, memory, disk, process count, threshold findings via psutil | TestClient reads local metrics; not repair or full diagnostics. |
| File discovery and filename search | On supported POSIX systems, bounded metadata listing and filename-only matching through a pinned directory descriptor; rejects symlinks, cross-device descendants, hard-linked files, and path traversal | Linux disposable-directory tests include symlink and parent substitution. Does not extract document contents. All filesystem actions are disabled on Windows because this build lacks tested NTFS handle-relative/reparse protection. |
| Duplicate scan | On supported POSIX systems, SHA-256 exact duplicate grouping with per-file/total byte limits and open-handle identity/size/timestamp/link-count checks | Temporary-file adversarial tests cover hard links, file replacement, and mutation while hashing; no deletes. This detects observed changes but is not an OS-level snapshot against a hostile same-user writer. Windows file tools are disabled. |
| Organization preview | On supported POSIX systems, category/collision suggestions through safe relative traversal, without moving, renaming, or creating directories | Tests assert non-mutating behavior. Windows file tools are disabled. |
| Text-file creation | Disabled on every platform because a pinned directory handle does not guarantee the root/parent remains at its configured location during a concurrent rename | Registry, planner, settings, and executor reject creation. Adversarial disposable tests verify nested/root moves, parent substitution, concurrent rename attempts, and no outside file creation. |
| Internal state paths | On POSIX, mode-0700 state directory; mode-0600 token/database/log/lock files; no-follow opens and identity checks; schema reads avoid symlinked parents | Disposable tests cover token, SQLite/WAL/SHM, log, and lock redirection. SQLite's pathname API and same-user races remain limitations. Windows DACL and reparse behavior is not verified. |
| Explicit memory | SQLite create/search/filter/edit/reassign/delete with global or workspace ownership | Persistence/filter/update/delete tests; UI interactions are not comprehensively automated. |
| Workspace progress | SQLite goals/milestones with title, notes, optional date, and planned/active/paused/completed status | Tests cover CRUD, workspace isolation, and persistence across a fresh app instance. |
| Workspace task context | Four fixed profiles, workspace ID persisted on tasks, fixed guidance and global-plus-matching memories sent to local planner | Tests verify selected guidance and memory selection; no specialist tools are supplied. |
| Local reminders | Approved one-time SQLite reminder, due transition and acknowledgment | SQLite-backed API tests; no calendar/email or OS notification. |
| Browser execution status | Public-page reading is disabled in planner, registry, and browser function until Chromium connections can be pinned to validated public IPs and tested | Regression tests verify blocked plans create no approval/action and the status endpoint reports disabled. No live browser request is made. |
| Frontend API destination guard | A shared loopback-only API-origin validator protects the bearer token from configured remote destinations | Three Node built-in tests cover loopback acceptance and invalid/remote/credential/query/fragment rejection. This is not a component/browser suite. |
| Windows setup scripts | PowerShell setup/start/stop scripts, `.bat` wrappers, dependency checks, local readiness probing and process tracking | Static inspection only; no Windows execution. See [Windows checklist](WINDOWS_TEST_CHECKLIST.md). |

## Four workspace capability status

| Workspace | Available now | Not implemented |
|---|---|---|
| Developer | Generic local task planning, bounded filename/metadata discovery on supported POSIX platforms, scoped memories, manual goals/milestones | Repository source reading, grounded code explanation, code/test execution, Git operations, project scaffolding |
| Placement Trainer | Generic local planning, manual goals/milestones and scoped memories; existing local reminders | LeetCode sync, built-in DSA/aptitude bank, automated scoring, mock interview sessions, résumé evaluation |
| Higher Studies | Generic planning for user-provided topics, manual goals/milestones and scoped memories | GATE content/question bank, PDF/paper ingestion/annotation, scholarly search/citation verification, automatic academic progress |
| Hackathon Builder | Generic planning, manual milestones and scoped memories | Competitor research workflow, prototype scaffolding/code generation, third-party API integrations, test/deployment assistance, pitch/demo generator |

Workspace planner guidance is framing, not a verified subject-matter engine. Workspace progress is not automatically passed into prompts. JARVIS does not claim to have independently inspected materials it cannot read.

## Phase 1 limitations and remaining work

- Public-page reading is **disabled**, not merely awaiting Chromium installation. Connection-level SSRF protection is not implemented.
- POSIX user-facing read-only filesystem tools use descriptor-relative no-follow traversal. File creation is disabled everywhere because the directory-handle model does not establish location containment through concurrent rename. Same-user concurrent mutation during reads is detected through observed identity/metadata/size changes, not prevented by a mandatory lock or snapshot; do not use shared or adversarially modified roots. Windows tools are explicitly disabled, and NTFS junction/reparse-point behavior has not been tested.
- POSIX internal token, SQLite/WAL/SHM, log-rotation, and instance-lock paths use private directory permissions, no-follow opens, and identity validation where practical. SQLite still accepts a pathname, and a hostile same-user process may race a directory rename. Windows checks visible reparse points but relies on the current user's LocalAppData ACL; DACL and handle-relative state behavior are not independently verified.
- Task planning is synchronous during creation and can wait up to 120 seconds; no user-facing cancellation API exists. Shutdown can wait for a blocking worker.
- Business state and audit events are not universally written in the same transaction; failure-injection coverage is incomplete.
- Windows launchers, ACLs, reparse points, process cleanup, path handling, and the Windows lock branch are unverified on Windows 10/11.
- Frontend testing covers API-origin validation only. Task states, approval/execution separation, workspace navigation, CRUD interactions, keyboard behavior, and confirmation dialogs still need UI tests.
- No delete, move, rename, bulk cleanup, arbitrary shell, PowerShell, Python, generic browser control, installation, settings-change, message-send, upload, purchase, or automatic startup capability is included.
- Specialist workspace capabilities remain future work; no repository/code execution, LeetCode, GATE, research-paper, deployment, or external API integration is claimed.

See [Phase 1 working status](PHASE1_WORKING_STATUS.md), [security notes](SECURITY.md), and [platform roadmap](ROADMAP.md).
