from __future__ import annotations

"""
NALA — Premium Personal Intelligence Interface
-----------------------------------------------
PyQt6 UI replacement for the previous NALA interface.

Keeps the useful public API of the original UI:
    NALAUi(...)
    ui.on_text_command = callback
    ui.set_state(...)
    ui.write_log(...)
    ui.start_speaking()
    ui.stop_speaking()
    ui.muted
    ui.current_file
    ui.wait_for_api_key()

Optional dependency:
    psutil

Required:
    PyQt6
"""

import html
import json
import math
import os
import platform
import random
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, cast

try:
    import psutil
except Exception:  # pragma: no cover - optional dependency in some environments
    psutil = None

from PyQt6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from actions.gemini_auth import looks_like_real_api_key

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PyQt6.QtMultimediaWidgets import QVideoWidget
except ImportError:  # pragma: no cover - optional Qt multimedia components
    QAudioOutput = None
    QMediaPlayer = None
    QVideoWidget = None


# ---------------------------------------------------------------------------
# PATHS / CONFIG
# ---------------------------------------------------------------------------

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    try:
        return Path(__file__).resolve().parent
    except NameError:
        return Path.cwd()


BASE_DIR = _base_dir()
CONFIG_DIR = BASE_DIR / "config"
API_FILE = CONFIG_DIR / "api_keys.json"

DEFAULT_W, DEFAULT_H = 1440, 900
MIN_W, MIN_H = 1120, 700

OS_NAME = platform.system()


def _is_placeholder_api_key(value: str) -> bool:
    text = (value or "").strip().lower()
    if not text:
        return True
    banned = (
        "secret",
        "placeholder",
        "demo",
        "example",
        "changeme",
        "your_api_key",
        "your api key",
        "your key",
        "api_key",
        "insert key",
        "replace me",
        "test_key",
        "fake_key",
    )
    return any(token in text for token in banned) or text.startswith("your")


# ---------------------------------------------------------------------------
# COLORS
# ---------------------------------------------------------------------------

class C:
    BG = "#030712"
    BG2 = "#06101f"
    PANEL = "#081426"
    PANEL2 = "#0b1a31"
    PANEL3 = "#0e2140"

    BORDER = "#17365c"
    BORDER2 = "#20507e"
    BORDER_BRIGHT = "#1ca8e8"

    CYAN = "#35d9ff"
    CYAN2 = "#00aeea"
    BLUE = "#4d7cff"
    VIOLET = "#8b72ff"

    GREEN = "#27ef91"
    GREEN2 = "#13b86d"
    YELLOW = "#ffc857"
    RED = "#ff5d7f"
    MAGENTA = "#d26cff"

    WHITE = "#f4f8ff"
    TEXT = "#dbe9ff"
    TEXT2 = "#a3b8d7"
    MUTED = "#617b9f"

    BLACK = "#02050b"


def qcolor(value: str, alpha: int = 255) -> QColor:
    c = QColor(value)
    c.setAlpha(alpha)
    return c


def card_style(
    bg: str = C.PANEL,
    border: str = C.BORDER,
    radius: int = 12,
) -> str:
    return f"""
        QWidget {{
            background: {bg};
            border: 1px solid {border};
            border-radius: {radius}px;
        }}
    """


# ---------------------------------------------------------------------------
# SYSTEM METRICS
# ---------------------------------------------------------------------------

class SystemMetrics:
    def __init__(self):
        self.cpu = 0.0
        self.mem = 0.0
        self.net = 0.0
        self.gpu = -1.0
        self.temp = -1.0
        self.disk = 0.0
        self.battery = -1.0

        self._lock = threading.Lock()
        self._last_net = None
        self._last_net_t = time.time()
        self.running = True

        if psutil is not None:
            self._last_net = psutil.net_io_counters()
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.running:
            try:
                self._update()
            except Exception:
                pass
            time.sleep(1.2)

    def _update(self):
        if psutil is None:
            with self._lock:
                self.cpu = 0.0
                self.mem = 0.0
                self.net = 0.0
                self.gpu = -1.0
                self.temp = -1.0
                self.disk = 0.0
                self.battery = -1.0
            return

        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent

        nc = psutil.net_io_counters()
        now = time.time()
        if self._last_net is None:
            net_mb = 0.0
        else:
            dt = max(now - self._last_net_t, 0.001)
            sent = max(0, nc.bytes_sent - self._last_net.bytes_sent) / dt
            recv = max(0, nc.bytes_recv - self._last_net.bytes_recv) / dt
            net_mb = (sent + recv) / (1024 * 1024)

        self._last_net = nc
        self._last_net_t = now

        gpu = self._get_gpu()
        temp = self._get_temp()

        try:
            disk = psutil.disk_usage(str(Path.home().anchor or "/")).percent
        except Exception:
            disk = 0.0

        try:
            battery_obj = psutil.sensors_battery()
            battery = battery_obj.percent if battery_obj else -1.0
        except Exception:
            battery = -1.0

        with self._lock:
            self.cpu = cpu
            self.mem = mem
            self.net = net_mb
            self.gpu = gpu
            self.temp = temp
            self.disk = disk
            self.battery = battery

    def _get_gpu(self) -> float:
        try:
            r = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if r.returncode == 0:
                values = [
                    float(x.strip())
                    for x in r.stdout.splitlines()
                    if x.strip()
                ]
                if values:
                    return sum(values) / len(values)
        except Exception:
            pass

        return -1.0

    def _get_temp(self) -> float:
        try:
            temps = getattr(psutil, "sensors_temperatures", lambda: {})()
            preferred = [
                "coretemp",
                "k10temp",
                "cpu_thermal",
                "acpitz",
                "cpu-thermal",
                "zenpower",
            ]
            for name in preferred:
                if name in temps and temps[name]:
                    return float(temps[name][0].current)

            for entries in temps.values():
                if entries:
                    return float(entries[0].current)
        except Exception:
            pass

        return -1.0

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "cpu": self.cpu,
                "mem": self.mem,
                "net": self.net,
                "gpu": self.gpu,
                "temp": self.temp,
                "disk": self.disk,
                "battery": self.battery,
            }


_metrics = SystemMetrics()


# ---------------------------------------------------------------------------
# ANIMATED NALA CORE
# ---------------------------------------------------------------------------

