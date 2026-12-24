$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Run .\scripts\setup.ps1 first." }

Write-Host "This downloads the Playwright Chromium runtime. It may use several hundred MB of disk space."
$Confirmation = Read-Host "Type INSTALL to continue"
if ($Confirmation -cne "INSTALL") {
  Write-Host "No browser runtime was installed."
  exit 0
}
& $Python -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "Playwright Chromium installation failed with exit code $LASTEXITCODE." }
Write-Host "Playwright Chromium installation completed. Browser automation remains disabled in this MVP."
