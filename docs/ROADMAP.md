# JARVIS technical platform roadmap

This roadmap covers platform reliability and security. It distinguishes proposals from completed work. The four-workspace product modules have their own [complete product roadmap](WORKSPACES_ROADMAP.md).

## Current working-tree status — Phase 1 in progress

The current tree has an OS-managed data-directory lock (Linux tests pass; Windows branch unverified), browser reading is fail-closed pending connection-level SSRF protection, and the loopback API-origin guard has three dependency-free frontend tests. Current Linux checks are 45 backend tests, 3 frontend tests, Python compilation, and a production build. Phase 1 is not complete: filesystem race mitigation, asynchronous planning/cancellation, bounded shutdown, audit consistency, broader UI tests, and Windows execution remain open. See [working status](PHASE1_WORKING_STATUS.md) and the [Windows test checklist](WINDOWS_TEST_CHECKLIST.md).

## Phase 1 — validate Windows installation and lifecycle

**Goal:** confirm a new user can install, start, use, and stop JARVIS on Windows 10/11 without administrator rights.

- Run setup/start/stop on clean Windows 10 and 11 accounts with Python 3.11+ and Node.js 20+.
- Test failed `pip`/`npm` installs, missing prerequisites, port conflicts, partial startup, stale process state, and stop retries.
- Validate per-user token/database permissions and redirected Downloads paths on NTFS.
- Execute the [repeatable Windows VM test checklist](WINDOWS_TEST_CHECKLIST.md) or add equivalent Windows CI evidence.

**Acceptance:** reproducible clean-install logs; no false success; no unrelated process termination; expected pages and stop behavior verified; no automatic-start entries; Windows ACL behavior documented.

## Phase 2 — close local file race windows

**Goal:** strengthen path containment beyond path-string checks.

- Use Windows handle-based open/create operations with reparse-point-aware flags.
- Bind discovery identity and hashing to an already-open file handle.
- Preserve traversal/byte limits and test depth, breadth, hidden directories, hard links, junctions, and concurrent substitution.

**Acceptance:** Windows tests prove external targets cannot be read/written through junction/symlink substitution; scan limits remain bounded under empty-directory breadth and file growth.

## Phase 3 — harden browser SSRF boundary

**Goal:** ensure Chromium cannot connect to a private address after a public URL passes validation.

- Route approved requests through a local validating proxy or another connection mechanism that pins the checked IP while preserving Host and TLS SNI.
- Re-check redirects and every resource at the connection boundary.
- Add deterministic DNS-rebinding tests and controlled live public-page tests with private destinations blocked.

**Acceptance:** tests prove actual connected peers are public and same-origin; redirects, DNS changes, private networks and non-standard ports are denied; approval remains required.

## Phase 4 — persistence, audit atomicity, and process ownership

**Goal:** make task scheduling and audit behavior deterministic under failures.

- The app now acquires an OS-level nonblocking lock per data directory before DB initialization; test the Windows branch and consider durable claim tokens for workers.
- Bind work completion to a unique claim token.
- Use a transaction or outbox for business-state and audit-event writes.
- Add fault injection for database busy, audit insert failure, shutdown races, and duplicate monitors.

**Acceptance:** two live schedulers cannot claim the same data directory; stale results cannot overwrite newer claims; audit failure cannot create a silent partial state; restart outcomes are deterministic.

## Phase 5 — responsive task creation and stable API contracts

**Goal:** return task identifiers promptly and give clients typed response schemas.

- Persist/enqueue planning asynchronously and return `202 Accepted` with a task ID.
- Add explicit response models for tasks, steps, approvals, files, reminders, workspaces, memories, and progress.
- Publish versioned OpenAPI schemas and document status/error mappings.
- Make retries idempotent with a client request key.

**Acceptance:** task creation returns promptly even if Ollama is slow; clients can retrieve work after disconnect; generated OpenAPI accurately describes response fields and workspace IDs.

## Phase 6 — frontend verification and accessibility

**Goal:** verify user-visible behavior, not just compilation.

- Add focused component/API tests for connection, 401 handling, task states, approvals/rejection, reminder acknowledgement, file-root selection, workspace switching, memory editing/reassignment/deletion, progress CRUD, and API-origin denial.
- Add a small browser test suite against mocked APIs; no external purchases or network side effects.
- Check keyboard focus, labels, contrast, narrow-window layout, and confirmation behavior.

**Acceptance:** critical UI decisions/error states are tested; invalid API origins never receive a token; workspace/memory filters and CRUD reflect persisted API state after refresh.

## Phase 7 — local data lifecycle

**Goal:** improve resilience and user control over local records.

- Add a documented, versioned SQLite backup/export and restore flow with integrity checks.
- Consider optional retention/expiry for memories, chat, and audit data; make retention transparent and user-controlled.
- Keep the default location local and private; do not add cloud backup by default.

**Acceptance:** backup/restore tested on fresh and legacy databases; no secrets exported unintentionally; data retention/deletion behavior documented; no outbound requests without user action.

## Phase 8 — capability-by-capability expansion

Specialist tools are planned in [WORKSPACES_ROADMAP.md](WORKSPACES_ROADMAP.md). Any new platform capability must be a separate typed tool with narrow scope, clear preview where applicable, execution-time validation, permission gate, fixed result verification, audit record, restart handling, input/resource bounds, and automated tests. No arbitrary shell or model-generated command execution is permitted.

**Acceptance:** every new feature passes its workspace-specific criteria plus the shared definition-of-done gates; 8 GB device resource behavior is measured before release; Windows support is claimed only after Windows execution tests.