class NalaCore(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.state = "LISTENING"
        self.speaking = False
        self.muted = False

        self._tick = 0
        self._phase = 0.0
        self._pulse = 0.0
        self._stars = []
        self._particles = []
        self._wave = [0.0] * 42

        self.setMinimumSize(360, 360)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(16)

    def _animate(self):
        self._tick += 1
        self._phase = (self._phase + 0.012) % (2 * math.pi)

        speed = 0.05 if self.state in ("LISTENING", "IDLE") else 0.14
        self._pulse = (self._pulse + speed) % (2 * math.pi)

        if not self._stars:
            self._stars = [
                (
                    random.random(),
                    random.random(),
                    random.uniform(0.5, 2.0),
                    random.random() * math.pi * 2,
                )
                for _ in range(115)
            ]

        if self.speaking or self.state in ("THINKING", "PROCESSING"):
            if random.random() < 0.32:
                a = random.random() * math.pi * 2
                r = random.uniform(0.23, 0.42)
                self._particles.append([
                    math.cos(a) * r,
                    math.sin(a) * r,
                    random.uniform(0.001, 0.004),
                    random.uniform(0, math.pi * 2),
                ])

        updated = []
        for x, y, r, phase in self._particles:
            r += 0.002
            if r < 0.58:
                updated.append([x, y, r, phase])
        self._particles = updated[-80:]

        for i in range(len(self._wave)):
            base = math.sin(self._tick * 0.08 + i * 0.47)
            jitter = random.uniform(-0.25, 0.25)
            self._wave[i] = abs(base + jitter) * (
                1.0 if self.speaking else 0.45
            )

        self.update()

    def _state_color(self) -> QColor:
        if self.muted:
            return qcolor(C.RED)
        if self.speaking:
            return qcolor(C.VIOLET)
        if self.state == "THINKING":
            return qcolor(C.BLUE)
        if self.state == "PROCESSING":
            return qcolor(C.CYAN)
        return qcolor(C.CYAN)

    def paintEvent(self, a0):
        del a0

        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
        except Exception:
            return

        W = self.width()
        H = self.height()
        cx = W / 2
        cy = H / 2
        R = min(W, H) * 0.42

        # Background
        bg = QLinearGradient(0, 0, W, H)
        bg.setColorAt(0.0, QColor("#020611"))
        bg.setColorAt(0.5, QColor("#061226"))
        bg.setColorAt(1.0, QColor("#020712"))
        p.fillRect(self.rect(), QBrush(bg))

        # Soft radial glow
        glow = QRadialGradient(cx, cy, R * 1.35)
        glow.setColorAt(0.0, qcolor(C.CYAN, 32))
        glow.setColorAt(0.45, qcolor(C.BLUE, 16))
        glow.setColorAt(1.0, qcolor(C.BG, 0))
        p.fillRect(self.rect(), QBrush(glow))

        # Star field
        for nx, ny, size, phase in self._stars:
            x = nx * W
            y = ny * H
            twinkle = 0.55 + 0.45 * math.sin(
                self._tick * 0.025 + phase
            )
            alpha = int(90 + 90 * twinkle)
            p.setPen(QPen(QColor(100, 205, 255, alpha), 1))
            p.drawEllipse(
                QRectF(
                    x - size / 2,
                    y - size / 2,
                    size,
                    size,
                )
            )

        col = self._state_color()

        # Fine grid
        p.setPen(QPen(qcolor(C.CYAN, 15), 1))
        grid = 42
        for x in range(0, W, grid):
            p.drawLine(QPointF(x, 0), QPointF(x, H))
        for y in range(0, H, grid):
            p.drawLine(QPointF(0, y), QPointF(W, y))

        # Outer orbital rings
        rings = [0.29, 0.37, 0.45, 0.53]
        for i, frac in enumerate(rings):
            rr = R * frac * 2.0
            alpha = 85 - i * 12
            p.setPen(QPen(qcolor(C.CYAN, alpha), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(cx - rr, cy - rr, rr * 2, rr * 2))

        # Animated segmented arcs
        for i, frac in enumerate((0.31, 0.39, 0.47)):
            rr = R * frac * 2.0
            angle = self._phase * (1.0 + i * 0.25) * 57
            pen = QPen(col, 2 if i == 0 else 1)
            pen.setColor(qcolor(col.name(), 150 - i * 25))
            p.setPen(pen)
            rect = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            for j in range(4):
                start = angle + j * 90
                p.drawArc(rect, int(start * 16), int(48 * 16))

        # Pulsing rings
        pulse = 0.5 + 0.5 * math.sin(self._pulse)
        for i in range(4):
            rr = R * (0.18 + i * 0.075) + pulse * 5
            alpha = max(15, 90 - i * 17)
            p.setPen(QPen(qcolor(col.name(), alpha), 1))
            p.drawEllipse(QRectF(cx - rr, cy - rr, rr * 2, rr * 2))

        # Orbiting nodes
        for i in range(6):
            angle = self._phase * (0.7 + i * 0.08) + i
            rr = R * (0.38 + (i % 2) * 0.075)
            x = cx + math.cos(angle) * rr
            y = cy + math.sin(angle) * rr
            node_r = 3 + (2 if i == 0 else 0)
            p.setPen(QPen(qcolor(C.CYAN, 180), 1))
            p.setBrush(QBrush(qcolor(C.CYAN, 100)))
            p.drawEllipse(
                QRectF(
                    x - node_r,
                    y - node_r,
                    node_r * 2,
                    node_r * 2,
                )
            )

        # Particle trails
        for px, py, pr, phase in self._particles:
            x = cx + px * R
            y = cy + py * R
            alpha = int(170 * max(0.15, 1.0 - pr))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(qcolor(C.CYAN, alpha)))
            p.drawEllipse(QPointF(x, y), 2.0, 2.0)

        # Core glow
        core_r = R * 0.22
        for i in range(9, 0, -1):
            rr = core_r * (0.65 + i / 10)
            alpha = int(6 + 5 * i)
            p.setBrush(QBrush(qcolor(col.name(), alpha)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(
                QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
            )

        # Core disc
        disc = QRadialGradient(cx, cy, core_r)
        disc.setColorAt(0.0, qcolor("#123a62", 255))
        disc.setColorAt(0.65, qcolor("#07172c", 255))
        disc.setColorAt(1.0, qcolor("#030b17", 255))
        p.setBrush(QBrush(disc))
        p.setPen(QPen(qcolor(C.CYAN, 190), 2))
        p.drawEllipse(
            QRectF(
                cx - core_r,
                cy - core_r,
                core_r * 2,
                core_r * 2,
            )
        )

        # NALA text
        p.setPen(QPen(QColor(C.WHITE)))
        p.setFont(QFont("Segoe UI", max(18, int(R * 0.12)), QFont.Weight.Bold))
        p.drawText(
            QRectF(cx - core_r, cy - 20, core_r * 2, 40),
            Qt.AlignmentFlag.AlignCenter,
            "NALA",
        )

        # Crosshair
        p.setPen(QPen(qcolor(C.CYAN, 80), 1))
        gap = R * 0.68
        p.drawLine(QPointF(cx - R, cy), QPointF(cx - gap, cy))
        p.drawLine(QPointF(cx + gap, cy), QPointF(cx + R, cy))
        p.drawLine(QPointF(cx, cy - R), QPointF(cx, cy - gap))
        p.drawLine(QPointF(cx, cy + gap), QPointF(cx, cy + R))

        # Corner brackets
        p.setPen(QPen(qcolor(C.CYAN, 150), 2))
        bracket = 22
        for x, y, sx, sy in (
            (12, 12, 1, 1),
            (W - 12, 12, -1, 1),
            (12, H - 12, 1, -1),
            (W - 12, H - 12, -1, -1),
        ):
            p.drawLine(
                QPointF(x, y),
                QPointF(x + bracket * sx, y),
            )
            p.drawLine(
                QPointF(x, y),
                QPointF(x, y + bracket * sy),
            )

        # State
        state_text = self.state
        state_color = C.CYAN

        if self.muted:
            state_text = "MICROPHONE MUTED"
            state_color = C.RED
        elif self.speaking:
            state_text = "SPEAKING"
            state_color = C.VIOLET
        elif self.state == "LISTENING":
            state_text = "LISTENING"
            state_color = C.GREEN
        elif self.state == "THINKING":
            state_text = "THINKING"
            state_color = C.BLUE
        elif self.state == "PROCESSING":
            state_text = "PROCESSING"
            state_color = C.CYAN

        p.setPen(QPen(qcolor(state_color, 240), 1))
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        p.drawText(
            QRectF(0, cy + R * 0.83, W, 28),
            Qt.AlignmentFlag.AlignCenter,
            f"●  {state_text}",
        )

        # Waveform
        wy = cy + R * 0.93
        bar_w = max(3, W / len(self._wave) * 0.58)
        start_x = (W - len(self._wave) * bar_w) / 2

        for i, value in enumerate(self._wave):
            h = 4 + value * (28 if self.speaking else 13)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(qcolor(
                C.VIOLET if self.speaking else C.CYAN,
                170,
            )))
            p.drawRoundedRect(
                QRectF(
                    start_x + i * bar_w,
                    wy - h / 2,
                    max(1.0, bar_w - 1),
                    h,
                ),
                2,
                2,
            )


# ---------------------------------------------------------------------------
# REUSABLE CARDS
# ---------------------------------------------------------------------------

class SectionTitle(QWidget):
    def __init__(self, title: str, action: str | None = None, parent=None):
        super().__init__(parent)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 4)
        row.setSpacing(6)

        icon = QLabel("◈")
        icon.setStyleSheet(
            f"color:{C.CYAN}; background:transparent; border:none;"
        )
        icon.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        row.addWidget(icon)

        label = QLabel(title)
        label.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        label.setStyleSheet(
            f"color:{C.TEXT}; background:transparent; border:none;"
        )
        row.addWidget(label)

        row.addStretch()

        if action:
            act = QLabel(action)
            act.setFont(QFont("Segoe UI", 7))
            act.setStyleSheet(
                f"color:{C.CYAN}; background:transparent; border:none;"
            )
            row.addWidget(act)


class MetricCard(QWidget):
    def __init__(self, name: str, accent: str, parent=None):
        super().__init__(parent)

        self.name = name
        self.accent = accent
        self.value = 0.0
        self.text = "N/A"
        self.history = [0.0] * 24

        self.setMinimumHeight(72)
        self.setStyleSheet(card_style(C.PANEL2, C.BORDER, 10))

    def set_value(self, value: float, text: str):
        self.value = max(0, min(100, value))
        self.text = text
        self.history.append(self.value)
        self.history = self.history[-24:]
        self.update()

    def paintEvent(self, a0):
        del a0
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
        except Exception:
            return

        W = self.width()
        H = self.height()

        # Header
        p.setPen(QPen(qcolor(C.TEXT2), 1))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(
            QRectF(12, 9, 70, 18),
            Qt.AlignmentFlag.AlignLeft,
            self.name,
        )

        p.setPen(QPen(qcolor(self.accent), 1))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(
            QRectF(W - 90, 8, 78, 20),
            Qt.AlignmentFlag.AlignRight,
            self.text,
        )

        # Progress track
        x = 12
        y = H - 16
        w = W - 24
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(qcolor(C.BG, 220)))
        p.drawRoundedRect(QRectF(x, y, w, 5), 3, 3)

        p.setBrush(QBrush(qcolor(self.accent, 210)))
        p.drawRoundedRect(
            QRectF(x, y, w * self.value / 100, 5),
            3,
            3,
        )

        # Mini graph
        if len(self.history) > 1:
            path = QPainterPath()
            graph_x = x
            graph_y = H - 34
            graph_w = W - 24
            graph_h = 12

            for i, val in enumerate(self.history):
                xx = graph_x + i / (len(self.history) - 1) * graph_w
                yy = graph_y + graph_h - (
                    val / 100 * graph_h
                )
                if i == 0:
                    path.moveTo(xx, yy)
                else:
                    path.lineTo(xx, yy)

            p.setPen(QPen(qcolor(self.accent, 150), 1))
            p.drawPath(path)


class StatusCard(QWidget):
    def __init__(
        self,
        title: str,
        value: str,
        description: str,
        accent: str,
        parent=None,
    ):
        super().__init__(parent)
        self.setStyleSheet(card_style(C.PANEL2, C.BORDER, 12))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)

        title_lbl = QLabel(title)
        title_lbl.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        title_lbl.setStyleSheet(
            f"color:{C.TEXT2}; background:transparent; border:none;"
        )
        layout.addWidget(title_lbl)

        value_lbl = QLabel(value)
        value_lbl.setFont(QFont("Segoe UI", 18, QFont.Weight.Bold))
        value_lbl.setStyleSheet(
            f"color:{accent}; background:transparent; border:none;"
        )
        layout.addWidget(value_lbl)

        desc = QLabel(description)
        desc.setWordWrap(True)
        desc.setFont(QFont("Segoe UI", 7))
        desc.setStyleSheet(
            f"color:{C.MUTED}; background:transparent; border:none;"
        )
        layout.addWidget(desc)


# ---------------------------------------------------------------------------
# ACTIVITY LOG
# ---------------------------------------------------------------------------

class ActivityLog(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setStyleSheet(
            """
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
            }
            QScrollBar::handle:vertical {
                background: #20507e;
                border-radius: 3px;
            }
        """
        )

        self.container = QWidget()
        self.container.setStyleSheet("background:transparent; border:none;")
        self.layout_ = QVBoxLayout(self.container)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(5)
        self.layout_.addStretch()

        self.setWidget(self.container)

    def add(self, message: str, kind: str = "SYS"):
        row = QWidget()
        row.setStyleSheet(
            f"""
            QWidget {{
                background: rgba(9, 22, 40, 0.86);
                border: 1px solid rgba(32,80,126,0.45);
                border-radius: 8px;
            }}
            """
        )

        lay = QHBoxLayout(row)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(8)

        colors = {
            "SYS": C.CYAN,
            "AI": C.VIOLET,
            "YOU": C.WHITE,
            "FILE": C.GREEN,
            "ERR": C.RED,
            "TASK": C.YELLOW,
        }
        icons = {
            "SYS": "◉",
            "AI": "✦",
            "YOU": "●",
            "FILE": "□",
            "ERR": "!",
            "TASK": "→",
        }

        icon = QLabel(icons.get(kind, "◉"))
        icon.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        icon.setStyleSheet(
            f"color:{colors.get(kind, C.CYAN)};"
            "background:transparent;border:none;"
        )
        lay.addWidget(icon)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)

        now = time.strftime("%H:%M:%S")
        top = QLabel(f"{now}    {kind}")
        top.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
        top.setStyleSheet(
            f"color:{colors.get(kind, C.CYAN)};"
            "background:transparent;border:none;"
        )
        text_col.addWidget(top)

        body = QLabel(message)
        body.setWordWrap(True)
        body.setFont(QFont("Segoe UI", 7))
        body.setStyleSheet(
            f"color:{C.TEXT2}; background:transparent; border:none;"
        )
        text_col.addWidget(body)

        lay.addLayout(text_col, 1)

        # Insert before stretch.
        self.layout_.insertWidget(
            max(0, self.layout_.count() - 1),
            row,
        )

        while self.layout_.count() - 1 > 30:
            item = self.layout_.itemAt(0)
            widget = item.widget() if item else None
            if widget:
                widget.deleteLater()
            self.layout_.removeItem(item)

        QTimer.singleShot(
            20,
            lambda: self._scroll_to_bottom(),
        )

    def _scroll_to_bottom(self):
        try:
            scrollbar = self.verticalScrollBar()
        except Exception:
            return
        if scrollbar is None:
            return
        try:
            scrollbar.setValue(scrollbar.maximum())
        except Exception:
            pass


# ---------------------------------------------------------------------------
# CONVERSATION
# ---------------------------------------------------------------------------

