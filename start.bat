@echo off
setlocal
cd /d "%~dp0"
where powershell.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Windows PowerShell was not found.
  pause
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start-jarvis.ps1"
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo.
  echo JARVIS did not start. Check the error above and the minimized PowerShell windows.
  pause
  exit /b %JARVIS_EXIT%
)
echo.
echo Open http://127.0.0.1:5173 and use the token file path printed by the backend window.
exit /b 0
