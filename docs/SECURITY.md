# JARVIS security notes — current Phase 1 working tree

JARVIS is a single-user desktop application that runs with the current OS account's permissions. Task, memory, progress, and ordinary file operations are designed to remain local. JARVIS is not a sandbox against malware or another process already running as the same user.

## Security boundaries

### Model output is data, not code

Ollama returns JSON plans. Pydantic validates plan and argument schemas against a closed action-kind list, and each enabled kind has a fixed Python executor and verifier. The planner cannot execute shell, PowerShell, arbitrary Python, `eval`, or generic application commands. No unrestricted autonomous shell agent is present.

### Approval is separate from execution

The only currently enabled approval-gated action is `reminders.create`. `files.create_text` is disabled on every platform: a POSIX directory descriptor pins a directory object, not its location in the configured path, so a same-user rename of the workspace or parent can redirect the write before creation. The registry, planner schema, public settings, and direct executor all reject it. Approval remains bound to the canonical payload digest, expires after ten minutes, is consumed once, and requires a separate Execute click. Rejection and expiry are state-guarded. Browser reading is disabled and cannot be enabled through the planner or registry.

Read-only system tools run without approval; read-only file tools are available only on supported POSIX systems. There is no file delete/move/rename/overwrite, installation, settings-change, outgoing-message, upload, or purchase tool. Memory and workspace-progress deletion are user-directed local data-management actions with a dashboard confirmation. Interrupted ambiguous writes are not automatically replayed.

### Workspace context and memory controls

The API accepts only four fixed workspace IDs. Workspace membership is a context boundary, not separate user authorization: the authenticated local user can manage their memories. Workspace task planning receives global and matching workspace memories; unassigned tasks receive global memories only. Workspace progress is not automatically sent to the planner. Fixed guidance is code-defined and sent only to the configured local Ollama service.

Memory values are explicit user text and remain untrusted planner context. SQLite is not encrypted. Workspace labels do not encrypt data or protect it from another local process. Memory and progress mutations emit audit events, but those events are not universally committed in the same transaction as the data change.

### Filesystem scope and limits

On POSIX systems with the required descriptor-relative primitives, read-only file tools use only the configured workspace or Downloads root. The absolute configured root is opened component-by-component without following symlinks and retained as a directory descriptor; user-selected child components are opened relative to that descriptor with no-follow flags. Absolute paths, parent traversal, hidden path components, profile-ancestor roots, cross-device descendants, and regular files with multiple hard links are rejected or skipped. Traversal, depth, entry count, file count, and bytes read are bounded. Search is filename-only; document content is not extracted. Organization remains preview-only.

File reads and hashing use an opened regular-file handle and compare device, inode, size, modification/change timestamps, and link count before and after; they also verify the number of bytes read. **No JARVIS file-creation operation is enabled.** `SafeRoot`'s retained directory descriptor cannot prevent the root or an opened parent directory from being renamed outside the configured tree. A post-write identity check would detect some substitutions only after the external mutation; it is not a containment guarantee. Disposable Linux tests now move nested directories and roots outside the workspace, replace parents with symlinks, and race a root rename against creation attempts; every creation attempt is rejected and no target file appears. These tests verify the fail-closed policy, not a safe write primitive. Read/hash checks detect observed changes but do not provide an OS-level snapshot or mandatory lock against a same-user process concurrently changing a file.

The operative acceptance rule is: “If the guarantee cannot be established, fail closed and disable the affected write operation.”

**Windows limitation:** this build does not implement or test equivalent handle-relative NTFS reparse-point protection. All filesystem actions are disabled on Windows, filtered from the planner allowlist, rejected by the registry, and reported disabled by `/api/v1/integrations` and `/api/v1/system/status`. This is intentional fail-closed behavior, not a Windows test result. No delete, move, rename, or bulk cleanup operation exists on any platform.

### Internal application paths

On POSIX, the configured state directory is traversed component-by-component without following symlinks; its leaf must be owned by the current user and is set to mode `0700`. Token, database, log, and lock files are opened as no-follow regular files, reject multiple hard links and unexpected ownership, and are restricted to mode `0600`. Token/lock opens use retained file handles. SQLite's public API accepts a pathname, so the main database and `-wal`/`-shm` sidecars are checked before and after connection setup and around WAL activation; schema reads use no-follow parent traversal and stable bounded handle reads. Log creation is handle-relative and POSIX rotation uses directory-relative rename/unlink operations. Disposable tests cover token/database/log/lock redirection and parent/final-component symlinks.

