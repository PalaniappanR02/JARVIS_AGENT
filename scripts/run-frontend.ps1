$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) { throw "Run .\scripts\setup.ps1 first." }
Push-Location (Join-Path $Root "frontend")
try { npm run dev } finally { Pop-Location }
