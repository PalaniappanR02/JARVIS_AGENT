# JARVIS Phase 1 — working status (in progress)

**Status: Phase 1 is not complete and is not packaged.** This report describes the current working tree in `/home/ubuntu/jarvis`, which is based on but no longer byte-identical to the R3 recovery archive. Do not treat the R3 ZIP as containing the changes below. The verified recovery checkpoint remains `/home/ubuntu/JARVIS-source-release-2026-12-24-r3.zip` (`JARVIS-SOURCE-2026.12.24-R3`, SHA-256 `3efc43cbb401cc47bb72d824e0cca5e2fcf5a3265ed51bfdba0683c215e91dae`). It has no Git metadata.

Pre-remediation rollback checkpoint: `JARVIS-PRE-CRITICAL-REMEDIATION-2026.12.24`, `/home/ubuntu/JARVIS-pre-critical-remediation-20261224T160033+0000.zip`, SHA-256 `2593d9009031234a3ee9fd188f86b7d8bb22f06b0c325be356e04e51311d6986` (93 source files; ZIP integrity and extracted hashes verified). Companion manifest: `/home/ubuntu/JARVIS-pre-critical-remediation-20261224T160033+0000-manifest.txt`.

## Incremental changes made

- Added an OS-managed nonblocking lock at `<data_dir>/.jarvis-instance.lock`. FastAPI acquires it before SQLite initialization/recovery and holds it through scheduler shutdown. The existence of the lock file is not treated as ownership; OS lock release after process termination is tested. The POSIX branch passed in this Linux sandbox; the Windows `msvcrt` branch has not been run on Windows.
- Disabled public-page reading at the planner allowlist, action registry, and browser function. It remains disabled because DNS prechecks do not pin Chromium's actual socket connection to the validated IP. The system/integration status exposes the reason; regression tests check that no approval or execution is created. Installing Chromium does not re-enable this capability.
- Extracted the existing frontend loopback API-origin validator into a small JavaScript module used by the API client and added three tests with Node's built-in test runner. No dependency was added; these tests cover the token destination guard, not component interactions or the full UI.
- **Stage 1 filesystem safety:** user-facing workspace/Downloads reads use POSIX directory descriptors and `O_NOFOLLOW` traversal beneath a pinned root. The code rejects links, cross-device descendants, hard-linked files, file substitutions and unstable reads/hashes. `files.create_text` is now disabled on every platform because a retained directory descriptor does not prevent a concurrent workspace/parent rename outside its configured location. Planner, registry, public settings, and executor agree on this disabled state. Disposable tests cover nested/root moves, parent substitution, concurrent rename attempts, and no-outside-file assertions; no delete, move, rename, overwrite, or bulk cleanup capability was added.
- **Internal application state paths:** POSIX data directories are enforced as owner-only mode `0700`; token, SQLite, log, and lock files use no-follow regular-file opens, ownership/link-count checks, and mode `0600`. SQLite main/WAL/SHM paths are checked before/after connection setup, schema reads use no-follow parent traversal, log rotation uses directory-relative operations, and the instance lock uses an opened file descriptor. Windows rejects detected reparse points but relies on the per-user LocalAppData ACL; effective DACL and Windows handle behavior remain unverified.
- **Windows fail-closed behavior:** this build does not implement or test equivalent NTFS handle-relative/reparse-point protections. All filesystem actions are disabled on Windows, removed from the planner allowlist, rejected by the registry, and exposed as disabled in integration/system status. This is an intentional limitation, not Windows filesystem verification.

## Verification on the current working tree

Executed in the Linux sandbox on 2026-12-24:

