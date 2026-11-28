@echo off
setlocal
cd /d "%~dp0"
title Instagram Store Collector - Diagnostics

if not exist "logs" mkdir "logs"
(
  echo Instagram Store Collector diagnostics
  echo Date: %date% %time%
  echo Folder: %cd%
  echo.
  echo --- Required files ---
  for %%F in (app.py instagram_store_collector\ui.py instagram_store_collector\config.py instagram_store_collector\instagram_client.py instagram_store_collector\excel_store.py instagram_store_collector\state_store.py requirements.txt instagram_store_collector\create_example_workbook.py) do (
    if exist "%%F" (echo OK: %%F) else (echo MISSING: %%F)
  )
  echo.
  echo --- Python launcher ---
  where py 2^>nul
  py -3 --version 2^>nul
  echo.
  echo --- Virtual environment ---
  if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" --version
    ".venv\Scripts\python.exe" -c "import sys, tkinter, openpyxl, playwright, instagram_store_collector.ui; print('Imports OK'); print(sys.executable)"
    ".venv\Scripts\python.exe" -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); print('Chromium:', p.chromium.executable_path); p.stop()"
  ) else (
    echo MISSING: .venv\Scripts\python.exe
  )
) > "logs\diagnostic.txt" 2>&1

type "logs\diagnostic.txt"
echo.
echo Saved to logs\diagnostic.txt
pause
