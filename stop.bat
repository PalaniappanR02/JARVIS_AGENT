@echo off
setlocal
cd /d "%~dp0"
where powershell.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Windows PowerShell was not found.
  pause
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop-jarvis.ps1"
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo.
  echo JARVIS did not stop cleanly. Review the warnings above and run stop.bat again if needed.
  pause
  exit /b %JARVIS_EXIT%
)
echo.
echo JARVIS is stopped.
exit /b 0