- Backend compilation: `.venv/bin/python -m compileall -q app tests` — passed.
- Full backend suite: `.venv/bin/python -m pytest -q` — **74 passed**, with one upstream Starlette/AnyIO deprecation warning. Backend compilation with `.venv/bin/python -m compileall -q app tests` passed.
- The full suite includes new isolated tests for nested/root moves, parent substitution, concurrent rename attempts and no outside file creation; token/database/WAL/SHM/log/lock redirection; private POSIX permissions; registry/planner disabled-action consistency; and simulated Windows registry rejection. No Windows runtime tests were run.
- Frontend security tests: `npm test` — **3 passed**, 0 failed; frontend production build: `npm run build` — succeeded (Vite production build). These test the API-origin guard and build, not full UI interactions.
- The R3 release manifest's 41 backend tests and successful frontend build are historical checkpoint results. No Windows commands, scripts, lock behavior, ACL checks, junctions, or NTFS reparse behavior were executed here.

## Stage 1 boundary and remaining filesystem assumptions

The previously reported Stage 1 file-write guarantee was not established. The unsafe write is disabled, and POSIX read-only tools plus internal-state protections have been tested in Linux. This is **not** a claim that every application-managed file path is race-proof or that Windows filesystem behavior is verified.

The filesystem tool implementation pins the configured root directory handle and performs read-only selected child operations relative to it. Directory components are opened without following symlinks, cross-device descendants are rejected, and regular files with multiple hard links are excluded. Hash/read checks compare device, inode, size, modification/change timestamps, link count, and bytes read before and after. These checks are not an OS-level snapshot or mandatory lock against another same-user process that mutates the same file. `files.create_text` remains disabled because the descriptor model cannot prove location containment through a concurrent root/parent rename.

On POSIX, internal state paths use a mode-`0700` data directory and mode-`0600` regular files, no-follow opens, identity checks, and directory-relative log rotation. SQLite still opens by pathname and manages its own WAL/SHM sidecars, so same-user rename races are not eliminated. On Windows, visible reparse points are rejected, but DACL validation and handle-relative SQLite/log/lock operations have not been implemented and tested; the default LocalAppData ACL is an explicit assumption. The instance lock only coordinates JARVIS instances; it does not protect file roots from other processes.

## Verified status and remaining risks

| Area | Current evidence/status |
|---|---|
| Single-instance startup | Implemented and tested on Linux for a shared data directory; the Windows lock branch and Windows startup integration remain unverified. |
| Browser SSRF | Browser execution is blocked. Connection-level IP pinning/proxying is not implemented; public-page reading must not be claimed as available. |
| User-facing filesystem tools | POSIX read-only descriptor-relative implementation and adversarial tests pass on Linux. File creation is disabled everywhere because location containment through a concurrent rename is not guaranteed. Windows disables all filesystem actions. |
| Internal application file paths | POSIX private-directory and no-follow/identity protections are implemented and tested in disposable directories. SQLite pathname reopening and hostile same-user rename races remain; Windows ACL/reparse and handle-relative state behavior are unverified. |
| Task engine | Planning still occurs synchronously in task creation (Ollama call can wait up to 120 seconds). There is no user-facing task cancellation path. Shutdown can wait indefinitely for a blocking worker. Existing restart recovery and ambiguous-write review tests pass. |
| Database/audit | SQLite writes use transactions in many individual operations, but business changes and audit events are not universally atomic; fault-injection coverage is incomplete. |
| Windows setup/start/stop | Static source review only. Windows 10/11 behavior, process cleanup, ACLs, paths with Unicode/spaces, and the Windows lock implementation are unverified. See [Windows test checklist](WINDOWS_TEST_CHECKLIST.md). |
| Frontend | Production build and three API-origin tests passed after critical remediation. No automated component/browser-interaction suite exists yet. |

## Phase 1 acceptance not yet met

Stage 2 remains: move slow planning to a persistent background queue, add cancellation, bounded retries/timeouts and shutdown, safe recovery, and business/audit failure-injection coverage. Stage 3 remains: frontend interaction tests, Windows setup/start/stop fixes and an actual Windows 11 workflow. Windows acceptance remains unverified, and the user-facing filesystem feature is intentionally disabled on Windows in this build. Other acceptance work includes current-document/source reconciliation and a new exact-source ZIP/manifest after all criteria pass. The R3 release manifest remains historical evidence. **No Phase 1 release ZIP has been created.**
