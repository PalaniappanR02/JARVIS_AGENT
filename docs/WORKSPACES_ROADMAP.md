# JARVIS personal-development workspaces: product roadmap

**Status date:** 24 December 2026. This roadmap separates the small, implemented workspace foundation from future modules. It is a plan, not a claim that the proposed integrations or capabilities already exist.

## Product objective and constraints

JARVIS is intended to grow into a local personal-development and computer-management platform while retaining its existing permission-gated task framework. It should help the user improve as a software developer, prepare for technical placements, progress toward higher studies, and build stronger hackathon prototypes—without pretending that a generic local planner is already a specialist coach.

The four current workspace IDs are fixed in code: `developer`, `placement_trainer`, `higher_studies`, and `hackathon_builder`. They currently provide a catalog of focus areas and limitations, fixed planner guidance, workspace-tagged tasks, workspace-specific explicit memories, and SQLite-backed goals/milestones. They do **not** add new tools, third-party integrations, specialist content libraries, automatic scoring, repository/code execution, or deployment.

All future work must preserve these constraints:

- Personal task, memory, and progress data stays in local SQLite by default. No cloud account or paid AI service is required.
- Ollama is the only current planner model integration and must remain restricted to a validated loopback endpoint. A local model is optional for the dashboard and local read-only tools, but required for natural-language planning.
- Fit an 8 GB Windows 11 laptop: keep the API/UI lightweight, avoid mandatory containers or large resident services, bound file/document/model work, and prefer modest local models. Larger models may be slower or exceed the user's available memory.
- Never add an unrestricted shell, PowerShell, arbitrary Python, `eval`, or generic AI-generated command runner. Any future operation must be a narrowly typed tool with validated inputs, scope, result verification, audit, and explicit approval for sensitive or mutating behavior.
- Do not add automatic startup or silently perform deletion, overwrite, installation, system-setting changes, sending, upload, purchase, or other external actions.
- Label advice, estimates, and unverified market or academic claims. A planner must not claim a test ran, a paper was read, a repository was inspected, or an integration succeeded unless the corresponding capability actually ran and returned verified evidence.

## Current foundation (implemented)

| Foundation | Current behavior | Limits |
|---|---|---|
| Workspace catalog | Four fixed workspace profiles expose focus areas, currently available foundations, and missing capabilities. | Not user-configurable; profiles are not independent applications or expert agents. |
| Workspace task context | A task can carry one fixed workspace ID. The planner receives code-defined workspace guidance as a separate system instruction. | Guidance helps frame a plan; it does not create new tools, knowledge sources, or subject-matter accuracy. |
| Scoped explicit memory | Memory has a nullable workspace ID. Global memory plus only the matching workspace's memory is sent to a workspace task. Unassigned tasks receive global memory only. | Memory is untrusted user text, not an authorization boundary. Progress records are not automatically injected into planner context. |
| Memory controls | The dashboard/API allow explicit creation, filtering, editing, reassignment between global/workspace, and deletion; deletion uses a UI confirmation. Mutations create audit events. | No expiry/retention policy, bulk export, encryption, or atomic audit outbox. |
| Progress tracking | Per-workspace goals/milestones store title, optional notes/date, and planned/active/paused/completed status. CRUD is local SQLite and filtered by workspace. | Manual tracking only; no automatic grading, reminders, evidence verification, calendar, or analytics beyond completion percentage. |
| Task and safety foundation | Existing task history, planner, allowlisted read-only tools, approval gates for existing approved actions, local reminders, and audit logging remain available. | Current tool allowlist cannot read repository contents, run tests, use Git, research scholarly sources, or generate/deploy a prototype. |

## Workspace-by-workspace current versus future capabilities

### 1. Developer

**Current:** generic local task planning with fixed developer guidance; bounded file metadata/name search under configured roots; explicit Developer memories; manually recorded goals. Users can paste code or error output into a request, but the app does not inspect a repository or validate the advice by executing code.

**Not implemented:** source-file content reading, repository maps, code explanation grounded in local files, debugging against a checked-out project, scaffolding, test execution, Git status/diff/commit operations, and documentation generation from source.

