@echo off
setlocal
cd /d "%~dp0"
title Instagram Store Collector - Setup and Run

if not exist "app.py" (
  echo ERROR: app.py was not found.
  echo Extract the entire ZIP file first, then run START_HERE.bat from the extracted folder.
  echo.
  pause
  exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_and_run.ps1"
if errorlevel 1 (
  echo.
  echo Setup or startup failed. Read the error above.
  echo A diagnostic log is available in the logs folder.
  pause
)
