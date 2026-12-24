# JARVIS — local personal AI workspace

JARVIS is an existing local-first assistant project. This revision extends it; **the application was not regenerated from scratch**. It keeps the current secure architecture: FastAPI, React/TypeScript, SQLite, local Ollama planning, a closed list of typed tools, explicit approval for existing sensitive actions, and no model-generated shell execution.

JARVIS turns a request into a typed plan, runs only registered capabilities, verifies results, and records task state locally. It is intentionally not an unrestricted autonomous computer-control agent.

**Recovery checkpoint:** `JARVIS-SOURCE-2026.12.24-R3`. The current Phase 1 working tree contains changes that are not in the R3 ZIP and is not packaged as a release yet. See [Phase 1 working status](docs/PHASE1_WORKING_STATUS.md) and the [historical R3 manifest](docs/RELEASE_MANIFEST.md) before using either source snapshot.

## Windows 10/11 setup for beginners

The scripts are intended for Windows, but this revision was built and tested in Linux. The Windows scripts have **not** been executed on a Windows laptop. Do not run JARVIS as Administrator.

### 1. Install the prerequisites

Install the standard user-level installers for:

- Python 3.11 or newer, with the Python `py` launcher enabled.
- Node.js 20 or newer (npm is included).
- Ollama, if you want natural-language task planning. Ollama is optional for opening the dashboard and using local system-status tools. Filesystem tools are disabled on Windows in this build.

Open Command Prompt and verify each installation:

```bat
py -3 --version
node --version
npm --version
ollama --version
```

If a command is not recognized, close and reopen Command Prompt after installing the missing program. Do not continue until Python and Node.js work.

### 2. Extract and install JARVIS

1. Download and extract the project ZIP into a folder you can write to, for example `%USERPROFILE%\Documents\JARVIS`.
2. Open that folder in File Explorer.
3. Double-click **`setup.bat`** and wait for the completion message. It creates `backend\.venv`, installs pinned Python packages, and installs the frontend packages with npm.
4. If setup reports an error, keep the whole message and fix that error before running `start.bat`.

Setup does not ask for Administrator privileges, install a Windows service, register automatic startup, install browser Chromium, or pull an Ollama model. Initial package installation needs internet access.

### 3. Prepare local AI (optional, recommended for planning)

Start the Ollama app. In Command Prompt, download the default modest-size model:

```bat
ollama pull llama3.2:3b
```

The model download needs internet once and uses disk space. A smaller model is more appropriate for an 8 GB laptop than a large model, though answer quality and speed vary. Avoid running several large applications/models at once. JARVIS uses only the model configured locally in Ollama; it does not require a Manus account, OpenAI key, paid API, or cloud AI subscription.

If you skip Ollama, the dashboard and local system-status tool can still be used, but JARVIS cannot create natural-language plans until a local model is available. Filesystem tools remain disabled on Windows in this build.

### 4. Optional local configuration

Defaults are suitable for a first run. To change them, copy `.env.example` to `.env` in the project root and edit the `JARVIS_*` settings:

```bat
copy .env.example .env
notepad .env
```

Useful settings include `JARVIS_WORKSPACE`, `JARVIS_DOWNLOADS`, `JARVIS_DATA_DIR`, `JARVIS_OLLAMA_URL`, `JARVIS_OLLAMA_MODEL`, and `VITE_API_URL`. Choose dedicated folders for the two file roots. In this build, JARVIS's user-facing filesystem tools are available only on supported POSIX systems; they are deliberately disabled on Windows until handle-relative NTFS reparse-point protection is implemented and tested. Do not put cloud API keys, passwords, or unrelated secrets in `.env` or a task request.

Normally leave the API-token setting blank. At first backend start, JARVIS creates a random token at `%LOCALAPPDATA%\JARVIS\api-token.txt`.

### 5. Start JARVIS and connect the dashboard

1. Double-click **`start.bat`**. It checks that ports 8000 and 5173 are available, starts the local backend and frontend, and checks their local health pages. Two minimized PowerShell windows contain logs.
2. Open `http://127.0.0.1:5173` in a browser.
3. Open the token file (use the path printed in the backend window):

```bat
notepad "%LOCALAPPDATA%\JARVIS\api-token.txt"
```

4. Paste the token into the dashboard. It is stored in the browser's `sessionStorage` for the current session. The frontend refuses to send the token to a non-loopback API address.

### 6. Stop JARVIS

Double-click **`stop.bat`**. It stops only process trees recorded by JARVIS and checks that the command line still matches. If it reports a failure, inspect the message and retry after addressing it. No automatic startup entry is created.

### Browser reading status

Public-page reading is **disabled** in the current Phase 1 working tree. DNS checks do not pin Chromium's actual connection to the checked public IP, so the planner, action registry, and browser function fail closed. Installing Chromium does not enable browsing. See [Security notes](docs/SECURITY.md).

### Filesystem tool status

Workspace/Downloads discovery, filename search, duplicate scanning, and organization preview use descriptor-relative no-follow operations on supported POSIX platforms. **New-text creation is disabled on every platform** because a retained directory descriptor does not prevent the workspace or a parent directory from being renamed outside the configured path before creation. **All filesystem actions are disabled on Windows** because tested handle-relative NTFS junction/reparse-point protection is unavailable. Registry, planner, and status reporting agree on these capabilities. POSIX internal state paths use a private data directory and no-follow/identity checks; Windows ACL and reparse behavior remains unverified. See [Security notes](docs/SECURITY.md).

