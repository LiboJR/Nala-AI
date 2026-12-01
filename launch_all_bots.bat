@echo off
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
    .venv\Scripts\python.exe launch_all_bots.py
) else (
    python launch_all_bots.py
)
