$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location "$scriptDir\Mark-XXXIX-main"
$python = Join-Path $scriptDir ".venv\Scripts\python.exe"
if (Test-Path $python) {
    & $python main.py
} else {
    python main.py
}
