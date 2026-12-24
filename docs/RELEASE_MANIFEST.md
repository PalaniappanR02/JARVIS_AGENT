# JARVIS source release manifest

| Field | Value |
|---|---|
| Release version | `JARVIS-SOURCE-2026.12.24-R3` |
| Build date | 2026-12-24 |
| Source version identifier | `JARVIS-SOURCE-2026.12.24-R3` |
| Git commit | Not available: the supplied source directory has no `.git` repository |
| Source directory used | `/home/ubuntu/jarvis` |
| File count | 84 regular files in the release ZIP, including this manifest |
| Release archive | `JARVIS-source-release-2026-12-24-r3.zip` |

## Verification results

- Backend compilation: `python -m compileall -q app tests` passed.
- Backend tests: `python -m pytest -q` — **41 passed**, with one upstream Starlette/AnyIO deprecation warning.
- Frontend: `npm run build` passed with TypeScript and Vite (Vite 6.4.6).
- Source/release consistency: the release packaging procedure checks ZIP CRC and compares every included file byte-for-byte with this working tree.
- Archive exclusions: secrets, local databases, virtual environments, `node_modules`, caches, and compiled build output are excluded.
- Windows verification: **not run**. The Windows 11 setup/start/stop scripts and ACL behavior remain unverified on a Windows machine.

## Known limitations

The release provides four workspace profiles, workspace-tagged tasks, scoped memory CRUD, and local workspace progress tracking. It does not implement repository source reading, code execution or test running, Git operations, LeetCode or aptitude integrations, résumé evaluation, GATE or scholarly-paper/PDF tools, hackathon research/scaffolding, third-party API integrations, or deployment. Frontend browser interaction, live Ollama inference, and live public-page reading were not tested. Browser DNS rebinding and Windows filesystem path-swap risks remain documented in `SECURITY.md`.

No unrestricted shell execution or automatic startup is present. Existing typed tool allowlists and approval controls remain in place.
