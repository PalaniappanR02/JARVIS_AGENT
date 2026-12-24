# JARVIS Windows 10/11 verification checklist

**This is a test procedure, not evidence of a completed Windows test.** Run it on a disposable Windows 10/11 VM or a fresh standard-user account with a VM snapshot. Do not use Administrator unless the test environment itself requires it. Do not use personal or sensitive files. Record Windows build, PowerShell version, Python version, Node/npm versions, JARVIS source identifier, date, command output, and pass/fail for every item. Never record the API token.

## A. Clean setup and paths

1. Start from a fresh snapshot. Use a writable extraction directory whose path includes spaces and a non-ASCII character, for example `%USERPROFILE%\Documents\JARVIS test ü`.
2. Verify `py -3 --version`, `node --version`, and `npm --version`; record versions. Verify setup rejects missing/old Python and Node in separate disposable command environments.
3. Run `setup.bat` as a standard user. Confirm dependency failures are shown and a failed setup is not reported as successful. Do not install an Ollama model or Chromium as part of this baseline test.
4. Start JARVIS once, then inspect the process list, loopback listeners, `%LOCALAPPDATA%\JARVIS`, data directory, and Windows Startup folders/task scheduler/Run keys. Confirm no service, scheduled startup, registry run entry, or startup shortcut was created.
5. Inspect the effective DACL on `%LOCALAPPDATA%\JARVIS` and its files in the disposable VM. The current code relies on the per-user profile ACL; it does **not** independently verify or repair the effective Windows DACL. Do not use a shared/network directory. Record the ACL outcome without recording the token.
6. If available in the VM, test `.env` containing a non-ASCII path/value and verify the app reads it consistently. Do not put secrets in the test file.

## B. Startup, ports, process ownership, and shutdown

1. Run `start.bat`. Verify the frontend responds at `http://127.0.0.1:5173/` and the backend `/health` responds at `http://127.0.0.1:8000/health`. Confirm the listeners are loopback-only and that the dashboard can make an authenticated status request.
2. Start a known unrelated test listener on port 8000, then separately on 5173. Confirm JARVIS reports the conflict and does not terminate the unrelated process. Inspect processes and listeners after each failed startup.
3. With one instance running, attempt to start another backend against the same data directory. Confirm the second instance exits with a useful lock-conflict error and does not run scheduler recovery concurrently.
4. Force-terminate the backend process in the disposable VM, restart it against the same data directory, and verify that the OS lock is released and persisted tasks recover according to policy. Record this as Windows lock-branch evidence only after observing it on Windows.
5. Run `stop.bat`. Verify tracked JARVIS process trees exit, unrelated processes survive, and the script reports failure if a process remains or state is invalid. Test a stale/reused PID record only in the disposable snapshot and confirm an unrelated process is never killed.
6. Force backend and frontend startup failures separately. Verify startup does not print success, any already-launched JARVIS process is cleaned up, and the error message identifies the failing service.

## C. Filesystem action fail-closed checks

All user-facing filesystem actions are disabled on Windows because tested handle-relative NTFS reparse-point protection is unavailable. `files.create_text` is disabled on **all** platforms because directory handles do not guarantee that a root or parent stays at its configured location during a concurrent rename. POSIX read-only discovery/search/duplicate/preview tools remain available only where the tested POSIX primitives exist.

1. In the disposable VM, set workspace and Downloads to separate empty test directories. Start JARVIS and query authenticated `GET /api/v1/integrations` and `GET /api/v1/system/status`. Confirm filesystem `enabled`/`available` are `false`, `available_actions` is empty, all filesystem kinds appear in `disabled_actions`, and the reason identifies the Windows NTFS handle-relative protection limitation.
2. Submit a file-oriented task request and confirm planning does not offer a `files.*` action. Send harmless direct requests to `/api/v1/files/discover`, `/api/v1/files/scan`, and `/api/v1/files/organize-preview`; confirm they fail closed with a clear `422` response and do not read or change either test directory. Do not approve or execute a filesystem action.
3. Create a junction or symlink only inside the disposable VM and use it solely to confirm the disabled endpoints still do not follow, read, or write through it. This checks the fail-closed API path, not a functional NTFS traversal implementation.
4. POSIX-only regression tests cover nested/root moves, parent substitution, symlink and hard-link rejection, stable hashing, no-outside-write behavior, and state-path redirection. Those results do not establish Windows behavior.

## D. Internal state path and ACL checks

1. Use only a disposable data directory. Confirm the default location is `%LOCALAPPDATA%\JARVIS`; inspect the effective ACL for the directory, `api-token.txt`, `jarvis.db`, `jarvis.db-wal`/`jarvis.db-shm` when present, `logs\jarvis.log`, and `.jarvis-instance.lock`.
2. Create a disposable reparse-point/junction test for the data-directory path and separately for token, database, log, and lock final components. Confirm JARVIS rejects detected reparse points and that no external sentinel file/database changes. Never test against a real profile, database, token, or personal data.
3. Record whether the Windows run rejects each test and whether the effective ACL is private. The Windows implementation checks for visible reparse points but does not independently validate DACLs or use tested handle-relative SQLite/log/lock APIs; an observed pass is not proof against concurrent same-user path races.

## E. Regression commands

After setup, run from Command Prompt or PowerShell:

```bat
cd backend
.venv\Scripts\python.exe -m compileall -q app tests
.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm test
npm run build
```

Record the exact result and warning output. Do not report Windows compatibility based on Linux results or on this checklist alone.

## F. Evidence record

For each test, record: test ID, environment, exact command/action, expected result, observed result, pass/fail/blocker, and sanitized log filename. Mark the following separately: setup, startup, readiness, port conflicts, shutdown, unrelated-process preservation, lock contention, forced-termination recovery, ACL/permissions, Unicode paths, junction/reparse behavior, internal state path redirection, backend tests, frontend tests, and production build. A complete Windows verification claim requires actual execution of the relevant items on Windows 10/11.
