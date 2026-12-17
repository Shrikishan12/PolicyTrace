@echo off
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Install PolicyTrace using the setup steps in README.md.
    pause
    exit /b 1
)
echo Keep this window open while using PolicyTrace. Press Ctrl+C to stop.
"venv\Scripts\python.exe" -m src.dashboard --open
if errorlevel 1 pause