**Desired outcome:** a repository-aware assistant that starts read-only, cites file paths/line ranges, proposes small diffs, and only performs narrowly scoped writes after preview and approval. Test execution should use fixed, user-selected test profiles rather than model-supplied commands.

### 2. Placement Trainer

**Current:** generic local planning, manual goals/progress and scoped memories, and the existing local one-time reminder flow. The planner is explicitly told that question banks, mock interviews, résumé evaluation, and account sync are absent.

**Not implemented:** DSA/aptitude question bank, LeetCode account or progress sync, answer evaluation/scoring, structured timed practice, mock-interview sessions, résumé parsing/evaluation, weakness analytics, or company-specific verified question sets.

**Desired outcome:** a manual-first preparation tracker with an explainable roadmap, user-entered problem attempts, spaced review, and private résumé feedback. External account sync should be optional, minimized, and separately permissioned; never scrape or store credentials by default.

### 3. Higher Studies

**Current:** generic planning for advanced CS, mathematics, GATE, research, and AI/ML; manual goals and workspace-specific memories. Any paper/material must be supplied by the user if they want the current planner to discuss it.

**Not implemented:** GATE syllabus/question-bank integration, PDF ingestion/annotation, paper discovery, scholarly search, citation verification, course content, automatic progress measurement, or research-library management.

**Desired outcome:** a structured learning tracker with transparent prerequisites and provenance. Local document ingestion should be bounded, opt-in, and clear about OCR/parsing limits; scholarly search must cite sources and distinguish abstracts from full-text review. Licensed or restricted material must not be copied into a shared service.

### 4. Hackathon Builder

**Current:** generic local planning and manual milestones. Public-page reading is disabled for security hardening, so this is not a competitor-research pipeline.

**Not implemented:** problem-statement analysis workflow, structured competitor/evidence research, novel feature ranking, architecture generation validated against requirements, project scaffolding, code generation, API integrations, test/deployment assistance, pitch/storyboard generation, or demo rehearsal.

**Desired outcome:** a staged builder that captures problem/evidence/constraints, produces an auditable scope and architecture, scaffolds only approved files from known templates, and gives a reproducible demo checklist. Deployment and third-party APIs must remain off until explicitly configured and approved.

## Phased delivery and acceptance criteria

Phases are ordered by dependency and safety. Phase 0 is complete in this revision; later phases are proposals. A phase may be split into small releases. Do not mark a phase complete based only on a UI mockup or passing compilation.

### Phase 0 — workspace and progress foundation (implemented; verified in current sandbox)

Deliver fixed workspace profiles, workspace-tagged task planning, scoped memory CRUD, local progress CRUD, migration support, honest capability disclosures, and beginner documentation.

**Acceptance evidence:** authenticated workspace catalog; all four fixed IDs; task workspace persistence; only global plus matching memory reaches the planner; unassigned tasks receive global memories only; progress CRUD, workspace isolation and persistence across app recreation; bad IDs/statuses/bounds rejected; legacy database migration preserves prior task/memory rows; PATCH/DELETE CORS preflight; production frontend build. Current full-suite evidence: 74 backend tests and 3 frontend tests pass, Python compilation passes, and Vite/TypeScript production build succeeds in Linux. Browser/UI interaction and Windows execution remain untested.

### Phase 1 — developer repository understanding (read-only first)

1. Add a dedicated, bounded text-file reader for a user-selected repository root; enforce extension/size/count/depth limits, deny secrets and generated/vendor directories by default, and provide an explicit per-request root.
2. Build a deterministic repository inventory and cite every inspected file/line range. Keep source contents untrusted prompt data and separate them from system instructions.
3. Provide code explanation and debugging grounded only in retrieved text. For tests, initially explain supplied output rather than execute code.
4. Later, add a small set of fixed test profiles (e.g. a validated project preset) only after a sandbox/Windows policy is reviewed; never accept arbitrary model-generated commands.
5. Add safe scaffold templates that preview an exact file list and reject overwrite; use the existing approval/execute boundary for any write.

**Acceptance:** tests prove traversal and symlink/junction escape rejection, bounded bytes and files, secret/vendor exclusion, cited evidence for every repository claim, prompt-injection resistance for source comments, no code execution on read-only analysis, no overwrite, exact approval payload, and verified scaffold output. A negative capability test must prove no shell/eval route exists.

