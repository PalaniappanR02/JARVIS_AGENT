$ErrorActionPreference = "Stop"
$StateDir = Join-Path $env:LOCALAPPDATA "JARVIS\processes"
$Targets = @("backend.json", "frontend.json")
$Failures = 0

foreach ($Name in $Targets) {
  $StateFile = Join-Path $StateDir $Name
  if (-not (Test-Path $StateFile)) { continue }
  try { $State = Get-Content $StateFile -Raw | ConvertFrom-Json }
  catch { Write-Warning "Invalid process state in $StateFile; leaving processes untouched."; continue }
  $ProcessId = 0
  if (-not [int]::TryParse([string]$State.process_id, [ref]$ProcessId) -or -not $State.script) {
    Write-Warning "Incomplete process state in $StateFile; leaving processes untouched."
    continue
  }
  $Process = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction SilentlyContinue
  if ($null -eq $Process) {
    Remove-Item $StateFile -Force
    continue
  }
  if ($Process.CommandLine -notlike "*$($State.script)*") {
    Write-Warning "PID $ProcessId no longer matches the recorded JARVIS script path; leaving it untouched."
    Remove-Item $StateFile -Force
    continue
  }
  & taskkill.exe /PID $ProcessId /T /F | Out-Null
  if ($LASTEXITCODE -eq 0) {
    Write-Host "Stopped the tracked JARVIS process tree from $($State.script)."
    Remove-Item $StateFile -Force
  } else {
    Write-Warning "Could not stop PID $ProcessId. Process state was kept so you can retry."
    $Failures++
  }
}
if ($Failures -gt 0) { throw "One or more JARVIS process trees could not be stopped." }
Write-Host "JARVIS stop check finished."
