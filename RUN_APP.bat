@echo off
setlocal
cd /d "%~dp0"
title Instagram Store Collector

if not exist ".venv\Scripts\python.exe" (
  echo The application is not installed yet.
  echo Run START_HERE.bat first.
  echo.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" "app.py"
if errorlevel 1 (
  echo.
  echo The application stopped with an error.
  echo Run DIAGNOSE.bat and send the displayed error or logs\diagnostic.txt.
  pause
)
