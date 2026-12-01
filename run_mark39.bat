@echo off
set SCRIPT_DIR=%~dp0
cd /d "%SCRIPT_DIR%\Mark-XXXIX-main"
if exist "%SCRIPT_DIR%\.venv\Scripts\python.exe" (
    "%SCRIPT_DIR%\.venv\Scripts\python.exe" main.py
) else (
    python main.py
)
pause