### Phase 2 — placement trainer (manual-first)

1. Define a versioned DSA/aptitude roadmap and user-editable practice records (topic, source, attempt, date, result, notes, confidence).
2. Provide local question sets only when provenance/license is documented; initially allow user-authored/imported prompts rather than claim a complete LeetCode mirror.
3. Add transparent review/weakness summaries derived from stored attempts, with user-visible evidence and correction controls.
4. Add structured mock interview sessions only after turn-taking, feedback rubric, local retention, and export/delete behavior are specified.
5. Keep résumé evaluation opt-in and local; let the user choose exact files, show parsed fields for correction, and never claim hiring outcomes.

**Acceptance:** database migrations and restart persistence; status/score input validation; reproducible analytics tests; no cross-workspace leakage; correction/delete controls; no network/account access without separate explicit configuration; résumé parser file-size/type limits and tests with sensitive fields; generated feedback links to user-provided evidence and marks uncertainty.

### Phase 3 — higher-studies learning and research

1. Model courses/topics/prerequisites and manual learning evidence; version the GATE/AI-ML roadmap and distinguish official facts from editable plans.
2. Add local PDF/text ingestion only after secure parser and resource limits are chosen. Keep source files in their original local folders and store metadata/annotations locally unless the user opts in.
3. Add scholarly search as an optional, cited connector only after terms, API limits, privacy, and source reliability are reviewed. Treat abstracts, preprints, and full text as different evidence levels.
4. Add paper notes, claim-to-page references, citation metadata, and user corrections; never imply that a full paper was read when only metadata/abstract is available.

**Acceptance:** local-only default verified by outbound-request tests; parser handles malformed/large PDFs without unbounded RAM/CPU; paper quotations include page/source references; citation metadata is validated; workspace data isolation and deletion/export behavior tested; academic summaries label missing or partial text.

### Phase 4 — hackathon builder

1. Capture problem statement, target users, constraints, judging criteria, evidence links, and deadline with user confirmation.
2. Produce a problem/evidence brief separating sourced facts, assumptions, and hypotheses. Research must use approved, bounded public sources; first close the existing browser DNS-rebinding risk.
3. Create a prototype architecture and feature backlog traceable to constraints, then scaffold from audited templates with exact preview and no-overwrite approval.
4. Add fixed, least-privilege API connectors and test profiles separately; external credentials belong in an OS-supported secret store and are never sent to the model.
5. Treat deployment, public demos, outbound messages, or purchases as high-impact/external actions requiring exact payload confirmation and execution-time checks. Pitch/deck output should use verified project evidence and distinguish proposed from completed behavior.

**Acceptance:** every research claim has a source or is labelled assumption; requirement-to-feature traceability tests; scaffold diff preview; tests execute only a fixed reviewed profile in an isolated working directory; API secrets absent from logs/prompts/results; deployment target and exact artifact preview; explicit confirmation and audit for all external side effects; reproducible demo checklist.

### Phase 5 — shared product quality gates

Add frontend component/API tests, keyboard/accessibility checks, desktop/narrow-window review, usable local backup/export and restore, retention controls, and Windows 10/11 CI or repeatable VM tests. Measure idle and task-time RAM/CPU on an 8 GB device using a modest local model. Keep startup manual and dependencies optional where possible.

**Acceptance:** documented Windows clean install/start/use/stop logs; no Administrator requirement; no auto-start entries; API token remains loopback-only; database backup/restore integrity; progress/memory deletion and export tests; stable UI/API error states; measured memory budget agreed before merge; full automated suite and security review pass.

## Definition of done for every future module

A capability is not “implemented” until it has (1) a typed API/UI path, (2) authenticated and workspace-scoped persistence where applicable, (3) input/resource bounds, (4) a clear local/external data-flow statement, (5) permission gating appropriate to its effects, (6) verifiable results and audit events, (7) unit/API and failure-path tests, (8) migration/persistence tests, (9) user controls for correction/removal, (10) updated docs and limitation labels, and (11) a tested Windows path before claiming Windows support. No future capability may weaken the closed tool registry or the explicit approval model.
