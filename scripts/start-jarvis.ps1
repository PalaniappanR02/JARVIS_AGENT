$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$StateDir = Join-Path $env:LOCALAPPDATA "JARVIS\processes"
$BackendScript = Join-Path $PSScriptRoot "run-backend.ps1"
$FrontendScript = Join-Path $PSScriptRoot "run-frontend.ps1"
$BackendPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
$FrontendModules = Join-Path $Root "frontend\node_modules"

if (-not (Test-Path $BackendPython)) { throw "Backend dependencies are missing. Double-click setup.bat first." }
if (-not (Test-Path $FrontendModules)) { throw "Frontend dependencies are missing. Double-click setup.bat first." }

# Import only application variables from an optional local .env file. Values are
# assigned to this process and inherited by the launched JARVIS processes.
$AllowedEnv = @(
  "JARVIS_DATA_DIR", "JARVIS_WORKSPACE", "JARVIS_DOWNLOADS", "JARVIS_OLLAMA_URL",
  "JARVIS_OLLAMA_MODEL", "JARVIS_CORS_ORIGINS", "JARVIS_API_TOKEN", "VITE_API_URL"
)
$EnvFile = Join-Path $Root ".env"
if (Test-Path $EnvFile) {
  foreach ($Line in Get-Content -Path $EnvFile) {
    $Trimmed = $Line.Trim()
    if (-not $Trimmed -or $Trimmed.StartsWith("#")) { continue }
    if ($Trimmed -match '^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') {
      $Name = $Matches[1]
      if ($AllowedEnv -contains $Name) {
        $Value = $Matches[2].Trim()
        if ($Value.Length -ge 2 -and (($Value.StartsWith('"') -and $Value.EndsWith('"')) -or ($Value.StartsWith("'") -and $Value.EndsWith("'")))) {
          $Value = $Value.Substring(1, $Value.Length - 2)
        }
        [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
      }
    }
  }
}

function Test-LocalPortOpen([int]$Port) {
  $Client = [System.Net.Sockets.TcpClient]::new()
  try {
    $Pending = $Client.BeginConnect("127.0.0.1", $Port, $null, $null)
    if (-not $Pending.AsyncWaitHandle.WaitOne(250)) { return $false }
    try { $Client.EndConnect($Pending); return $true } catch { return $false }
  } finally { $Client.Dispose() }
}

function Wait-LocalHttp([string]$Url, [System.Diagnostics.Process]$Process, [int]$Seconds) {
  for ($Attempt = 0; $Attempt -lt $Seconds; $Attempt++) {
    if ($Process.HasExited) { throw "A JARVIS process exited before becoming ready. Check its PowerShell window for the error." }
    try {
      $Response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
      if ($Response.StatusCode -ge 200 -and $Response.StatusCode -lt 400) { return }
    } catch { }
    Start-Sleep -Seconds 1
  }
  throw "JARVIS did not become ready at $Url within $Seconds seconds. Check the minimized PowerShell window."
}

function Stop-LaunchProcessTree([System.Diagnostics.Process]$Process) {
  if ($null -ne $Process -and -not $Process.HasExited) {
    & taskkill.exe /PID $Process.Id /T /F | Out-Null
  }
}

if (Test-LocalPortOpen 8000) { throw "Port 8000 is already in use. Stop the other service before starting JARVIS." }
if (Test-LocalPortOpen 5173) { throw "Port 5173 is already in use. Stop the other service before starting JARVIS." }

$Backend = $null
$Frontend = $null
try {
  $BackendArgs = "-NoExit -NoProfile -ExecutionPolicy Bypass -File `"$BackendScript`""
  $Backend = Start-Process -FilePath "powershell.exe" -ArgumentList $BackendArgs -WorkingDirectory $Root -PassThru -WindowStyle Minimized
  Wait-LocalHttp "http://127.0.0.1:8000/health" $Backend 30

  $FrontendArgs = "-NoExit -NoProfile -ExecutionPolicy Bypass -File `"$FrontendScript`""
  $Frontend = Start-Process -FilePath "powershell.exe" -ArgumentList $FrontendArgs -WorkingDirectory $Root -PassThru -WindowStyle Minimized
  Wait-LocalHttp "http://127.0.0.1:5173/" $Frontend 45

  New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
  @{ process_id = $Backend.Id; script = $BackendScript } | ConvertTo-Json | Set-Content -Path (Join-Path $StateDir "backend.json") -Encoding utf8
  @{ process_id = $Frontend.Id; script = $FrontendScript } | ConvertTo-Json | Set-Content -Path (Join-Path $StateDir "frontend.json") -Encoding utf8

  Write-Host "JARVIS is ready at http://127.0.0.1:5173 (backend health check passed)."
  Write-Host "The API token file path is printed by the backend window. No Windows startup entry was created."
} catch {
  Stop-LaunchProcessTree $Frontend
  Stop-LaunchProcessTree $Backend
  throw
}
