import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / "ui.py"
DIST = ROOT / "dist"
BUILD = ROOT / "build"

cmd = [
    sys.executable,
    "-m",
    "PyInstaller",
    "--noconfirm",
    "--onefile",
    "--windowed",
    "--name",
    "NALA_UI",
    "--distpath",
    str(DIST),
    "--workpath",
    str(BUILD),
    str(ENTRY),
]

print("Building standalone executable for the UI...")
subprocess.run(cmd, check=True, cwd=ROOT)
print(f"Executable created at: {DIST / 'NALA_UI.exe'}")
