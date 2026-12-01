"""
N.A.L.A. — Forex Trading Agent Tool
Wraps the autonomous forex trading agent as a NALA-callable action.

The trading agent runs in a background thread.
NALA can start, stop, check status, and query the latest cycle result
without blocking the voice interface.

Assumes the user's forex project lives at a configurable path
(defaults to ./forex_agent/ relative to NALA's base dir, or
set FOREX_PROJECT_PATH env var to override).
"""

import os
import sys
import time
import json
import threading
import subprocess
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ── Job state ─────────────────────────────────────────────────────
_lock = threading.Lock()
_job: dict[str, Any] | None = None   # tracks the running agent process


def _run_agent(cmd: list[str], job: dict):
    try:
        job["status"] = "RUNNING"
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        job["pid"] = proc.pid
        output_lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            output_lines.append(line)
            # Keep last 100 lines — enough for status queries
            if len(output_lines) > 100:
                output_lines.pop(0)
            job["tail"] = "\n".join(output_lines[-20:])

        proc.wait()
        job["returncode"] = proc.returncode
        job["status"]     = "STOPPED" if proc.returncode == 0 else "CRASHED"
    except Exception as e:
        job["status"] = "ERROR"
        job["tail"]   = str(e)
    finally:
        job["ended"] = time.time()


def forex_agent(parameters: dict, player=None, speak=None) -> str:
    """
    N.A.L.A. tool entry point for the Forex Trading Agent.

    Actions:
        start   — launch the trading agent (runs until stopped)
        stop    — terminate the running agent
        status  — report current status and last cycle info
        log     — return the last 20 lines of agent output
    """
    global _job

    action = parameters.get("action", "status").lower()
    symbol    = parameters.get("symbol")
    timeframe = parameters.get("timeframe")
    cycle_interval = parameters.get("cycle_interval_seconds")

    # Locate the forex project
    project_path = Path(
        os.environ.get("FOREX_PROJECT_PATH", "")
        or Path(__file__).resolve().parent.parent / "forex_agent"
    )
    main_py = project_path / "main.py"

    def _say(text: str):
        if speak: speak(text)
        if player: player.write_log(f"AGT: Forex — {text}")

    # ── STATUS ────────────────────────────────────────────────────
    if action == "status":
        with _lock:
            if _job is None:
                return "Forex trading agent has not been started."
            j = _job
            elapsed = int(time.time() - j["started"])
            m, s = divmod(elapsed, 60)
            tail = j.get("tail", "(no output yet)")
            return (f"Forex agent status: {j['status']}  "
                    f"| PID: {j.get('pid','—')}  "
                    f"| Running: {m}m {s}s\n"
                    f"Last output:\n{tail}")

    # ── LOG ───────────────────────────────────────────────────────
    if action == "log":
        with _lock:
            if _job is None:
                return "No forex agent has been run."
            return _job.get("tail", "No output captured yet.")

    # ── STOP ──────────────────────────────────────────────────────
    if action == "stop":
        with _lock:
            if _job is None or _job["status"] not in ("RUNNING",):
                return "No active forex agent to stop."
            pid = _job.get("pid")
        if pid:
            try:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                                   capture_output=True)
                else:
                    os.kill(pid, 15)   # SIGTERM
                _say("Forex trading agent stopped.")
                return f"Forex agent (PID {pid}) terminated."
            except Exception as e:
                return f"Failed to stop agent: {e}"
        return "Agent PID not found."

    # ── START ─────────────────────────────────────────────────────
    if action == "start":
        with _lock:
            if _job and _job["status"] == "RUNNING":
                return ("Forex agent is already running. "
                        "Say 'forex status' to check it or 'forex stop' to halt it.")

        if not main_py.exists():
            return (f"Forex project not found at {project_path}. "
                    f"Set the FOREX_PROJECT_PATH environment variable to your project root.")

        cmd = [sys.executable, str(main_py)]
        # Env overrides for symbol/timeframe/interval — injected via env vars
        # so we don't have to modify the Config class
        env = os.environ.copy()
        if symbol:
            env["TRADE_SYMBOL"]               = symbol
        if timeframe:
            env["TRADE_TIMEFRAME"]            = timeframe
        if cycle_interval:
            env["AGENT_CYCLE_INTERVAL_SECONDS"] = str(cycle_interval)

        job: dict[str, Any] = {
            "action":  "forex_trading",
            "started": time.time(),
            "ended":   None,
            "status":  "PENDING",
            "tail":    "",
            "pid":     None,
            "returncode": None,
        }
        t = threading.Thread(
            target=_run_agent,
            args=(cmd, job),
            kwargs={},
            daemon=True,
        )
        # Pass env to thread via closure
        def _run_with_env():
            _run_agent(cmd, job)

        job["thread"] = threading.Thread(target=_run_with_env, daemon=True)

        with _lock:
            _job = job
        job["thread"].start()

        cfg = []
        if symbol:       cfg.append(f"symbol={symbol}")
        if timeframe:    cfg.append(f"timeframe={timeframe}")
        if cycle_interval: cfg.append(f"interval={cycle_interval}s")
        cfg_str = ", ".join(cfg) if cfg else "using defaults from Config"

        _say(f"Forex trading agent started. {cfg_str}.")
        return (f"Forex trading agent launched in background.\n"
                f"Config: {cfg_str}\n"
                f"Project: {project_path}\n"
                f"Say 'forex status' to monitor, 'forex log' for output, "
                f"'forex stop' to halt.")

    return f"Unknown forex action: {action}. Use start | stop | status | log."
