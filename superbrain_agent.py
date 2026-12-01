"""
N.A.L.A. — Superbrain Agent Action
Integrates the Superbrain neural network analysis engine as a
callable tool inside N.A.L.A.'s tool dispatch.

NALA can now:
  - Launch a Superbrain training run
  - Run analysis on a pre-trained model
  - Check the status of a running Superbrain job
  - Report results and errors back via voice

The Superbrain runs in a background thread so NALA remains
fully responsive during long training jobs.
"""

import os
import sys
import threading
import subprocess
import json
import time
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ── State tracking for background jobs ────────────────────────────
_job_lock   = threading.Lock()
_active_job: dict | None = None   # {thread, started, action, status, output}


def _run_superbrain_subprocess(cmd: list[str], job: dict):
    """
    Run superbrain_main.py as a subprocess so it gets its own
    Python environment (GPU memory, torch state, etc.) and doesn't
    interfere with N.A.L.A.'s asyncio event loop.
    """
    try:
        job["status"] = "RUNNING"
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=7200,   # 2-hour hard timeout
        )
        job["returncode"] = result.returncode
        job["output"]     = (result.stdout + result.stderr)[-4000:]  # last 4k chars
        job["status"]     = "COMPLETED" if result.returncode == 0 else "FAILED"
    except subprocess.TimeoutExpired:
        job["status"] = "TIMEOUT"
        job["output"] = "Superbrain job timed out after 2 hours."
    except Exception as e:
        job["status"] = "ERROR"
        job["output"] = str(e)
    finally:
        job["ended"] = time.time()


def superbrain_agent(parameters: dict, player=None, speak=None) -> str:
    """
    N.A.L.A. tool entry point for the Superbrain agent.

    Actions:
        train     — start a training run (background)
        analyze   — run analysis on existing model (background)
        status    — report status of the current/last job
        results   — return last job output text
        stop      — not supported (subprocesses run to completion)

    Parameters mirror superbrain_main.py's CLI args.
    """
    global _active_job

    action        = parameters.get("action", "status").lower()
    dataset       = parameters.get("dataset", "synthetic_brain_data")
    model_config  = parameters.get("model_config", "config/superbrain_model.json")
    analysis_config = parameters.get("analysis_config", "config/superbrain_analysis.json")
    output_dir    = parameters.get("output_dir", "output")
    device        = parameters.get("device", "cpu")   # default cpu — safer for NALA context
    epochs        = parameters.get("epochs", 10)
    batch_size    = parameters.get("batch_size", 64)
    lr            = parameters.get("learning_rate", 0.001)
    pretrain_path = parameters.get("pretrain_path")
    no_voice      = parameters.get("no_voice", True)  # NALA speaks; superbrain silent

    def _say(text: str):
        if speak:
            speak(text)
        if player:
            player.write_log(f"AGT: Superbrain — {text}")

    # ── STATUS ────────────────────────────────────────────────────
    if action == "status":
        with _job_lock:
            if _active_job is None:
                return "No Superbrain job has been started yet."
            j = _active_job
            elapsed = int(time.time() - j["started"])
            m, s    = divmod(elapsed, 60)
            status  = j["status"]
            ended   = f"  Duration: {m}m {s}s." if j.get("ended") else f"  Running for {m}m {s}s."
            return f"Superbrain job '{j['action']}': {status}.{ended}"

    # ── RESULTS ───────────────────────────────────────────────────
    if action == "results":
        with _job_lock:
            if _active_job is None:
                return "No Superbrain job has been run yet."
            j = _active_job
            if j["status"] in ("RUNNING", "PENDING"):
                return f"Job is still {j['status']} — check back shortly."
            out = j.get("output", "No output captured.")
            # Return last 800 chars — enough for NALA to summarize
            return f"Superbrain '{j['action']}' [{j['status']}]:\n{out[-800:]}"

    # ── BLOCK IF ALREADY RUNNING ──────────────────────────────────
    with _job_lock:
        if _active_job and _active_job["status"] in ("PENDING", "RUNNING"):
            return (f"A Superbrain job is already running "
                    f"(action={_active_job['action']}, "
                    f"status={_active_job['status']}). "
                    f"Ask for 'status' to check progress.")

    # ── BUILD COMMAND ─────────────────────────────────────────────
    # Locate superbrain_main.py relative to NALA's base dir
    base     = Path(__file__).resolve().parent.parent
    sb_main  = base / "superbrain_main.py"
    if not sb_main.exists():
        # Try project root
        sb_main = Path("superbrain_main.py").resolve()
    if not sb_main.exists():
        return ("superbrain_main.py not found. "
                "Please place it in the N.A.L.A. project root.")

    cmd = [sys.executable, str(sb_main),
           "--dataset",        dataset,
           "--model_config",   model_config,
           "--analysis_config", analysis_config,
           "--output_dir",     output_dir,
           "--device",         device,
           "--epochs",         str(epochs),
           "--batch_size",     str(batch_size),
           "--learning_rate",  str(lr)]

    if action == "analyze" or action == "analysis":
        cmd.append("--skip_training")
        if pretrain_path:
            cmd += ["--pretrain_path", pretrain_path]
        display_action = "analysis"
    else:
        display_action = "training"

    if no_voice:
        cmd.append("--no_voice")   # NALA will narrate; avoid double-TTS

    if pretrain_path and action not in ("analyze", "analysis"):
        cmd += ["--pretrain_path", pretrain_path]

    # ── LAUNCH ────────────────────────────────────────────────────
    job: dict[str, Any] = {
        "action":   display_action,
        "started":  time.time(),
        "ended":    None,
        "status":   "PENDING",
        "output":   "",
        "returncode": None,
    }

    t = threading.Thread(
        target=_run_superbrain_subprocess,
        args=(cmd, job),
        daemon=True,
    )
    job["thread"] = t

    with _job_lock:
        _active_job = job

    t.start()

    cfg_summary = (f"dataset={dataset}, device={device}, "
                   f"epochs={epochs}, batch_size={batch_size}, lr={lr}")
    _say(f"Superbrain {display_action} started. Config: {cfg_summary}.")

    return (f"Superbrain {display_action} launched in background.\n"
            f"Config: {cfg_summary}.\n"
            f"Output dir: {output_dir}\n"
            f"Say 'Superbrain status' to check progress, "
            f"or 'Superbrain results' when it finishes.")