## What works today

- Local task planning through Ollama with typed plans and a closed tool allowlist; approval and separate execution for existing approved actions.
- System health metrics on all supported platforms. On supported POSIX platforms only: bounded read-only file metadata discovery, filename search, exact duplicate scanning, and organization preview. New-text creation is disabled everywhere; all filesystem actions are disabled on Windows.
- Four workspace profiles: **Developer**, **Placement Trainer**, **Higher Studies**, and **Hackathon Builder**. Workspace tasks receive fixed planning guidance and only global memories plus matching workspace memories.
- Local SQLite progress tracking for workspace goals/milestones, with status/date/notes and create/edit/delete controls. This is manual tracking, not automatic grading or reminders.
- Explicit global or workspace-specific memories with filtering, edit/reassignment, and delete controls. Memory deletion asks for confirmation in the dashboard. Memory text remains user-provided untrusted planner context.
- Existing local reminders and task/audit history.

The workspace features are a lightweight foundation, not the full specialist modules. In particular, repository source-reading, Git, code execution/testing, project scaffolding, LeetCode, aptitude/question banks, résumé evaluation, GATE content, research-paper/PDF ingestion, scholarly search, hackathon research workflows, API integration, deployment, and pitch generation are **not implemented**. Read [Feature status](docs/FEATURES.md) and the [four-workspace product roadmap](docs/WORKSPACES_ROADMAP.md) before relying on a capability.

## Local data and privacy

By default, JARVIS stores `%LOCALAPPDATA%\JARVIS\jarvis.db` and `api-token.txt`, uses `%USERPROFILE%\JARVISWorkspace` as its workspace root, and uses `%USERPROFILE%\Downloads` as its Downloads root. On POSIX, the data directory is enforced as mode `0700` and token/database/log/lock files as mode `0600`; path opens reject symlinks and hard links where the platform supports it. On Windows, code rejects detected reparse points but relies on the current-user LocalAppData ACL, which is not independently validated in this build. SQLite contains tasks, chat, actions, approvals, memories, workspace progress, reminders, and audit events. The database is not encrypted; use a private Windows account and do not place JARVIS data in a shared folder or network share.

Local planning and ordinary tools require no paid service. First-time Python/npm packages and the optional Ollama model require internet. Once installed, planning and local tools can work offline; public-page reading is currently disabled. The app does not send workspace progress or memory to a cloud service. When a workspace task is planned, selected explicit memories and fixed workspace guidance go to the configured local Ollama instance.

## Troubleshooting

- **Python missing/old:** install Python 3.11+ with the launcher, reopen Command Prompt, and retry `py -3 --version`.
- **Node missing/old:** install Node.js 20+, reopen Command Prompt, and retry `node --version`.
- **Ollama disconnected:** start Ollama, check `ollama list`, and verify `JARVIS_OLLAMA_URL`/`JARVIS_OLLAMA_MODEL` in `.env`.
- **Model unavailable:** run `ollama pull llama3.2:3b`, or set `JARVIS_OLLAMA_MODEL` to the exact installed name shown by `ollama list`.
- **Port conflict:** close the program using port 8000 or 5173 and rerun `start.bat`.
- **Dashboard rejects the API URL:** use `VITE_API_URL=http://127.0.0.1:8000` in the project `.env`, then restart.
- **Public-page reading:** disabled for security hardening in this working tree; installing Chromium will not enable it.

## Developer verification

From Command Prompt or PowerShell, run backend checks:

```bat
cd backend
.venv\Scripts\python.exe -m compileall -q app tests
.venv\Scripts\python.exe -m pytest -q
```

Then build the frontend:

```bat
cd ..\frontend
npm run build
```

**Critical-remediation verification on the Linux sandbox (2026-12-24):** Python compilation passed; **74 backend tests passed** with one upstream Starlette/AnyIO deprecation warning, including the new filesystem-write and internal-state-path adversarial coverage. **3 frontend API-origin tests passed; `npm run build` succeeded.** Frontend tests cover the loopback token-destination guard, not full UI interactions. No Windows execution occurred: Windows PowerShell/batch behavior, NTFS reparse points, effective ACLs, the Windows lock branch, live Ollama inference, and live public-page reading remain unverified. No final Phase 1 release ZIP was created.

## Documentation

- [Architecture and data flow](ARCHITECTURE.md)
- [Architecture diagram source](docs/architecture.mmd) and [rendered diagram](docs/architecture.png)
- [API reference](docs/API.md)
- [Security notes and threat model](docs/SECURITY.md)
- [Release manifest](docs/RELEASE_MANIFEST.md)
- [Implemented and incomplete features](docs/FEATURES.md)
- [Technical platform roadmap](docs/ROADMAP.md)
- [Phase 1 working status and unresolved acceptance items](docs/PHASE1_WORKING_STATUS.md)
- [Repeatable Windows 10/11 test checklist](docs/WINDOWS_TEST_CHECKLIST.md)
- [Four-workspace product roadmap](docs/WORKSPACES_ROADMAP.md)
- [Engineering and security audit](docs/ENGINEERING_SECURITY_AUDIT.md)