class ConversationPanel(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.setStyleSheet(
            """
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
            }
            QScrollBar::handle:vertical {
                background: #20507e;
                border-radius: 3px;
            }
        """
        )

        self.body = QWidget()
        self.body.setStyleSheet("background:transparent;border:none;")
        self.layout_ = QVBoxLayout(self.body)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(8)
        self.layout_.addStretch()
        self.setWidget(self.body)

    def _scroll_to_bottom(self):
        try:
            scrollbar = self.verticalScrollBar()
        except Exception:
            return
        if scrollbar is None:
            return
        try:
            scrollbar.setValue(scrollbar.maximum())
        except Exception:
            pass

    def add_message(self, speaker: str, text: str, accent: str):
        card = QWidget()
        card.setStyleSheet(
            f"""
            QWidget {{
                background: rgba(7, 18, 34, 0.88);
                border: 1px solid rgba(32,80,126,0.55);
                border-left: 2px solid {accent};
                border-radius: 9px;
            }}
            """
        )

        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        head = QHBoxLayout()
        who = QLabel(speaker.upper())
        who.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        who.setStyleSheet(
            f"color:{accent};background:transparent;border:none;"
        )
        head.addWidget(who)
        head.addStretch()

        clock = QLabel(time.strftime("%H:%M"))
        clock.setFont(QFont("Consolas", 6))
        clock.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        head.addWidget(clock)
        layout.addLayout(head)

        message_text = str(text)
        linked_text = []
        offset = 0
        for match in re.finditer(r"https?://[^\s<>\"']+", message_text):
            url = match.group(0)
            clean_url = url.rstrip(".,;:!?)]}")
            suffix = url[len(clean_url) :]
            linked_text.append(html.escape(message_text[offset : match.start()]))
            safe_url = html.escape(clean_url, quote=True)
            linked_text.append(
                f'<a href="{safe_url}" style="color:{C.CYAN}">'
                f"{html.escape(clean_url)}</a>{html.escape(suffix)}"
            )
            offset = match.end()
        linked_text.append(html.escape(message_text[offset:]))
        msg = QLabel()
        msg.setTextFormat(Qt.TextFormat.RichText)
        msg.setText("<br>".join(linked_text).replace("\n", "<br>"))
        msg.setOpenExternalLinks(True)
        msg.setWordWrap(True)
        msg.setFont(QFont("Segoe UI", 8))
        msg.setStyleSheet(
            f"color:{C.TEXT};background:transparent;border:none;"
        )
        layout.addWidget(msg)

        self.layout_.insertWidget(
            max(0, self.layout_.count() - 1),
            card,
        )

        QTimer.singleShot(
            20,
            lambda: self._scroll_to_bottom(),
        )


# ---------------------------------------------------------------------------
# FILE DROP
# ---------------------------------------------------------------------------

class FileDropZone(QFrame):
    file_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.setAcceptDrops(True)
        self.setMinimumHeight(120)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.file_path: str | None = None
        self.dragging = False
        self.hover = False

        self.setStyleSheet(
            f"""
            QFrame {{
                background: rgba(5, 17, 31, 0.92);
                border: 1px dashed {C.BORDER2};
                border-radius: 10px;
            }}
            QFrame:hover {{
                border: 1px dashed {C.CYAN};
                background: rgba(8, 27, 47, 0.95);
            }}
            """
        )

        self.label = QLabel(
            "↑\n\nDrop a file here\nor click to browse\n\n"
            "Images · PDF · Docs · Code · Audio · Video · Data"
        )
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setFont(QFont("Segoe UI", 8))
        self.label.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self.label)

    def mousePressEvent(self, a0):
        if getattr(a0, "button", lambda: None)() == Qt.MouseButton.LeftButton:
            self.browse()

    def dragEnterEvent(self, a0: QDragEnterEvent | None) -> None:
        if a0 is None:
            return
        mime_data = getattr(a0, "mimeData", lambda: None)()
        if mime_data is not None and mime_data.hasUrls():
            self.dragging = True
            try:
                a0.acceptProposedAction()
            except Exception:
                pass
            self.label.setText("↓\n\nRelease to load file")
            self.label.setStyleSheet(
                f"color:{C.CYAN};background:transparent;border:none;"
            )

    def dragLeaveEvent(self, a0: QDragLeaveEvent | None) -> None:
        del a0
        self.dragging = False
        self._reset_label()

    def dropEvent(self, a0: QDropEvent | None) -> None:
        if a0 is None:
            return
        self.dragging = False
        mime_data = getattr(a0, "mimeData", lambda: None)()
        urls = mime_data.urls() if mime_data is not None else []
        if urls:
            path = urls[0].toLocalFile()
            if Path(path).is_file():
                self.set_file(path)
        self._reset_label()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select a file for NALA",
            str(Path.home()),
            "All Files (*.*);;"
            "Images (*.png *.jpg *.jpeg *.gif *.webp *.bmp);;"
            "Documents (*.pdf *.docx *.txt *.md);;"
            "Data (*.csv *.xlsx *.json *.xml);;"
            "Code (*.py *.js *.ts *.html *.css *.java *.cpp *.go *.sql);;"
            "Audio (*.mp3 *.wav *.ogg *.m4a *.flac);;"
            "Video (*.mp4 *.avi *.mov *.mkv *.webm)",
        )
        if path:
            self.set_file(path)

    def set_file(self, path: str):
        self.file_path = path
        p = Path(path)
        size = _format_size(p.stat().st_size)

        self.label.setText(
            f"✓\n\n{p.name}\n{p.suffix.upper().lstrip('.') or 'FILE'} · {size}\n\n"
            "Click to replace"
        )
        self.label.setStyleSheet(
            f"color:{C.GREEN};background:transparent;border:none;"
        )
        self.file_selected.emit(path)

    def _reset_label(self):
        if self.file_path:
            return
        self.label.setText(
            "↑\n\nDrop a file here\nor click to browse\n\n"
            "Images · PDF · Docs · Code · Audio · Video · Data"
        )
        self.label.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )

    def current_file(self) -> str | None:
        return self.file_path

    def clear_file(self):
        self.file_path = None
        self._reset_label()


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 ** 2:
        return f"{size / 1024:.1f} KB"
    if size < 1024 ** 3:
        return f"{size / 1024 ** 2:.1f} MB"
    return f"{size / 1024 ** 3:.1f} GB"


# ---------------------------------------------------------------------------
# SETUP OVERLAY
# ---------------------------------------------------------------------------

