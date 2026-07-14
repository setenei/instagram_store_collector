@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup_windows.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
pyinstaller --noconfirm --clean --onedir --windowed --name InstagramStoreCollector app.py

echo.
echo Build completed in dist\InstagramStoreCollector
pause
