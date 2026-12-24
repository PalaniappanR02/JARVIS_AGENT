$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run .\scripts\setup.ps1 first." }
Push-Location (Join-Path $Root "backend")
try { & $Python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 } finally { Pop-Location }
