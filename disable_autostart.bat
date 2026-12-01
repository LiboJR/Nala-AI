@echo off
REM Disable NALA auto-startup on Windows boot

cd /d "%~dp0Mark-XXXIX-main"
python main.py --disable-startup

echo.
echo Auto-startup disabled! NALA will no longer start automatically on boot.
echo.
pause
