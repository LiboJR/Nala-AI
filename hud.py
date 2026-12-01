"""
E.D.I.T.H. — Personal Command Center (Module 7)

Tkinter HUD following your established Mark-XXXIX pattern:
  - single master tick loop (one root.after loop, not several competing ones)
  - dark blue / cyan palette, Orbitron font with graceful fallback
  - audio-reactive ring driven by mic RMS amplitude
  - status log + dashboard sections (Assistant / Vision / Projects / Files)

Run standalone with `python hud.py` to see it with simulated data, or drive
it from main.py with real amplitude/status callbacks.
"""

import math
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import config


def _resolve_font(root, size, weight="normal"):
    families = set(tkfont.families(root))
    family = config.FONT_FAMILY if config.FONT_FAMILY in families else "Consolas"
    if family not in families:
        family = "Segoe UI" if "Segoe UI" in families else "TkDefaultFont"
    return tkfont.Font(family=family, size=size, weight=weight)


class EdithHUD:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(f"{config.ASSISTANT_NAME} — Command Center")
        self.root.configure(bg=config.COLOR_BG)
        self.root.geometry("980x640")

        self.font_title = None
        self.font_mono = None
        self.font_small = None

        self.amplitude = 0.0
        self._amp_smoothed = 0.0
        self.status_text = "OFFLINE"
        self.awake = False
        self.log_lines = []

        self._build_layout()
        self._tick_start = time.time()
        self._schedule_tick()

    # --- layout ------------------------------------------------------------
    def _build_layout(self):
        self.font_title = _resolve_font(self.root, 22, "bold")
        self.font_mono = _resolve_font(self.root, 11)
        self.font_small = _resolve_font(self.root, 9)

        header = tk.Frame(self.root, bg=config.COLOR_BG)
        header.pack(fill="x", padx=16, pady=(14, 4))
        tk.Label(header, text=config.ASSISTANT_NAME, fg=config.COLOR_ACCENT,
                  bg=config.COLOR_BG, font=self.font_title).pack(side="left")
        self.status_label = tk.Label(header, text="OFFLINE", fg=config.COLOR_ACCENT_DIM,
                                      bg=config.COLOR_BG, font=self.font_mono)
        self.status_label.pack(side="right")

        body = tk.Frame(self.root, bg=config.COLOR_BG)
        body.pack(fill="both", expand=True, padx=16, pady=8)

        # Left: reactor ring canvas
        left = tk.Frame(body, bg=config.COLOR_BG)
        left.pack(side="left", fill="y", padx=(0, 16))
        self.canvas = tk.Canvas(left, width=280, height=280, bg=config.COLOR_BG,
                                  highlightthickness=0)
        self.canvas.pack()

        # Right: dashboard sections
        right = tk.Frame(body, bg=config.COLOR_BG)
        right.pack(side="left", fill="both", expand=True)

        self._section(right, "ASSISTANT")
        self._section(right, "PROJECTS")
        self._section(right, "TASKS")

        log_frame = tk.Frame(self.root, bg=config.COLOR_BG)
        log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        tk.Label(log_frame, text="ACTIVITY LOG", fg=config.COLOR_ACCENT_DIM,
                  bg=config.COLOR_BG, font=self.font_small).pack(anchor="w")
        self.log_box = tk.Text(log_frame, height=8, bg="#03101a", fg=config.COLOR_TEXT,
                                 insertbackground=config.COLOR_TEXT, font=self.font_small,
                                 relief="flat", highlightthickness=1,
                                 highlightbackground=config.COLOR_ACCENT_DIM)
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

    def _section(self, parent, title):
        frame = tk.Frame(parent, bg=config.COLOR_BG, highlightbackground=config.COLOR_ACCENT_DIM,
                           highlightthickness=1)
        frame.pack(fill="x", pady=4)
        tk.Label(frame, text=title, fg=config.COLOR_ACCENT, bg=config.COLOR_BG,
                  font=self.font_small).pack(anchor="w", padx=8, pady=(4, 0))
        body_label = tk.Label(frame, text="—", fg=config.COLOR_TEXT, bg=config.COLOR_BG,
                                font=self.font_mono, justify="left", anchor="w")
        body_label.pack(fill="x", padx=8, pady=(0, 6))
        setattr(self, f"_section_{title.lower()}", body_label)

    # --- public API (called from main.py / voice pipeline callbacks) -------
    def set_amplitude(self, value: float):
        self.amplitude = value

    def set_status(self, text: str):
        self.status_text = text
        self.awake = text in ("awake", "listening")

    def log(self, message: str):
        ts = time.strftime("%H:%M:%S")
        self.log_lines.append(f"[{ts}] {message}")
        self.log_lines = self.log_lines[-200:]

    def set_section(self, name: str, text: str):
        label = getattr(self, f"_section_{name.lower()}", None)
        if label:
            label.configure(text=text)

    # --- master tick loop (single loop, not multiple competing ones) ----
    def _schedule_tick(self):
        self._tick()
        self.root.after(config.TICK_MS, self._schedule_tick)

    def _tick(self):
        self.status_label.configure(text=self.status_text.upper(),
                                      fg=config.COLOR_ACCENT if self.awake else config.COLOR_ACCENT_DIM)
        self._draw_ring()
        self._flush_log()

    def _draw_ring(self):
        self._amp_smoothed = self._amp_smoothed * 0.7 + min(self.amplitude / 3000.0, 1.0) * 0.3
        c = self.canvas
        c.delete("all")
        cx, cy, base_r = 140, 140, 90
        t = time.time() - self._tick_start

        # outer static ring
        c.create_oval(cx - base_r, cy - base_r, cx + base_r, cy + base_r,
                       outline=config.COLOR_ACCENT_DIM, width=2)

        # audio-reactive segments
        segments = 36
        for i in range(segments):
            angle = (2 * math.pi / segments) * i + t * 0.4
            pulse = 6 + 26 * self._amp_smoothed * (0.5 + 0.5 * math.sin(t * 3 + i))
            r1 = base_r - 4
            r2 = r1 - pulse
            x1, y1 = cx + r1 * math.cos(angle), cy + r1 * math.sin(angle)
            x2, y2 = cx + r2 * math.cos(angle), cy + r2 * math.sin(angle)
            color = config.COLOR_ACCENT if self.awake else config.COLOR_ACCENT_DIM
            c.create_line(x1, y1, x2, y2, fill=color, width=2)

        # inner core
        core_r = 34 + 10 * self._amp_smoothed
        c.create_oval(cx - core_r, cy - core_r, cx + core_r, cy + core_r,
                       fill=config.COLOR_BG, outline=config.COLOR_ACCENT, width=2)
        c.create_text(cx, cy, text="E", fill=config.COLOR_ACCENT, font=self.font_title)

    def _flush_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("end", "\n".join(self.log_lines[-8:]))
        self.log_box.configure(state="disabled")

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    import random
    hud = EdithHUD()
    hud.set_status("listening")
    hud.set_section("assistant", "Gemini Live — connected\nModel: gemini-2.5-flash")
    hud.set_section("projects", "N.A.L.A. convergence (active)\nFaithHub (complete)")
    hud.set_section("tasks", "Wire vision_agent.py into fresh build")
    hud.log("HUD self-test started")

    def _simulate():
        hud.set_amplitude(random.uniform(0, 3000))
        hud.root.after(120, _simulate)

    _simulate()
    hud.run()
