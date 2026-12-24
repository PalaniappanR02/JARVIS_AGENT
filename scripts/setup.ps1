$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
  throw "Python launcher 'py' was not found. Install Python 3.11+ and enable the launcher."
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  throw "Node.js was not found. Install Node.js 20+ first."
}
& py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer was not found by the py launcher." }
$NodeVersion = & node -p "process.versions.node"
if ($LASTEXITCODE -ne 0 -or $NodeVersion -notmatch '^\d+\.\d+') { throw "Could not read the installed Node.js version." }
$NodeMajor = [int]($NodeVersion.Split('.')[0])
if ($NodeMajor -lt 20) { throw "Node.js 20 or newer is required." }

Push-Location (Join-Path $Root "backend")
try {
  if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & py -3 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the backend virtual environment." }
  }
  & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  if ($LASTEXITCODE -ne 0) { throw "Backend dependency installation failed." }
} finally { Pop-Location }

Push-Location (Join-Path $Root "frontend")
try {
  & npm install
  if ($LASTEXITCODE -ne 0) { throw "Frontend dependency installation failed." }
} finally { Pop-Location }

Write-Host "JARVIS development dependencies installed. No admin rights were requested."