class SetupOverlay(QFrame):
    done = pyqtSignal(object, str)

    def __init__(self, parent=None, existing_config: dict | None = None):
        super().__init__(parent)
        self.existing_config = existing_config or {}

        self.setStyleSheet(
            f"""
            QFrame {{
                background: rgba(3, 9, 18, 250);
                border: 1px solid {C.CYAN};
                border-radius: 18px;
            }}
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(7)

        title = QLabel("NALA INITIALISATION")
        title.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        title.setStyleSheet(
            f"color:{C.WHITE};background:transparent;border:none;"
        )
        layout.addWidget(title)

        sub = QLabel(
            "Connect your intelligence engine before first boot."
        )
        sub.setFont(QFont("Segoe UI", 8))
        sub.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )
        layout.addWidget(sub)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color:{C.BORDER};")
        layout.addWidget(line)

        self.key_inputs: dict[str, QLineEdit] = {}
        for provider, label, config_key in (
            ("gemini", "GEMINI API KEY · REQUIRED FOR VOICE", "gemini_api_key"),
            ("openai", "OPENAI API KEY · OPTIONAL", "openai_api_key"),
            ("anthropic", "ANTHROPIC API KEY · OPTIONAL", "anthropic_api_key"),
            ("openaq", "OPENAQ API KEY · OPTIONAL FOR AIR QUALITY", "openaq_api_key"),
            ("gnews", "GNEWS API KEY · OPTIONAL FOR NEWS", "gnews_api_key"),
            ("pyannote", "PYANNOTEAI KEY · CLOUD VOICE VERIFICATION", "pyannote_api_key"),
        ):
            key_label = QLabel(label)
            key_label.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            key_label.setStyleSheet(
                f"color:{C.TEXT2};background:transparent;border:none;"
            )
            layout.addWidget(key_label)

            key_input = QLineEdit()
            key_input.setEchoMode(QLineEdit.EchoMode.Password)
            key_input.setPlaceholderText("Paste API key")
            key_input.setText(str(self.existing_config.get(config_key, "")))
            key_input.setFixedHeight(32)
            key_input.setStyleSheet(
                f"""
                QLineEdit {{
                    background:#020913;
                    color:{C.WHITE};
                    border:1px solid {C.BORDER2};
                    border-radius:8px;
                    padding:0 10px;
                }}
                QLineEdit:focus {{
                    border:1px solid {C.CYAN};
                }}
                """
            )
            self.key_inputs[provider] = key_input
            layout.addWidget(key_input)

        provider_label = QLabel("TEXT AI PROVIDER")
        provider_label.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        provider_label.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )
        layout.addWidget(provider_label)

        self.provider_combo = QComboBox()
        for provider, label in (
            ("gemini", "Google Gemini"),
            ("openai", "OpenAI"),
            ("anthropic", "Anthropic Claude"),
        ):
            self.provider_combo.addItem(label, provider)
        selected_provider = str(
            self.existing_config.get("text_provider", "gemini")
        ).lower()
        selected_index = self.provider_combo.findData(selected_provider)
        self.provider_combo.setCurrentIndex(max(0, selected_index))
        self.provider_combo.setFixedHeight(36)
        self.provider_combo.setStyleSheet(
            f"""
            QComboBox {{
                background:#020913;
                color:{C.WHITE};
                border:1px solid {C.BORDER2};
                border-radius:8px;
                padding:0 10px;
            }}
            QComboBox QAbstractItemView {{
                background:#020913;
                color:{C.WHITE};
                selection-background-color:{C.BORDER2};
            }}
            """
        )
        layout.addWidget(self.provider_combo)

        os_label = QLabel(f"OPERATING SYSTEM  ·  {OS_NAME.upper()}")
        os_label.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        os_label.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        layout.addWidget(os_label)

        boot = QPushButton("INITIALISE NALA")
        boot.setFixedHeight(42)
        boot.setCursor(Qt.CursorShape.PointingHandCursor)
        boot.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        boot.setStyleSheet(
            f"""
            QPushButton {{
                background:{C.CYAN};
                color:#001019;
                border:none;
                border-radius:9px;
            }}
            QPushButton:hover {{
                background:#72e7ff;
            }}
            """
        )
        boot.clicked.connect(self._submit)
        layout.addWidget(boot)

    def _submit(self):
        keys = {
            provider: field.text().strip()
            for provider, field in self.key_inputs.items()
            if field.text().strip()
        }
        config_keys = {
            "gemini": "gemini_api_key",
            "openai": "openai_api_key",
            "anthropic": "anthropic_api_key",
            "openaq": "openaq_api_key",
            "gnews": "gnews_api_key",
            "pyannote": "pyannote_api_key",
        }
        for provider, key in keys.items():
            valid_key = (
                looks_like_real_api_key(key)
                if provider == "gemini"
                else len(key) >= 20 and not _is_placeholder_api_key(key)
            )
            if not valid_key:
                self.key_inputs[provider].setStyleSheet(
                    f"""
                    QLineEdit {{
                        background:#150812;
                        color:{C.WHITE};
                        border:1px solid {C.RED};
                        border-radius:8px;
                        padding:0 10px;
                    }}
                    """
                )
                return

        selected_provider = self.provider_combo.currentData()
        gemini_key = keys.get(
            "gemini",
            str(self.existing_config.get("gemini_api_key", "")).strip(),
        )
        gemini_key = (
            gemini_key
            or os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("GOOGLE_API_KEY", "").strip()
        )
        if not looks_like_real_api_key(gemini_key):
            self.key_inputs["gemini"].setStyleSheet(
                f"""
                QLineEdit {{
                    background:#150812;
                    color:{C.WHITE};
                    border:1px solid {C.RED};
                    border-radius:8px;
                    padding:0 10px;
                }}
                """
            )
            return

        selected_key = keys.get(
            selected_provider,
            str(self.existing_config.get(config_keys[selected_provider], "")).strip(),
        )
        if selected_provider == "gemini":
            selected_key = selected_key or os.getenv("GEMINI_API_KEY", "").strip() or os.getenv("GOOGLE_API_KEY", "").strip()
        elif selected_provider == "openai":
            selected_key = selected_key or os.getenv("OPENAI_API_KEY", "").strip()
        else:
            selected_key = selected_key or os.getenv("ANTHROPIC_API_KEY", "").strip()
        selected_key_valid = (
            looks_like_real_api_key(selected_key)
            if selected_provider == "gemini"
            else len(selected_key) >= 20 and not _is_placeholder_api_key(selected_key)
        )
        if not selected_key_valid:
            self.key_inputs[selected_provider].setStyleSheet(
                f"""
                QLineEdit {{
                    background:#150812;
                    color:{C.WHITE};
                    border:1px solid {C.RED};
                    border-radius:8px;
                    padding:0 10px;
                }}
                """
            )
            return

        keys["text_provider"] = selected_provider
        self.done.emit(keys, OS_NAME.lower())


# ---------------------------------------------------------------------------
# MAIN WINDOW
# ---------------------------------------------------------------------------

class SearchResultsView(QScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            f"QScrollArea {{ background:transparent; border:none; }}"
            f"QScrollBar:vertical {{ background:transparent; width:7px; }}"
            f"QScrollBar::handle:vertical {{ background:{C.BORDER2}; border-radius:3px; }}"
        )
        content = QWidget()
        content.setStyleSheet("background:transparent;border:none;")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(2, 2, 8, 2)
        self.content_layout.setSpacing(9)
        self.content_layout.addStretch()
        self.setWidget(content)


class SearchResultsWindow(QDialog):
    MAX_THUMBNAIL_BYTES = 10 * 1024 * 1024

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("NALA — Search Results")
        self.resize(980, 700)
        self.setMinimumSize(700, 480)
        self.setStyleSheet(f"QDialog {{ background:{C.BG}; color:{C.TEXT}; }}")

        self._network = QNetworkAccessManager(self)
        self._network.finished.connect(self._image_loaded)
        self._image_targets: dict[QNetworkReply, tuple[QLabel, int]] = {}
        self._results_generation = 0
        self._result_data: dict = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(3)
        title = QLabel("SEARCH RESULTS")
        title.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        title.setStyleSheet(f"color:{C.CYAN};background:transparent;border:none;")
        title_column.addWidget(title)
        self._query_label = QLabel("Waiting for search data")
        self._query_label.setWordWrap(True)
        self._query_label.setFont(QFont("Segoe UI", 9))
        self._query_label.setStyleSheet(f"color:{C.TEXT2};background:transparent;border:none;")
        title_column.addWidget(self._query_label)
        header.addLayout(title_column, 1)

        close_button = QPushButton("CLOSE")
        close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        close_button.setStyleSheet(
            f"QPushButton {{ color:{C.TEXT2}; background:{C.PANEL2}; "
            f"border:1px solid {C.BORDER}; border-radius:6px; padding:8px 12px; }}"
            f"QPushButton:hover {{ color:{C.CYAN}; border-color:{C.CYAN}; }}"
        )
        close_button.clicked.connect(self.hide)
        header.addWidget(close_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        self._tabs = QHBoxLayout()
        self._tabs.setSpacing(6)
        self._stack = QStackedWidget()
        self._tab_buttons: list[QPushButton] = []
        self._tab_names = ("WEB", "IMAGES", "VIDEOS")
        for index, name in enumerate(self._tab_names):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ color:{C.TEXT2}; background:{C.PANEL}; "
                f"border:1px solid {C.BORDER}; border-radius:6px; padding:8px 14px; }}"
                f"QPushButton:checked {{ color:{C.CYAN}; background:{C.PANEL3}; "
                f"border-color:{C.CYAN2}; }}"
            )
            button.clicked.connect(lambda _checked=False, i=index: self._select_tab(i))
            self._tabs.addWidget(button)
            self._tab_buttons.append(button)
            self._stack.addWidget(self._create_results_view())
        self._tabs.addStretch()
        layout.addLayout(self._tabs)
        layout.addWidget(self._stack, 1)
        self._select_tab(0)

    @staticmethod
    def _safe_url(value) -> QUrl | None:
        url = QUrl.fromUserInput(str(value or "").strip())
        return url if url.scheme().lower() in {"http", "https"} else None

    def _select_tab(self, index: int):
        self._stack.setCurrentIndex(index)
        for tab_index, button in enumerate(self._tab_buttons):
            button.setChecked(tab_index == index)

    def _create_results_view(self) -> QScrollArea:
        scroll = SearchResultsView()
        return scroll

    @staticmethod
    def _plain(value) -> str:
        if isinstance(value, str):
            return value.strip()
        return str(value or "").strip()

    def set_results(self, results: dict):
        self._results_generation += 1
        stale_replies = list(self._image_targets)
        self._image_targets.clear()
        for reply in stale_replies:
            try:
                reply.abort()
                reply.deleteLater()
            except RuntimeError:
                pass

        self._result_data = results if isinstance(results, dict) else {}
        self._query_label.setText(self._plain(self._result_data.get("query")) or "Search results")
        categories = (
            ("web", "WEB"),
            ("images", "IMAGES"),
            ("videos", "VIDEOS"),
        )
        for index, (key, label) in enumerate(categories):
            items = self._result_data.get(key, [])
            if not isinstance(items, list):
                items = []
            self._tab_buttons[index].setText(f"{label}  {len(items)}")
            scroll = self._stack.widget(index)
            if not isinstance(scroll, SearchResultsView):
                continue
            content_layout = scroll.content_layout
            while content_layout.count() > 1:
                item = content_layout.takeAt(0)
                if item is None:
                    break
                widget = item.widget()
                if widget:
                    widget.deleteLater()
            if not items:
                empty = QLabel(f"No {key} found for this search.")
                empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                empty.setMinimumHeight(180)
                empty.setStyleSheet(f"color:{C.MUTED};background:transparent;border:none;")
                content_layout.insertWidget(0, empty)
            else:
                for result in items:
                    if isinstance(result, dict):
                        content_layout.insertWidget( content_layout.count() - 1,
                            self._create_result_card(result, key)
                        )

    def _create_result_card(self, result: dict, category: str) -> QWidget:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:{C.PANEL}; border:1px solid {C.BORDER}; "
            "border-radius:8px; }}"
        )
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(12)

        if category in {"images", "videos"}:
            preview = QLabel("VIDEO PREVIEW" if category == "videos" else "IMAGE PREVIEW")
            preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
            preview.setFixedSize(190, 112)
            preview.setWordWrap(True)
            preview.setStyleSheet(
                f"color:{C.MUTED};background:{C.BG2};border:1px solid {C.BORDER};border-radius:5px;"
            )
            row.addWidget(preview, 0, Qt.AlignmentFlag.AlignTop)
            thumbnail = result.get("thumbnail") or result.get("image") or result.get("thumbnail_url")
            if thumbnail:
                self._load_thumbnail(thumbnail, preview)

        details = QVBoxLayout()
        details.setSpacing(5)
        title = QLabel(self._plain(result.get("title") or result.get("heading")) or "Untitled result")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        title.setStyleSheet(f"color:{C.WHITE};background:transparent;border:none;")
        details.addWidget(title)

        description = self._plain(
            result.get("snippet") or result.get("description") or result.get("body")
        )
        if description:
            snippet = QLabel(description)
            snippet.setWordWrap(True)
            snippet.setTextFormat(Qt.TextFormat.PlainText)
            snippet.setFont(QFont("Segoe UI", 8))
            snippet.setStyleSheet(f"color:{C.TEXT2};background:transparent;border:none;")
            details.addWidget(snippet)

        metadata = []
        for key in ("source", "publisher", "duration", "published", "date"):
            value = self._plain(result.get(key))
            if value:
                metadata.append(value)
        if metadata:
            meta = QLabel("  ·  ".join(metadata))
            meta.setWordWrap(True)
            meta.setFont(QFont("Consolas", 7))
            meta.setStyleSheet(f"color:{C.CYAN2};background:transparent;border:none;")
            details.addWidget(meta)

        raw_data = QLabel(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        raw_data.setWordWrap(True)
        raw_data.setTextFormat(Qt.TextFormat.PlainText)
        raw_data.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        raw_data.setStyleSheet(
            f"color:{C.MUTED};background:{C.BG2};border:1px solid {C.BORDER};"
            "border-radius:5px;padding:7px;"
        )
        raw_data.setVisible(False)
        details.addWidget(raw_data)

        actions = QHBoxLayout()
        open_button = QPushButton("OPEN SOURCE  ↗")
        open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        open_button.setStyleSheet(
            f"QPushButton {{ color:{C.CYAN}; background:{C.BG2}; border:1px solid {C.BORDER2}; "
            "border-radius:5px; padding:6px 9px; }}"
            f"QPushButton:hover {{ background:{C.PANEL3}; border-color:{C.CYAN}; }}"
        )
        source_url = self._safe_url(result.get("url") or result.get("href"))
        if source_url:
            open_button.clicked.connect(lambda _checked=False, u=source_url: QDesktopServices.openUrl(u))
        else:
            open_button.setEnabled(False)
        actions.addWidget(open_button)

        details_button = QPushButton("ALL DATA  +")
        details_button.setCheckable(True)
        details_button.setCursor(Qt.CursorShape.PointingHandCursor)
        details_button.setStyleSheet(
            f"QPushButton {{ color:{C.TEXT2}; background:transparent; "
            f"border:1px solid {C.BORDER}; border-radius:5px; padding:6px 9px; }}"
            f"QPushButton:checked {{ color:{C.CYAN}; border-color:{C.CYAN2}; }}"
        )
        details_button.toggled.connect(raw_data.setVisible)
        details_button.toggled.connect(
            lambda checked: details_button.setText("ALL DATA  −" if checked else "ALL DATA  +")
        )
        actions.addWidget(details_button)

        if category == "videos":
            play_button = QPushButton("PLAY VIDEO  ▶")
            play_button.setCursor(Qt.CursorShape.PointingHandCursor)
            play_button.setStyleSheet(
                f"QPushButton {{ color:{C.BG}; background:{C.CYAN}; border:none; "
                "border-radius:5px; padding:6px 9px; }}"
                "QPushButton:hover { background:#75e8ff; }"
            )
            video_url = self._safe_url(result.get("content") or result.get("embed_url"))
            if video_url:
                play_button.clicked.connect(
                    lambda _checked=False, data=dict(result), stream=video_url: self._play_video(data, stream)
                )
            elif source_url:
                play_button.clicked.connect(lambda _checked=False, u=source_url: QDesktopServices.openUrl(u))
            else:
                play_button.setEnabled(False)
            actions.addWidget(play_button)
        actions.addStretch()
        details.addLayout(actions)
        row.addLayout(details, 1)
        return card

    def _load_thumbnail(self, value, target: QLabel):
        url = self._safe_url(value)
        if url is None:
            target.setText("PREVIEW UNAVAILABLE")
            return
        target.setText("LOADING PREVIEW")
        reply = self._network.get(QNetworkRequest(url))
        if reply is None:
            target.setText("PREVIEW UNAVAILABLE")
            return
        self._image_targets[reply] = (target, self._results_generation)
        reply.downloadProgress.connect(
            lambda received, _total, request=reply: self._stop_oversized_thumbnail(request, received)
        )

    def _stop_oversized_thumbnail(self, reply: QNetworkReply, received: int):
        if received > self.MAX_THUMBNAIL_BYTES:
            reply.setProperty("nala_oversized_thumbnail", True)
            reply.abort()

    def _image_loaded(self, reply: QNetworkReply):
        target_entry = self._image_targets.pop(reply, None)
        if target_entry is not None:
            target, generation = target_entry
            if generation == self._results_generation:
                try:
                    if reply.property("nala_oversized_thumbnail"):
                        target.setText("PREVIEW TOO LARGE")
                        reply.deleteLater()
                        return
                    payload = reply.readAll().data()
                    if (
                        reply.error() == QNetworkReply.NetworkError.NoError
                        and len(payload) <= self.MAX_THUMBNAIL_BYTES
                    ):
                        pixmap = QPixmap()
                        if pixmap.loadFromData(payload):
                            target.setText("")
                            target.setPixmap(
                                pixmap.scaled(
                                    target.size(),
                                    Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation,
                                )
                            )
                        else:
                            target.setText("PREVIEW UNAVAILABLE")
                    else:
                        target.setText("PREVIEW UNAVAILABLE")
                except RuntimeError:
                    pass
        reply.deleteLater()

    def _play_video(self, result: dict, stream: QUrl):
        source = self._safe_url(result.get("url") or result.get("href"))
        dialog = QDialog(self)
        dialog.setWindowTitle(self._plain(result.get("title")) or "Video preview")
        dialog.resize(820, 520)
        layout = QVBoxLayout(dialog)
        status = QLabel("")
        if QMediaPlayer is not None and QAudioOutput is not None and QVideoWidget is not None:
            video = QVideoWidget(dialog)
            layout.addWidget(video, 1)
            player = QMediaPlayer(dialog)
            audio = QAudioOutput(dialog)
            player.setAudioOutput(audio)
            player.setVideoOutput(video)
            player.setSource(stream)
            player.play()
            player.errorOccurred.connect(
                lambda *_args: status.setText("This source cannot be played here. Open the source page instead.")
            )
        else:
            status = QLabel("In-app video playback is unavailable. Open the source page to watch.")
            status.setWordWrap(True)
            status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status.setStyleSheet(f"color:{C.TEXT2};background:{C.PANEL};padding:24px;")
            layout.addWidget(status, 1)

        actions = QHBoxLayout()
        if source:
            open_button = QPushButton("OPEN SOURCE IN BROWSER  ↗")
            open_button.clicked.connect(lambda _checked=False: QDesktopServices.openUrl(source))
            actions.addWidget(open_button)
        close_button = QPushButton("CLOSE")
        close_button.clicked.connect(dialog.close)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        if QMediaPlayer is not None and QAudioOutput is not None and QVideoWidget is not None:
            status.setStyleSheet(f"color:{C.TEXT2};")
            layout.addWidget(status)
        dialog.exec()


class MainWindow(QMainWindow):
    _log_sig = pyqtSignal(str, str)
    _state_sig = pyqtSignal(str)
    _search_results_sig = pyqtSignal(object)
    _answer_sig = pyqtSignal(str, object)
    _sources_sig = pyqtSignal(str)
    _voice_profile_sig = pyqtSignal(bool, bool, str)
    _setup_requested = pyqtSignal()

    def __init__(self, face_path: str = "face.png"):
        super().__init__()

        self.config_dir = Path(CONFIG_DIR)
        self.api_file = Path(API_FILE)

        self.setWindowTitle("NALA — Personal Intelligence Interface")
        self.setMinimumSize(MIN_W, MIN_H)
        self.resize(DEFAULT_W, DEFAULT_H)

        self.on_text_command: Callable[[str], None] | None = None
        self.on_voice_enroll: Callable[[], None] | None = None
        self.on_voice_clear: Callable[[], None] | None = None
        self._muted = False
        self._current_file: str | None = None
        self._motion_profile = "cinematic"
        self._mode = "ASSIST"
        self._search_results_window: SearchResultsWindow | None = None

        self._search_results_sig.connect(self._show_search_results)
        self._answer_sig.connect(self._show_answer)
        self._sources_sig.connect(self._show_sources)
        self._voice_profile_sig.connect(self._show_voice_profile_status)
        self._setup_requested.connect(self._show_setup)
        self._setup_ui(face_path)
        self._connect_timers()
        self.hud = self.core

        self._overlay: SetupOverlay | None = None
        self._ready = self._check_config()

        if not self._ready:
            QTimer.singleShot(250, self._show_setup)
        else:
            self._set_state("LISTENING")
            self._log("NALA core ready.", "SYS")

        # Keyboard shortcuts
        QShortcut(QKeySequence("F4"), self).activated.connect(
            self._toggle_mute
        )
        QShortcut(QKeySequence("F11"), self).activated.connect(
            self._toggle_fullscreen
        )
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(
            self._focus_command
        )
        QShortcut(QKeySequence("Escape"), self).activated.connect(
            self._clear_command
        )

    # ------------------------------------------------------------------
    # UI BUILD
    # ------------------------------------------------------------------

    def _setup_ui(self, face_path: str):
        central = QWidget()
        central.setStyleSheet(
            f"""
            QWidget#root {{
                background:
                    qlineargradient(
                        x1:0,y1:0,x2:1,y2:1,
                        stop:0 {C.BG},
                        stop:0.5 {C.BG2},
                        stop:1 #071426
                    );
            }}
            """
        )
        central.setObjectName("root")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._left_panel = self._build_left_panel()
        body.addWidget(self._left_panel, 0)

        center = self._build_center_panel(face_path)
        body.addWidget(center, 1)

        self._right_panel = self._build_right_panel()
        body.addWidget(self._right_panel, 0)

        root.addLayout(body, 1)
        root.addWidget(self._build_footer())

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setFixedHeight(78)
        header.setStyleSheet(
            f"""
            QWidget {{
                background:rgba(3,9,19,0.98);
                border-bottom:1px solid rgba(53,217,255,0.18);
            }}
            """
        )

        layout = QHBoxLayout(header)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(14)

        # NALA brand
        brand_wrap = QWidget()
        brand_wrap.setStyleSheet("background:transparent;border:none;")
        brand = QVBoxLayout(brand_wrap)
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(0)

        logo = QLabel("◉  NALA")
        logo.setFont(QFont("Segoe UI", 17, QFont.Weight.Bold))
        logo.setStyleSheet(
            f"color:{C.WHITE};background:transparent;border:none;"
        )
        brand.addWidget(logo)

        caption = QLabel("YOUR AI PARTNER")
        caption.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
        caption.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        brand.addWidget(caption)

        layout.addWidget(brand_wrap)

        # Online badge
        online = QLabel("●  NALA ONLINE")
        online.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        online.setStyleSheet(
            f"""
            color:{C.GREEN};
            background:rgba(39,239,145,0.08);
            border:1px solid rgba(39,239,145,0.28);
            border-radius:9px;
            padding:9px 13px;
            """
        )
        layout.addWidget(online)

        # Module status
        module_wrap = QWidget()
        module_wrap.setStyleSheet("background:transparent;border:none;")
        modules = QHBoxLayout(module_wrap)
        modules.setContentsMargins(8, 0, 8, 0)
        modules.setSpacing(18)

        for title, value, color in (
            ("VOICE ENGINE", "READY", C.CYAN),
            ("AUTOMATION", "READY", C.GREEN),
            ("NEURAL CORE", "ACTIVE", C.VIOLET),
        ):
            item = QVBoxLayout()
            item.setSpacing(0)

            a = QLabel(title)
            a.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
            a.setStyleSheet(
                f"color:{C.MUTED};background:transparent;border:none;"
            )
            item.addWidget(a)

            b = QLabel(value)
            b.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            b.setStyleSheet(
                f"color:{color};background:transparent;border:none;"
            )
            item.addWidget(b)

            modules.addLayout(item)

        layout.addWidget(module_wrap)
        layout.addStretch()

        # Clock
        clock = QVBoxLayout()
        clock.setSpacing(0)

        self._clock_lbl = QLabel()
        self._clock_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._clock_lbl.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        self._clock_lbl.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        clock.addWidget(self._clock_lbl)

        self._date_lbl = QLabel()
        self._date_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._date_lbl.setFont(QFont("Segoe UI", 7))
        self._date_lbl.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        clock.addWidget(self._date_lbl)

        layout.addLayout(clock)

        focus = QPushButton("⌗  FOCUS MODE")
        focus.setFixedHeight(38)
        focus.setCursor(Qt.CursorShape.PointingHandCursor)
        focus.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        focus.setStyleSheet(
            f"""
            QPushButton {{
                background:rgba(8,20,38,0.8);
                color:{C.TEXT};
                border:1px solid {C.BORDER2};
                border-radius:8px;
                padding:0 14px;
            }}
            QPushButton:hover {{
                color:{C.CYAN};
                border:1px solid {C.CYAN};
                background:rgba(20,60,90,0.35);
            }}
            """
        )
        focus.clicked.connect(self._toggle_focus)
        layout.addWidget(focus)

        try:
            provider_config = json.loads(self.api_file.read_text(encoding="utf-8"))
            provider_name = str(provider_config.get("text_provider", "gemini")).upper()
        except (OSError, json.JSONDecodeError, AttributeError):
            provider_name = "GEMINI"
        self._provider_btn = QPushButton(f"AI: {provider_name}")
        self._provider_btn.setFixedHeight(38)
        self._provider_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._provider_btn.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        self._provider_btn.setStyleSheet(
            f"""
            QPushButton {{
                background:rgba(8,20,38,0.8);
                color:{C.TEXT};
                border:1px solid {C.BORDER2};
                border-radius:8px;
                padding:0 12px;
            }}
            QPushButton:hover {{
                color:{C.CYAN};
                border:1px solid {C.CYAN};
                background:rgba(20,60,90,0.35);
            }}
            """
        )
        self._provider_btn.clicked.connect(self._show_setup)
        layout.addWidget(self._provider_btn)

        return header

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(255)
        panel.setStyleSheet(
            f"""
            QWidget {{
                background:rgba(4,12,24,0.97);
                border-right:1px solid rgba(53,217,255,0.12);
            }}
            """
        )

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 12, 14)
        layout.setSpacing(8)

        layout.addWidget(SectionTitle("SYSTEM MONITOR"))

        self._cpu = MetricCard("CPU", C.CYAN)
        self._mem = MetricCard("MEMORY", C.VIOLET)
        self._net = MetricCard("NETWORK", C.GREEN)
        self._gpu = MetricCard("GPU", C.BLUE)
        self._temp = MetricCard("TEMPERATURE", C.RED)

        for widget in (
            self._cpu,
            self._mem,
            self._net,
            self._gpu,
            self._temp,
        ):
            layout.addWidget(widget)

        # System information
        info = QWidget()
        info.setStyleSheet(card_style(C.PANEL, C.BORDER, 10))
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(12, 9, 12, 9)
        info_layout.setSpacing(5)

        self._uptime = QLabel("UPTIME     --:--:--")
        self._processes = QLabel("PROCESSES  --")
        self._disk = QLabel("DISK       --")
        self._battery = QLabel("BATTERY    --")

        for i, label in enumerate(
            (self._uptime, self._processes, self._disk, self._battery)
        ):
            label.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
            label.setStyleSheet(
                f"color:{[C.GREEN,C.TEXT2,C.YELLOW,C.GREEN][i]};"
                "background:transparent;border:none;"
            )
            info_layout.addWidget(label)

        layout.addWidget(info)

        layout.addSpacing(3)
        layout.addWidget(SectionTitle("QUICK ACTIONS"))

        self._quick_button(
            layout, "OPEN APP", "⌘", lambda: self._quick("Open application")
        )
        self._quick_button(
            layout, "SYSTEM SCAN", "⌁", lambda: self._quick("Run a system scan")
        )
        self._quick_button(
            layout, "FILE SEARCH", "□", lambda: self._quick("Search files")
        )
        self._quick_button(
            layout, "WEB SEARCH", "◎", lambda: self._quick("Search the web")
        )
        self._quick_button(
            layout, "AUTOMATE", "→", lambda: self._quick("Start automation")
        )
        self._quick_button(
            layout, "TERMINAL", ">_", lambda: self._quick("Open terminal")
        )

        layout.addStretch()

        # Core badges
        for text, color in (
            ("●  AI CORE ACTIVE", C.GREEN),
            ("●  SECURITY CLEARED", C.CYAN),
            ("●  PROTOCOL NALA", C.VIOLET),
        ):
            badge = QLabel(text)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            badge.setStyleSheet(
                f"""
                color:{color};
                background:rgba(9,22,40,0.8);
                border:1px solid rgba(53,217,255,0.15);
                border-radius:8px;
                padding:7px;
                """
            )
            layout.addWidget(badge)

        return panel

    def _quick_button(
        self,
        layout: QVBoxLayout,
        text: str,
        icon: str,
        callback,
    ):
        btn = QPushButton(f"{icon}   {text}")
        btn.setFixedHeight(34)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
        btn.setStyleSheet(
            f"""
            QPushButton {{
                text-align:left;
                padding-left:10px;
                background:rgba(8,23,42,0.82);
                color:{C.TEXT2};
                border:1px solid {C.BORDER};
                border-radius:7px;
            }}
            QPushButton:hover {{
                color:{C.CYAN};
                border:1px solid {C.BORDER2};
                background:rgba(13,37,63,0.95);
            }}
            """
        )
        btn.clicked.connect(callback)
        layout.addWidget(btn)

    def _build_center_panel(self, face_path: str) -> QWidget:
        del face_path  # Core is rendered natively; no image dependency.

        panel = QWidget()
        panel.setStyleSheet("background:transparent;border:none;")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # Command center header
        top = QWidget()
        top.setStyleSheet(card_style(C.PANEL, C.BORDER, 11))
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(14, 9, 14, 9)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)

        title = QLabel("NALA COMMAND CENTER")
        title.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        title.setStyleSheet(
            f"color:{C.WHITE};background:transparent;border:none;"
        )
        title_col.addWidget(title)

        sub = QLabel("Talk. Command. Automate.")
        sub.setFont(QFont("Segoe UI", 7))
        sub.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        title_col.addWidget(sub)

        top_layout.addLayout(title_col)
        top_layout.addStretch()

        signal = QLabel("◌  ◌  ◌  ◌")
        signal.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
        signal.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        top_layout.addWidget(signal)

        layout.addWidget(top)

        # Hero
        hero = QWidget()
        hero.setStyleSheet(
            f"""
            QWidget {{
                background:
                    qlineargradient(
                        x1:0,y1:0,x2:1,y2:1,
                        stop:0 rgba(5,17,32,0.97),
                        stop:0.5 rgba(4,12,25,0.99),
                        stop:1 rgba(5,20,35,0.97)
                    );
                border:1px solid rgba(53,217,255,0.22);
                border-radius:16px;
            }}
            """
        )

        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(12, 12, 12, 12)
        hero_layout.setSpacing(10)

        # Left status
        status = QWidget()
        status.setFixedWidth(175)
        status.setStyleSheet(card_style(C.PANEL2, C.BORDER, 10))
        s_layout = QVBoxLayout(status)
        s_layout.setContentsMargins(12, 10, 12, 10)
        s_layout.setSpacing(8)

        st = QLabel("NALA STATUS")
        st.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        st.setStyleSheet(
            f"color:{C.TEXT};background:transparent;border:none;"
        )
        s_layout.addWidget(st)

        for name, value, color in (
            ("Core System", "ACTIVE", C.GREEN),
            ("Voice Engine", "READY", C.CYAN),
            ("Context Memory", "SYNCED", C.VIOLET),
            ("Automation", "READY", C.GREEN),
            ("Security", "SECURE", C.GREEN),
        ):
            row = QHBoxLayout()
            a = QLabel(name)
            a.setFont(QFont("Segoe UI", 6))
            a.setStyleSheet(
                f"color:{C.TEXT2};background:transparent;border:none;"
            )
            row.addWidget(a)
            row.addStretch()

            b = QLabel(value)
            b.setFont(QFont("Consolas", 6, QFont.Weight.Bold))
            b.setStyleSheet(
                f"color:{color};background:transparent;border:none;"
            )
            row.addWidget(b)

            s_layout.addLayout(row)

        s_layout.addStretch()

        mode_label = QLabel("CURRENT MODE")
        mode_label.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
        mode_label.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        s_layout.addWidget(mode_label)

        self._mode_value = QLabel("ASSIST")
        self._mode_value.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        self._mode_value.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        s_layout.addWidget(self._mode_value)

        hero_layout.addWidget(status)

        # Core
        core_wrap = QWidget()
        core_wrap.setStyleSheet(card_style("#020a15", C.BORDER, 14))
        core_layout = QVBoxLayout(core_wrap)
        core_layout.setContentsMargins(5, 5, 5, 5)

        self.core = NalaCore()
        core_layout.addWidget(self.core, 1)

        hero_layout.addWidget(core_wrap, 1)

        # Current task
        task = QWidget()
        task.setFixedWidth(175)
        task.setStyleSheet(card_style(C.PANEL2, C.BORDER, 10))
        task_layout = QVBoxLayout(task)
        task_layout.setContentsMargins(12, 10, 12, 10)
        task_layout.setSpacing(7)

        task_title = QLabel("CURRENT TASK")
        task_title.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        task_title.setStyleSheet(
            f"color:{C.TEXT};background:transparent;border:none;"
        )
        task_layout.addWidget(task_title)

        self._task_state = QLabel("NO ACTIVE TASK")
        self._task_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._task_state.setWordWrap(True)
        self._task_state.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        self._task_state.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        task_layout.addWidget(self._task_state)

        self._task_detail = QLabel(
            "NALA is standing by.\n\nReady for your next command."
        )
        self._task_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._task_detail.setWordWrap(True)
        self._task_detail.setFont(QFont("Segoe UI", 7))
        self._task_detail.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )
        task_layout.addWidget(self._task_detail)

        task_layout.addStretch()

        self._task_progress = QLabel("○  STANDBY")
        self._task_progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._task_progress.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
        self._task_progress.setStyleSheet(
            f"color:{C.GREEN};background:transparent;border:none;"
        )
        task_layout.addWidget(self._task_progress)

        hero_layout.addWidget(task)

        layout.addWidget(hero, 1)

        # Conversation
        conv_header = QWidget()
        conv_header.setStyleSheet("background:transparent;border:none;")
        ch = QHBoxLayout(conv_header)
        ch.setContentsMargins(2, 0, 2, 0)

        self._conversation_tab = QLabel("CONVERSATION")
        self._conversation_tab.setFont(
            QFont("Segoe UI", 7, QFont.Weight.Bold)
        )
        self._conversation_tab.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        ch.addWidget(self._conversation_tab)

        hist = QLabel("COMMAND HISTORY")
        hist.setFont(QFont("Segoe UI", 7))
        hist.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        ch.addWidget(hist)

        ch.addStretch()
        self._voice_enroll_btn = QPushButton("ENROLL MY VOICE")
        self._voice_enroll_btn.setToolTip(
            "Enroll a voice profile using pyannoteAI. Voice turns are uploaded for "
            "verification before NALA receives them; charges may apply."
        )
        self._voice_enroll_btn.clicked.connect(self._request_voice_enrollment)
        self._voice_enroll_btn.setStyleSheet(
            f"color:{C.CYAN};background:rgba(7,18,34,0.88);"
            f"border:1px solid {C.BORDER2};border-radius:6px;padding:4px 8px;"
        )
        ch.addWidget(self._voice_enroll_btn)
        self._voice_clear_btn = QPushButton("CLEAR")
        self._voice_clear_btn.setToolTip("Remove the locally saved voice profile.")
        self._voice_clear_btn.clicked.connect(self._request_voice_clear)
        self._voice_clear_btn.setStyleSheet(
            f"color:{C.RED};background:transparent;border:1px solid {C.BORDER2};"
            "border-radius:6px;padding:4px 8px;"
        )
        self._voice_clear_btn.hide()
        ch.addWidget(self._voice_clear_btn)
        layout.addWidget(conv_header)

        self._conversation = ConversationPanel()
        self._conversation.setMinimumHeight(125)
        self._conversation.setMaximumHeight(180)
        layout.addWidget(self._conversation)

        # Command input
        command = QWidget()
        command.setStyleSheet(
            f"""
            QWidget {{
                background:rgba(4,13,25,0.96);
                border:1px solid {C.BORDER2};
                border-radius:12px;
            }}
            """
        )

        command_layout = QHBoxLayout(command)
        command_layout.setContentsMargins(8, 8, 8, 8)
        command_layout.setSpacing(7)

        self._input = QLineEdit()
        self._input.setPlaceholderText(
            "Type a command or question..."
        )
        self._input.setFont(QFont("Segoe UI", 9))
        self._input.setFixedHeight(42)
        self._input.setStyleSheet(
            f"""
            QLineEdit {{
                background:transparent;
                color:{C.WHITE};
                border:none;
                padding:0 9px;
            }}
            """
        )
        self._input.returnPressed.connect(self._send)
        command_layout.addWidget(self._input, 1)

        send = QPushButton("➤")
        send.setFixedSize(46, 42)
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        send.setFont(QFont("Segoe UI", 15, QFont.Weight.Bold))
        send.setStyleSheet(
            f"""
            QPushButton {{
                background:{C.CYAN};
                color:#001018;
                border:none;
                border-radius:9px;
            }}
            QPushButton:hover {{
                background:#75e8ff;
            }}
            """
        )
        send.clicked.connect(self._send)
        command_layout.addWidget(send)

        layout.addWidget(command)

        # Mic row
        mic_row = QHBoxLayout()
        mic_row.setSpacing(8)

        self._mic_button = QPushButton("🔊  MICROPHONE READY")
        self._mic_button.setFixedHeight(34)
        self._mic_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mic_button.setFont(
            QFont("Segoe UI", 7, QFont.Weight.Bold)
        )
        self._mic_button.clicked.connect(self._toggle_mute)
        self._mute_btn = self._mic_button
        self._style_mic_button()
        mic_row.addWidget(self._mic_button, 0)

        self._mic_hint = QLabel(
            "Voice channel standing by · Press F4 to mute"
        )
        self._mic_hint.setFont(QFont("Segoe UI", 7))
        self._mic_hint.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        mic_row.addWidget(self._mic_hint)
        mic_row.addStretch()

        layout.addLayout(mic_row)

        return panel

    def _build_right_panel(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(315)
        panel.setStyleSheet(
            f"""
            QWidget {{
                background:rgba(4,12,24,0.97);
                border-left:1px solid rgba(53,217,255,0.12);
            }}
            """
        )

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 14, 14, 14)
        layout.setSpacing(8)

        layout.addWidget(
            SectionTitle("ACTIVITY LOG", "View all")
        )

        self._activity = ActivityLog()
        self._activity.setMinimumHeight(300)
        layout.addWidget(self._activity, 1)

        layout.addWidget(SectionTitle("FILE UPLOAD"))

        self._drop = FileDropZone()
        self._drop.file_selected.connect(self._on_file_selected)
        layout.addWidget(self._drop)

        self._file_hint = QLabel(
            "No file loaded — drop or click above to upload"
        )
        self._file_hint.setWordWrap(True)
        self._file_hint.setFont(QFont("Segoe UI", 7))
        self._file_hint.setStyleSheet(
            f"color:{C.TEXT2};background:transparent;border:none;"
        )
        layout.addWidget(self._file_hint)

        # System status
        layout.addWidget(SectionTitle("SYSTEM STATUS"))

        sys_card = QWidget()
        sys_card.setStyleSheet(card_style(C.PANEL, C.BORDER, 10))
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(10, 8, 10, 8)
        sys_layout.setSpacing(7)

        self._right_cpu = QLabel()
        self._right_mem = QLabel()
        self._right_net = QLabel()
        self._right_disk = QLabel()
        self._right_battery = QLabel()

        for label in (
            self._right_cpu,
            self._right_mem,
            self._right_net,
            self._right_disk,
            self._right_battery,
        ):
            label.setFont(QFont("Consolas", 7))
            label.setStyleSheet(
                f"color:{C.TEXT2};background:transparent;border:none;"
            )
            sys_layout.addWidget(label)

        layout.addWidget(sys_card)

        # Intelligence module
        layout.addWidget(SectionTitle("NALA INTELLIGENCE"))

        intelligence = QWidget()
        intelligence.setStyleSheet(card_style(C.PANEL, C.BORDER, 10))
        il = QVBoxLayout(intelligence)
        il.setContentsMargins(10, 9, 10, 9)
        il.setSpacing(6)

        self._intelligence = {}
        for title, value, color in (
            ("REASONING", "READY", C.CYAN),
            ("CONTEXT", "SYNCED", C.VIOLET),
            ("AUTOMATION", "READY", C.GREEN),
            ("VOICE", "READY", C.CYAN),
            ("SYSTEM", "MONITORING", C.YELLOW),
        ):
            row = QHBoxLayout()

            a = QLabel(title)
            a.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
            a.setStyleSheet(
                f"color:{C.TEXT2};background:transparent;border:none;"
            )
            row.addWidget(a)

            row.addStretch()

            b = QLabel(value)
            b.setFont(QFont("Consolas", 6, QFont.Weight.Bold))
            b.setStyleSheet(
                f"color:{color};background:transparent;border:none;"
            )
            row.addWidget(b)

            il.addLayout(row)
            self._intelligence[title] = b

        layout.addWidget(intelligence)

        # Modes
        layout.addWidget(SectionTitle("NALA MODE"))

        modes = QHBoxLayout()
        modes.setSpacing(4)

        for mode in (
            "ASSIST",
            "FOCUS",
            "AUTOMATE",
            "MONITOR",
            "DEV",
        ):
            btn = QPushButton(mode)
            btn.setFixedHeight(30)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFont(QFont("Segoe UI", 6, QFont.Weight.Bold))
            btn.clicked.connect(
                lambda checked=False, m=mode: self._set_mode(m)
            )
            btn.setStyleSheet(self._mode_button_style(mode == "ASSIST"))
            modes.addWidget(btn)
            setattr(self, f"_mode_btn_{mode}", btn)

        layout.addLayout(modes)

        return panel

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        footer.setFixedHeight(30)
        footer.setStyleSheet(
            f"""
            QWidget {{
                background:rgba(2,7,15,0.99);
                border-top:1px solid rgba(53,217,255,0.13);
            }}
            """
        )

        layout = QHBoxLayout(footer)
        layout.setContentsMargins(14, 0, 14, 0)

        left = QLabel(
            "F4  MUTE    ·    F11  FULLSCREEN    ·    CTRL+K  COMMAND"
        )
        left.setFont(QFont("Consolas", 6))
        left.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        layout.addWidget(left)

        layout.addStretch()

        center = QLabel(
            '"Not just an assistant. A partner in intelligence."'
        )
        center.setFont(QFont("Segoe UI", 7))
        center.setStyleSheet(
            f"color:{C.CYAN};background:transparent;border:none;"
        )
        layout.addWidget(center)

        layout.addStretch()

        right = QLabel("NALA  ·  PERSONAL INTELLIGENCE")
        right.setFont(QFont("Consolas", 6))
        right.setStyleSheet(
            f"color:{C.MUTED};background:transparent;border:none;"
        )
        layout.addWidget(right)

        return footer

    # ------------------------------------------------------------------
    # TIMERS
    # ------------------------------------------------------------------

    def _connect_timers(self):
        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick_clock)
        self._clock_timer.start(1000)
        self._tick_clock()

        self._metrics_timer = QTimer(self)
        self._metrics_timer.timeout.connect(self._update_metrics)
        self._metrics_timer.start(1500)
        self._update_metrics()

    def _tick_clock(self):
        self._clock_lbl.setText(time.strftime("%H:%M:%S"))
        self._date_lbl.setText(time.strftime("%a  %d %b %Y"))

    def _update_metrics(self):
        s = _metrics.snapshot()

        self._cpu.set_value(s["cpu"], f"{s['cpu']:.0f}%")
        self._mem.set_value(s["mem"], f"{s['mem']:.0f}%")

        net = s["net"]
        if net < 1:
            net_text = f"{net * 1024:.0f} KB/s"
        else:
            net_text = f"{net:.1f} MB/s"
        self._net.set_value(min(100, net * 12), net_text)

        if s["gpu"] >= 0:
            self._gpu.set_value(s["gpu"], f"{s['gpu']:.0f}%")
        else:
            self._gpu.set_value(0, "N/A")

        if s["temp"] >= 0:
            self._temp.set_value(
                min(100, s["temp"]),
                f"{s['temp']:.0f}°C",
            )
        else:
            self._temp.set_value(0, "N/A")

        if psutil is None:
            self._uptime.setText("UPTIME     --:--:--")
            self._processes.setText("PROCESSES  --")
        else:
            try:
                elapsed = max(0, time.time() - psutil.boot_time())
                h = int(elapsed // 3600)
                m = int((elapsed % 3600) // 60)
                sec = int(elapsed % 60)
                self._uptime.setText(
                    f"UPTIME     {h:02d}:{m:02d}:{sec:02d}"
                )
            except Exception:
                self._uptime.setText("UPTIME     --:--:--")

            try:
                self._processes.setText(
                    f"PROCESSES  {len(psutil.pids())}"
                )
            except Exception:
                self._processes.setText("PROCESSES  --")

        self._disk.setText(f"DISK       {s['disk']:.0f}%")

        if s["battery"] >= 0:
            self._battery.setText(
                f"BATTERY    {s['battery']:.0f}%"
            )
        else:
            self._battery.setText("BATTERY    N/A")

        # Right-side status
        self._right_cpu.setText(
            f"◉  CPU Usage       {s['cpu']:>5.1f}%"
        )
        self._right_mem.setText(
            f"◉  Memory Usage    {s['mem']:>5.1f}%"
        )
        self._right_net.setText(
            f"◉  Network         {net_text:>9}"
        )
        self._right_disk.setText(
            f"◉  Disk Usage      {s['disk']:>5.1f}%"
        )
        battery_text = (
            f"{s['battery']:.0f}%"
            if s["battery"] >= 0
            else "N/A"
        )
        self._right_battery.setText(
            f"◉  Battery         {battery_text:>6}"
        )

    # ------------------------------------------------------------------
    # INTERACTION
    # ------------------------------------------------------------------

    def _send(self):
        text = self._input.text().strip()
        if not text:
            return

        self._input.clear()

        self._conversation.add_message(
            "You",
            text,
            C.WHITE,
        )
        self._activity.add(text, "YOU")

        self._task_state.setText("PROCESSING")
        self._task_detail.setText(
            "NALA is working on your command."
        )
        self._task_progress.setText("→  EXECUTING")
        self._set_state("PROCESSING")

        if self.on_text_command:
            threading.Thread(
                target=self._safe_callback,
                args=(text,),
                daemon=True,
            ).start()
        else:
            QTimer.singleShot(
                500,
                lambda: self._demo_response(text),
            )

    def _safe_callback(self, text: str):
        try:
            if self.on_text_command:
                self.on_text_command(text)
        except Exception as exc:
            self._log(
                f"Command callback error: {exc}",
                "ERR",
            )
            QTimer.singleShot(
                0,
                lambda: self._finish_task("Command callback failed."),
            )

    def _demo_response(self, text: str):
        self._conversation.add_message(
            "NALA",
            f"Command received: {text}\n"
            "Connect your existing assistant callback to execute it.",
            C.CYAN,
        )
        self._activity.add(
            "Command received and routed.",
            "AI",
        )
        self._finish_task("Command complete.")

    def _finish_task(self, detail: str):
        self._task_state.setText("READY")
        self._task_detail.setText(detail)
        self._task_progress.setText("✓  STANDBY")
        self._set_state("LISTENING")

    def _quick(self, command: str):
        self._input.setText(command)
        self._send()

    def _focus_command(self):
        self._input.setFocus()
        self._input.selectAll()

    def _clear_command(self):
        self._input.clear()

    def _toggle_mute(self):
        self._muted = not self._muted
        self.core.muted = self._muted
        self.hud = getattr(self, "hud", self.core)
        self.hud.muted = self._muted
        self.hud.state = "MUTED" if self._muted else "LISTENING"
        self._style_mic_button()

        if self._muted:
            self._set_state("MUTED")
            self._log("Microphone muted.", "SYS")
            self._mic_hint.setText(
                "Voice channel disabled · Press F4 to restore"
            )
        else:
            self._set_state("LISTENING")
            self._log("Microphone active.", "SYS")
            self._mic_hint.setText(
                "Voice channel standing by · Press F4 to mute"
            )

    def _style_mic_button(self):
        if self._muted:
            self._mic_button.setText("🔇  MICROPHONE MUTED")
            self._mic_button.setStyleSheet(
                f"""
                QPushButton {{
                    background:rgba(50,10,20,0.85);
                    color:{C.RED};
                    border:1px solid rgba(255,93,127,0.45);
                    border-radius:8px;
                    padding:0 13px;
                }}
                QPushButton:hover {{
                    background:rgba(75,12,27,0.95);
                }}
                """
            )
        else:
            self._mic_button.setText("🔊  MICROPHONE READY")
            self._mic_button.setStyleSheet(
                f"""
                QPushButton {{
                    background:rgba(8,36,27,0.85);
                    color:{C.GREEN};
                    border:1px solid rgba(39,239,145,0.38);
                    border-radius:8px;
                    padding:0 13px;
                }}
                QPushButton:hover {{
                    background:rgba(12,55,38,0.95);
                }}
                """
            )

    def _set_state(self, state: str):
        if not hasattr(self, "core") or self.core is None:
            return
        try:
            self.core.state = state
            self.core.speaking = state == "SPEAKING"
            self.core.muted = self._muted
            self.hud = getattr(self, "hud", self.core)
            self.hud.state = state
            self.hud.muted = self._muted
            self.core.update()
        except Exception:
            pass

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self._log("Fullscreen mode disabled.", "SYS")
        else:
            self.showFullScreen()
            self._log("Focus/fullscreen mode enabled.", "SYS")

    def _toggle_focus(self):
        if getattr(self, "_focus_active", False):
            self._left_panel.show()
            self._right_panel.show()
            self._focus_active = False
            self._log("Focus mode disabled.", "SYS")
        else:
            self._left_panel.hide()
            self._right_panel.hide()
            self._focus_active = True
            self._log("Focus mode enabled.", "SYS")

    def _set_mode(self, mode: str):
        self._mode = mode
        self._mode_value.setText(mode)

        for name in (
            "ASSIST",
            "FOCUS",
            "AUTOMATE",
            "MONITOR",
            "DEV",
        ):
            btn = getattr(self, f"_mode_btn_{name}", None)
            if btn:
                btn.setStyleSheet(
                    self._mode_button_style(name == mode)
                )

        if mode == "FOCUS":
            self._set_state("LISTENING")
        elif mode == "MONITOR":
            self._set_state("PROCESSING")
        else:
            self._set_state("LISTENING")

        self._log(f"NALA mode changed to {mode}.", "SYS")

    def _mode_button_style(self, active: bool) -> str:
        if active:
            return f"""
                QPushButton {{
                    background:{C.CYAN};
                    color:#001018;
                    border:none;
                    border-radius:6px;
                    padding:0 4px;
                }}
            """
        return f"""
            QPushButton {{
                background:rgba(8,22,39,0.8);
                color:{C.TEXT2};
                border:1px solid {C.BORDER};
                border-radius:6px;
                padding:0 4px;
            }}
            QPushButton:hover {{
                color:{C.CYAN};
                border:1px solid {C.BORDER2};
            }}
        """

    # ------------------------------------------------------------------
    # FILES / LOGGING
    # ------------------------------------------------------------------

    def _on_file_selected(self, path: str):
        self._current_file = path
        p = Path(path)

        try:
            size = _format_size(p.stat().st_size)
        except Exception:
            size = "unknown size"

        self._file_hint.setText(
            f"✓  {p.name} · {size}\n"
            "Tell NALA what you want to do with it."
        )
        self._activity.add(
            f"{p.name} ({size}) loaded.",
            "FILE",
        )

        if self.on_text_command:
            message = (
                f"[FILE_UPLOADED] path={path} | "
                f"name={p.name} | "
                f"type={p.suffix.lstrip('.')} | "
                f"size={size} | "
                f"The file '{p.name}' has been uploaded. "
                "Ask the user what they want NALA to do with it."
            )
            threading.Thread(
                target=self._safe_callback,
                args=(message,),
                daemon=True,
            ).start()
        else:
            self._conversation.add_message(
                "NALA",
                f"I can see {p.name} ({size}). "
                "Tell me what you'd like me to do with it.",
                C.GREEN,
            )

    def _log(self, message: str, kind: str = "SYS"):
        self._activity.add(message, kind)

    def display_search_results(self, results: dict):
        self._search_results_sig.emit(results)

    def display_answer(self, text: str, on_displayed=None):
        self._answer_sig.emit(text, on_displayed)

    def display_sources(self, text: str):
        self._sources_sig.emit(text)

    def set_voice_profile_status(self, active: bool, busy: bool, message: str):
        self._voice_profile_sig.emit(active, busy, message)

    def _request_voice_enrollment(self):
        if callable(self.on_voice_enroll):
            self.on_voice_enroll()
        else:
            self._show_voice_profile_status(
                False,
                False,
                "Voice enrollment is unavailable until NALA finishes starting.",
            )

    def _request_voice_clear(self):
        if callable(self.on_voice_clear):
            self.on_voice_clear()

    def _show_voice_profile_status(self, active: bool, busy: bool, message: str):
        self._voice_enroll_btn.setEnabled(not busy)
        self._voice_enroll_btn.setText(
            "RECORDING / VERIFYING..."
            if busy
            else ("RE-ENROLL VOICE" if active else "ENROLL MY VOICE")
        )
        self._voice_clear_btn.setVisible(active and not busy)
        self._conversation.add_message("VOICE PROFILE", message, C.GREEN)

    def _show_answer(self, text: str, on_displayed=None):
        self._conversation.add_message("NALA", text, C.CYAN)
        if callable(on_displayed):
            QTimer.singleShot(0, on_displayed)

    def _show_sources(self, text: str):
        self._conversation.add_message("SOURCES", text, C.GREEN)

    def _show_search_results(self, results: dict):
        if self._search_results_window is None:
            self._search_results_window = SearchResultsWindow(self)
        self._search_results_window.set_results(results)
        self._search_results_window.show()
        self._search_results_window.raise_()
        self._search_results_window.activateWindow()

    # ------------------------------------------------------------------
    # CONFIG
    # ------------------------------------------------------------------

    def _check_config(self) -> bool:
        try:
            api_path = getattr(self, "api_file", API_FILE)
            if not Path(api_path).exists():
                return False

            data = json.loads(Path(api_path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return False

            gemini_key = str(data.get("gemini_api_key", "")).strip()
            gemini_key = gemini_key or os.getenv("GEMINI_API_KEY", "").strip()
            gemini_key = gemini_key or os.getenv("GOOGLE_API_KEY", "").strip()
            if not looks_like_real_api_key(gemini_key):
                return False

            provider = str(data.get("text_provider", "gemini")).strip().lower()
            provider_config_keys = {
                "gemini": "gemini_api_key",
                "openai": "openai_api_key",
                "anthropic": "anthropic_api_key",
            }
            provider_env_keys = {
                "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
                "openai": ("OPENAI_API_KEY",),
                "anthropic": ("ANTHROPIC_API_KEY",),
            }
            if provider not in provider_config_keys:
                return False
            provider_key = str(data.get(provider_config_keys[provider], "")).strip()
            if not provider_key:
                provider_key = next(
                    (
                        os.getenv(name, "").strip()
                        for name in provider_env_keys[provider]
                        if os.getenv(name, "").strip()
                    ),
                    "",
                )
            return len(provider_key) >= 20 and not _is_placeholder_api_key(provider_key)
        except Exception:
            return False

    def _show_setup(self):
        if self._overlay is not None and self._overlay.isVisible():
            self._overlay.raise_()
            return

        central = self.centralWidget()
        if central is None:
            return

        try:
            config = json.loads(Path(self.api_file).read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                config = {}
        except (OSError, json.JSONDecodeError):
            config = {}

        self._overlay = SetupOverlay(central, config)
        w, h = 520, min(610, max(430, central.height() - 16))
        self._overlay.setGeometry(
            (central.width() - w) // 2,
            (central.height() - h) // 2,
            w,
            h,
        )
        self._overlay.done.connect(self._on_setup_done)
        self._overlay.show()
        self._overlay.raise_()

    def request_api_key_update(self):
        self._setup_requested.emit()

    def _on_setup_done(self, keys: dict | str, os_name: str):
        config_dir = Path(CONFIG_DIR)
        config_dir.mkdir(parents=True, exist_ok=True)

        api_file = config_dir / "api_keys.json"
        try:
            data = json.loads(api_file.read_text(encoding="utf-8")) if api_file.exists() else {}
            if not isinstance(data, dict):
                data = {}
        except json.JSONDecodeError:
            data = {}

        provider_keys = {
            "gemini": "gemini_api_key",
            "openai": "openai_api_key",
            "anthropic": "anthropic_api_key",
            "openaq": "openaq_api_key",
            "gnews": "gnews_api_key",
        }
        optional_keys = {"pyannote": "pyannote_api_key"}
        if isinstance(keys, str):
            keys = {"gemini": keys}
        for provider, config_key in provider_keys.items():
            value = keys.get(provider, "")
            if isinstance(value, str) and value.strip():
                data[config_key] = value.strip()
        pyannote_key = keys.get("pyannote", "")
        if isinstance(pyannote_key, str) and pyannote_key.strip():
            data[optional_keys["pyannote"]] = pyannote_key.strip()
        provider = keys.get("text_provider", "gemini")
        if provider not in provider_keys:
            raise ValueError(f"Unsupported text provider: {provider}")
        data["text_provider"] = provider
        data["os_system"] = os_name

        api_file.write_text(
            json.dumps(data, indent=4),
            encoding="utf-8",
        )

        globals()["CONFIG_DIR"] = config_dir
        globals()["API_FILE"] = api_file
        self.config_dir = config_dir
        self.api_file = api_file
        self._ready = True
        self._provider_btn.setText(f"AI: {provider.upper()}")

        if self._overlay:
            self._overlay.hide()
            self._overlay.deleteLater()
            self._overlay = None

        self._set_state("LISTENING")
        self._log(
            f"Initialised successfully. OS={os_name.upper()}.",
            "SYS",
        )

    def resizeEvent(self, a0):
        super().resizeEvent(a0)

        if self._overlay and self._overlay.isVisible():
            central = self.centralWidget()
            if central:
                w, h = 520, min(610, max(430, central.height() - 16))
                self._overlay.setGeometry(
                    (central.width() - w) // 2,
                    (central.height() - h) // 2,
                    w,
                    h,
                )

    # ------------------------------------------------------------------
    # PUBLIC API COMPATIBILITY
    # ------------------------------------------------------------------

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool):
        value = bool(value)
        if value != self._muted:
            self._toggle_mute()

    @property
    def current_file(self) -> str | None:
        return self._current_file

    def wait_for_api_key(self):
        while not self._ready:
            time.sleep(0.1)

    def start_speaking(self):
        self._set_state("SPEAKING")

    def stop_speaking(self):
        if not self._muted:
            self._set_state("LISTENING")

    def write_log(self, text: str):
        self._log(text, "SYS")

    def set_state(self, state: str):
        self._set_state(state)

    def withdraw(self):
        self.hide()

    def update_idletasks(self):
        QApplication.processEvents()

    def destroy(self, destroyWindow=True, destroySubWindows=True):
        try:
            self._ready = False
            overlay = getattr(self, "_overlay", None)
            if overlay is not None:
                try:
                    overlay.hide()
                except Exception:
                    pass
                try:
                    overlay.deleteLater()
                except Exception:
                    pass
                self._overlay = None
            self.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# COMPATIBILITY WRAPPER
# ---------------------------------------------------------------------------

class _RootShim:
    def __init__(self, app: QApplication):
        self._app = app

    def mainloop(self):
        self._app.exec()

    def protocol(self, *_args, **_kwargs):
        pass

    def after(self, *_args, **_kwargs):
        return None

    def quit(self):
        self._app.quit()


class NALAUi:
    """
    Public wrapper kept compatible with the previous project.
    """

    def __init__(self, face_path: str = "face.png", size=None):
        del size

        self._app = cast(
            QApplication,
            QApplication.instance() or QApplication(sys.argv),
        )

        try:
            self._app.setStyle("Fusion")
        except Exception:
            pass

        self._win = MainWindow(face_path)
        self._win.show()
        self.root = _RootShim(self._app)

    @property
    def muted(self) -> bool:
        return self._win.muted

    @muted.setter
    def muted(self, value: bool):
        self._win.muted = value

    @property
    def current_file(self) -> str | None:
        return self._win.current_file

    @property
    def on_text_command(self):
        return self._win.on_text_command

    @on_text_command.setter
    def on_text_command(self, callback):
        self._win.on_text_command = callback

    @property
    def on_voice_enroll(self) -> Callable[[], None] | None:
        return self._win.on_voice_enroll

    @on_voice_enroll.setter
    def on_voice_enroll(self, callback: Callable[[], None] | None):
        self._win.on_voice_enroll = callback

    @property
    def on_voice_clear(self) -> Callable[[], None] | None:
        return self._win.on_voice_clear

    @on_voice_clear.setter
    def on_voice_clear(self, callback: Callable[[], None] | None):
        self._win.on_voice_clear = callback

    def set_state(self, state: str):
        self._win.set_state(state)

    def write_log(self, text: str):
        self._win.write_log(text)

    def display_search_results(self, results: dict):
        self._win.display_search_results(results)

    def display_answer(self, text: str, on_displayed=None):
        self._win.display_answer(text, on_displayed)

    def display_sources(self, text: str):
        self._win.display_sources(text)

    def set_voice_profile_status(self, active: bool, busy: bool, message: str):
        self._win.set_voice_profile_status(active, busy, message)

    def wait_for_api_key(self):
        self._win.wait_for_api_key()

    def request_api_key_update(self):
        self._win.request_api_key_update()

    def start_speaking(self):
        self._win.start_speaking()

    def stop_speaking(self):
        self._win.stop_speaking()

    def withdraw(self):
        self._win.withdraw()

    def update_idletasks(self):
        self._win.update_idletasks()

    def destroy(self):
        self._win.destroy()

    def _apply_responsive_scale(self):
        self._win.adjustSize()
        self._win.updateGeometry()
        QApplication.processEvents()

    def _get_animation_interval(self):
        return 60

    def toggle_assistant(self):
        self._apply_responsive_scale()

    def toggle_console(self):
        self._apply_responsive_scale()

    def toggle_quick_commands(self):
        self._apply_responsive_scale()

    def set_motion_profile(self, profile: str):
        self._win._motion_profile = profile
        return profile


class NALAUiAlias(NALAUi):
    pass


class HudCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;border:none;")


class LogWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;border:none;")


class MetricBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:transparent;border:none;")


# ---------------------------------------------------------------------------
# STANDALONE TEST / PREVIEW
# ---------------------------------------------------------------------------

def main():
    app = cast(QApplication, QApplication.instance() or QApplication(sys.argv))
    app.setStyle("Fusion")

    ui = NALAUi()
    ui.write_log("NALA interface launched.")
    ui.set_state("LISTENING")

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
