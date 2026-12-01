import os
import subprocess
import sys
from typing import Optional


def execute_command(command: str, cwd: Optional[str] = None, timeout: int = 15):
    """Execute a shell command and return structured output for the UI."""
    try:
        completed = subprocess.run(
            command,
            cwd=cwd or os.getcwd(),
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (completed.stdout or "").strip()
        error = (completed.stderr or "").strip()
        combined = "\n".join(part for part in [output, error] if part)
        return {
            "ok": completed.returncode == 0,
            "returncode": completed.returncode,
            "output": combined,
            "command": command,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": None,
            "output": f"Command timed out after {timeout}s",
            "command": command,
        }
    except Exception as exc:
        return {
            "ok": False,
            "returncode": None,
            "output": str(exc),
            "command": command,
        }
