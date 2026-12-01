"""
E.D.I.T.H. — Central Configuration
Following the Mark-XXXIX pattern: one settings module, no scattered constants.
"""

import os
from pathlib import Path

# --- Identity ---------------------------------------------------------------
ASSISTANT_NAME = "E.D.I.T.H."
WAKE_WORDS = ["edith", "hey edith"]

# --- Paths --------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
MEMORY_DB_PATH = DATA_DIR / "edith_memory.db"
ENROLLED_FACES_DIR = DATA_DIR / "enrolled_faces"
ENROLLED_FACES_DIR.mkdir(exist_ok=True)
LOG_PATH = DATA_DIR / "activity.log"

# --- API Keys -----------------------------------------------------------
# Set these as real environment variables. Never hardcode keys in source.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

# Correct current model names (per your N.A.L.A. learnings — 2.0-flash is deprecated)
GEMINI_LIVE_MODEL = "gemini-2.5-flash-native-audio-preview-09-2025"
GEMINI_TEXT_MODEL = "gemini-2.5-flash"

# --- Audio ----------------------------------------------------------------
SAMPLE_RATE_IN = 16000     # Gemini Live expects 16kHz mono PCM in
SAMPLE_RATE_OUT = 24000    # Gemini Live streams 24kHz PCM out
CHANNELS = 1
AUDIO_QUEUE_MAXSIZE = 50   # drop-oldest cap — prevents websocket keepalive cascade
TTS_VOICE = "en-US-GuyNeural"   # edge-tts voice; swap to taste

# --- HUD Theme (matches Mark-XXXIX HUD palette) -----------------------------
COLOR_BG = "#01060d"
COLOR_ACCENT = "#00d8ff"
COLOR_ACCENT_DIM = "#046a80"
COLOR_TEXT = "#d6faff"
COLOR_ALERT = "#ff3860"
FONT_FAMILY = "Orbitron"       # falls back to Consolas/Segoe UI if not installed
TICK_MS = 40                    # single master tick loop, 25fps

# --- Security / Rules (hard constraints, not suggestions) -------------------
# Facial recognition: only ever matches against faces the user explicitly
# enrolled. It never attempts identification against any outside database.
FACE_RECOGNITION_ENROLLED_ONLY = True

# Satellite / imagery module (future expansion): public sources only,
# no military targeting, no surveillance of private individuals or residences.
SATELLITE_PUBLIC_SOURCES_ONLY = True
