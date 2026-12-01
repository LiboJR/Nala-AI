# Enable NALA auto-startup on Windows boot
# This script registers NALA to start automatically when the PC turns on

Set-Location "$PSScriptRoot\Mark-XXXIX-main"
python main.py --enable-startup

Write-Host ""
Write-Host "Auto-startup enabled! NALA will now start automatically on next boot."
Write-Host ""
Pause
