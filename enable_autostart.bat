@echo off
REM Enable NALA auto-startup on Windows boot
REM This script registers NALA to start automatically when the PC turns on

cd /d "%~dp0Mark-XXXIX-main"
python main.py --enable-startup

echo.
echo Auto-startup enabled! NALA will now start automatically on next boot.
echo.
pause
