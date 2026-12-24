# JARVIS engineering and security audit

> **Historical baseline note:** The findings and test count below describe the R3 checkpoint before Phase 1 changes. They are not the current working-tree status. The current Phase 1 changes, test results, and remaining gaps are in [PHASE1_WORKING_STATUS.md](PHASE1_WORKING_STATUS.md); the R3 [release manifest](RELEASE_MANIFEST.md) is retained as checkpoint evidence.

**Revision date:** 24 December 2026  
**Result:** The current Linux validation passed Python compilation, **41 backend tests**, and the frontend production build. This is not a Windows or live-integration certification. No Windows execution, live Ollama inference, live public-page request, or browser UI interaction was performed.

## Scope and evidence

The review covered the existing FastAPI/React/SQLite application, Windows setup/start/stop scripts, authentication, planner validation, sequential execution/recovery, approvals/rejection, file boundaries, browser URL policy, logging/secrets, and the new four-workspace foundation. The workspace extension adds a fixed catalog, task workspace metadata and planner guidance, scoped memory CRUD, local progress CRUD, database migration coverage, and CORS preflight tests. Tests use a FastAPI TestClient and temporary local files/data; planner/browser calls are simulated where applicable.

The workspace implementation does not add repository source reading, Git, code execution, LeetCode, GATE, paper search/ingestion, API connectors, deployment, pitch tooling, or shell execution. See [feature inventory](FEATURES.md) and [workspace product roadmap](WORKSPACES_ROADMAP.md).

## Current controls and evidence

| Area | Current behavior and evidence |
|---|---|
| Model/command boundary | Typed plans and closed action registry; no shell, PowerShell, arbitrary Python, `eval`, or generic command tool. Static code review plus existing API/planner tests; not a penetration test. |
| Approval workflow | Exact payload digest, approval/rejection/expiry, separate Execute, one-time approval, and ambiguous-write recovery. Selected state transition tests; no adversarial multi-process stress run. |
| Workspace catalog | Four fixed code-defined IDs and explicit available/missing lists; auth/catalog test checks IDs and labels. Workspace descriptions are not new execution capabilities. |
| Workspace task context | Task ID persists, planner receives only global plus matching workspace memories, unassigned task receives global only, and fixed guidance is added for selected workspace. Regression tests assert scope and planner message. |
| Workspace progress | Per-workspace SQLite CRUD, bounded fields/statuses, workspace query isolation and persistence across a fresh app instance. CRUD and invalid-input tests. |
| Memory controls | Global/workspace memory create/filter/edit/reassign/delete; legacy memory rows default to global; API tests cover selection and edit/delete; dashboard builds with explicit controls. UI behavior itself was not browser-tested. |
| CORS | Configured frontend origin is permitted for `PATCH`/`DELETE`; regression tests send preflight requests with authorization/content-type headers. |
| Database migration | Legacy task/action/memory rows are preserved while additive workspace/checkpoint columns and progress table are created. Migration regression test. |
| System/file tools | psutil metrics, bounded metadata, filename search, hash scan, organization preview and exclusive new-file creation. Temporary filesystem/API tests; Windows reparse-point races untested. |
| Browser boundary | Approved public-page foundation with local summary, simulated in tests only. DNS rebinding remains unresolved; not suitable for sensitive environments. |
| Local setup/secrets | Tokens generated locally; loopback API guard; `.env.example` and ignore rules reviewed. No Windows ACL validation. |
| Frontend | TypeScript/Vite production build passed. No automated UI/browser suite; actual rendered usability, keyboard interaction and confirmation dialogs remain unverified. |
| Windows lifecycle | Batch/PowerShell scripts statically reviewed; no Windows execution in this environment. No automatic startup registration. |

## Remaining risks and test gaps

1. **Filesystem path race:** path checks are not pinned through Windows directory handles. A concurrent symlink/junction swap can race validation and open/create.
2. **Browser DNS rebinding:** DNS results are checked but not pinned to Chromium's actual connection. Treat the public-page tool as a known limitation.
3. **Local data protection:** SQLite is not encrypted and token/database files inherit directory ACLs; Windows permissions are not set or verified.
4. **Multiple processes:** no lock prevents two backends using the same data directory; scheduler ownership across processes is unsupported.
5. **Audit atomicity:** business-state updates and audit inserts are not always one transaction. An audit failure can follow a committed update.
6. **Slow planning:** planning is synchronous during task creation and may wait up to 120 seconds.
7. **Memory lifecycle:** workspace scope filters planner context but is not account authorization. No expiry/retention, backup, or export feature is present. Progress records are not automatically fed to the planner.
8. **Frontend confidence:** production compilation is not UI verification. There is no automated browser suite for workspace navigation, form validation, CORS-backed operations, memory reassignment, or confirmation behavior.
9. **Windows confidence:** setup/start/stop, ACLs, NTFS reparse points, and process-tree shutdown need an actual Windows 10/11 run.
10. **Live services:** Ollama, Playwright Chromium and external public-page behavior were not exercised live.

## Reproduction

From the project directory on Windows, after running `setup.bat`:

```bat
cd backend
.venv\Scripts\python.exe -m compileall -q app tests
.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm run build
```

Current sandbox evidence: `python -m compileall -q app tests` passed; `python -m pytest -q` reported **41 passed** with one upstream Starlette/AnyIO deprecation warning; `npm run build` succeeded. Do not interpret this as Windows or live-integration verification.