These controls protect against pre-existing symlinks, hard links, and substitutions detected during validation, but they do not create a mandatory boundary against a hostile process with the same user identity racing a data-directory rename after a check. SQLite itself still reopens its database pathname, and WAL/SHM creation is managed by SQLite. Keep the state directory private, local, and outside shared/network folders; do not run JARVIS alongside untrusted same-user processes.

On Windows, code rejects detected NTFS reparse points, but this build cannot independently verify the effective DACL or provide tested handle-relative SQLite/log/lock operations. The default `%LOCALAPPDATA%\JARVIS` location relies on the current user's profile ACL; Windows ACL and reparse-point behavior remains unverified. Treat this as a documented residual limitation, not a Windows security test result. User-facing filesystem actions remain fully disabled on Windows.

### Browser and external requests

Public-page reading is **disabled** in the current working tree. The prior implementation checked DNS but did not pin Chromium's actual socket connection to the checked IP, leaving DNS rebinding/SSRF risk. The planner does not offer the action, the registry rejects it, the browser function fails closed, and system/integration status reports it as disabled with the reason. Installing Chromium does not enable it. Re-enable only after connection-level IP pinning or a properly validated proxy prevents private-network access, redirects, DNS rebinding, and unapproved resource requests, with tests proving the actual connection boundary. No live public-page request was made in the current verification.

### Ollama, frontend API destinations, and local data

`JARVIS_OLLAMA_URL` is restricted to plain HTTP on loopback without credentials or paths. The frontend validates `VITE_API_URL` before each request and accepts only loopback HTTP/HTTPS URLs without credentials, query, or fragment. The same validator is imported by the API client and exercised by three Node built-in tests. This verifies the URL policy function, not actual browser token routing or all UI interactions.

The API token is generated cryptographically, compared in constant time, and omitted from settings responses. On POSIX its file is mode `0600` inside the mode-`0700` data directory; on Windows it remains under the expected per-user LocalAppData ACL, which is not independently verified here. The dashboard uses browser `sessionStorage`. SQLite is not encrypted. Use a private account and do not use a shared folder or network share for task data.

### API exposure and process model

Supplied scripts bind the API and Vite server to loopback. Data routes require a bearer token. `/health` is public and liveness-only; FastAPI `/docs`, `/redoc`, and `/openapi.json` expose metadata without task records. Do not expose the API through a reverse proxy or change its bind address without a separate authentication and transport-security design.

The FastAPI lifespan now acquires a nonblocking OS lock at `<data_dir>/.jarvis-instance.lock` before database initialization and scheduler recovery, and releases it after scheduler shutdown. Lock ownership is the OS lock on the open handle; the persistent lock file itself is harmless and is not treated as a stale owner. Same-process exclusion, a competing FastAPI startup, and lock release after forced termination passed on Linux. The Windows `msvcrt` implementation and Windows data-directory behavior are **unverified**. The lock only coordinates app instances using the same data directory; it does not protect file roots from other processes.

## Current verification evidence

On Linux (2026-12-24), backend compilation passed and **74 backend tests passed** with one upstream Starlette/AnyIO deprecation warning; **3 frontend API-origin tests passed** and the production build succeeded. The backend suite includes the new disposable-directory adversarial tests. No Windows execution occurred; Linux results do not verify Windows behavior, UI interactions, live Ollama, live browser access, NTFS reparse points, effective ACLs, or the Windows lock branch. See [Phase 1 working status](PHASE1_WORKING_STATUS.md) and the [Windows checklist](WINDOWS_TEST_CHECKLIST.md).

## Known unresolved risks and gaps

- File creation is disabled everywhere until an atomic containment guarantee is implemented and demonstrated. POSIX read-only filesystem tools reject tested links and substitutions but are not mandatory snapshots against concurrent same-user writers. POSIX internal state files use private directories and no-follow/identity checks; SQLite pathname reopening and same-user rename races remain residual risks. Windows ACLs and reparse-point behavior are not verified, and all Windows filesystem tools remain disabled.
- Planning remains synchronous during task creation and may wait up to 120 seconds; no task cancellation endpoint exists.
- Shutdown has no enforced deadline for a blocking worker.
- Business updates and audit events are not universally atomic; failure-injection tests are incomplete.
- Windows setup/start/stop, ACLs, path handling, process-tree shutdown, and the Windows lock branch have not been run on Windows 10/11.
- Frontend tests cover API-origin validation, not component or browser interactions.
- SQLite is unencrypted and no backup/export or memory retention policy exists.

See [feature status](FEATURES.md), [engineering audit](ENGINEERING_SECURITY_AUDIT.md), and [platform roadmap](ROADMAP.md).
