@echo off
setlocal
cd /d "%~dp0"
where powershell.exe >nul 2>nul
if errorlevel 1 (
  echo ERROR: Windows PowerShell was not found.
  pause
  exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
set "JARVIS_EXIT=%ERRORLEVEL%"
if not "%JARVIS_EXIT%"=="0" (
  echo.
  echo Setup failed with exit code %JARVIS_EXIT%. Read the error above, fix it, then run setup.bat again.
) else (
  echo.
  echo Setup finished. Next, run start.bat.
)
pause
exit /b %JARVIS_EXIT%
