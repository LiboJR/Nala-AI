"""
E.D.I.T.H. — Main Orchestrator

Wires together:
  - memory.Memory            (Module 6: Long-Term Memory)
  - voice_pipeline.VoicePipeline  (Modules 1 & 2: Conversation + Voice)
  - hud.EdithHUD              (Module 7: Personal Command Center)
  - file_intel / vision_module  (Modules 9 & 3/4, invoked as tools/on-demand)

Run:
    export GEMINI_API_KEY="your-key-here"
    python main.py

The HUD runs on the main thread (Tkinter requirement). The async voice
pipeline runs on a background thread with its own event loop, and pushes
status/amplitude updates back to the HUD via thread-safe `root.after(0, ...)`
calls — the same pattern that avoids Tkinter cross-thread crashes in your
Mark-XXXIX HUD.
"""

import asyncio
import threading
import sys

import config
from memory import Memory
from hud import EdithHUD

try:
    from voice_pipeline import VoicePipeline
    VOICE_AVAILABLE = True
except RuntimeError as e:
    VOICE_AVAILABLE = False
    _voice_import_error = str(e)


class EdithApp:
    def __init__(self):
        self.memory = Memory()
        self.hud = EdithHUD()
        self.pipeline = None
        self._voice_thread = None
        self._voice_loop = None

        self._refresh_dashboard()

    def _refresh_dashboard(self):
        projects = self.memory.list_projects()
        proj_text = "\n".join(f"{p['name']} ({p['status']})" for p in projects) or "No projects yet"
        self.hud.set_section("projects", proj_text)

        tasks = self.memory.list_open_tasks()
        task_text = "\n".join(t["title"] for t in tasks[:6]) or "No open tasks"
        self.hud.set_section("tasks", task_text)

        model_line = f"Gemini Live — {config.GEMINI_LIVE_MODEL}" if VOICE_AVAILABLE else "Voice pipeline unavailable"
        self.hud.set_section("assistant", model_line)

    # --- thread-safe callbacks from the voice pipeline ---------------------
    def _on_status(self, status: str):
        self.hud.root.after(0, lambda: (self.hud.set_status(status), self.hud.log(f"status: {status}")))

    def _on_amplitude(self, amp: float):
        self.hud.root.after(0, lambda: self.hud.set_amplitude(amp))

    def _voice_thread_main(self):
        self._voice_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._voice_loop)
        self.pipeline = VoicePipeline(self.memory, on_status=self._on_status, on_amplitude=self._on_amplitude)
        try:
            self._voice_loop.run_until_complete(self.pipeline.run())
        except Exception as e:
            self.hud.root.after(0, lambda: self.hud.log(f"voice pipeline error: {e}"))

    def start_voice(self):
        if not VOICE_AVAILABLE:
            self.hud.log(f"Voice disabled: {_voice_import_error}")
            return
        if not config.GEMINI_API_KEY:
            self.hud.log("GEMINI_API_KEY not set — voice pipeline will not connect.")
            return
        self._voice_thread = threading.Thread(target=self._voice_thread_main, daemon=True)
        self._voice_thread.start()
        self.hud.log("Voice pipeline starting…")

    def run(self):
        self.hud.log(f"{config.ASSISTANT_NAME} command center online.")
        self.start_voice()
        self.hud.run()


if __name__ == "__main__":
    app = EdithApp()
    try:
        app.run()
    except KeyboardInterrupt:
        sys.exit(0)
