import os
import subprocess
import sys
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
VENV_PYTHON = BASE_DIR / ".venv" / "Scripts" / "python.exe"


def main() -> None:
    scripts = [BASE_DIR / "main.py"]

    print("[LAUNCHER] Starting all bots...")
    processes = []
    for script in scripts:
        if not script.exists():
            print(f"[LAUNCHER] Missing script: {script}")
            continue
        cmd = [str(VENV_PYTHON), str(script)]
        proc = subprocess.Popen(cmd, cwd=str(BASE_DIR), creationflags=subprocess.CREATE_NEW_CONSOLE)
        processes.append(proc)
        print(f"[LAUNCHER] Started {script.name} with pid {proc.pid}")
        time.sleep(1)

    print("[LAUNCHER] All bots launched. Press Ctrl+C to stop the launcher.")
    try:
        while True:
            time.sleep(5)
            for proc in processes:
                if proc.poll() is not None:
                    print(f"[LAUNCHER] A bot exited with code {proc.returncode}; restarting it")
                    # restart the dead bot using its original script if possible
                    idx = processes.index(proc)
                    script = scripts[idx]
                    new_proc = subprocess.Popen(
                        [str(VENV_PYTHON), str(script)],
                        cwd=str(BASE_DIR),
                        creationflags=subprocess.CREATE_NEW_CONSOLE,
                    )
                    processes[idx] = new_proc
                    print(f"[LAUNCHER] Restarted {script.name} with pid {new_proc.pid}")
    except KeyboardInterrupt:
        print("[LAUNCHER] Stopping all bot processes...")
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
        for proc in processes:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    main()
