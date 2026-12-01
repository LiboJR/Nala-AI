@echo off
setlocal
cd /d "%~dp0"
python build_exe.py
if errorlevel 1 (
    echo.
    echo Build failed. Install dependencies with: python -m pip install -r requirements.txt
    pause
)
