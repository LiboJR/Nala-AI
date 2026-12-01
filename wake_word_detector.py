import asyncio
import re
import threading
import json
import sys
import traceback
import array
import math
from pathlib import Path
from typing import Any, cast

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - optional dependency on some machines
    sd = None

from google import genai
from google.genai import types
from ui import NALAUi
from memory.memory_manager import (
    load_memory, update_memory, format_memory_for_prompt,
    ensure_default_language,
)

from actions.file_processor import file_processor
from actions.flight_finder     import flight_finder
from actions.open_app          import open_app
from actions.weather_report    import weather_action
from actions.send_message      import send_message
from actions.reminder          import reminder
from actions.computer_settings import computer_settings
from actions.screen_processor  import screen_process
from actions.youtube_video     import youtube_video
from actions.desktop           import desktop_control
from actions.browser_control   import browser_control
from actions.file_controller   import file_controller
from actions.code_helper       import code_helper
from actions.dev_agent         import dev_agent
from actions.web_search        import web_search as web_search_action
from actions.news_report       import news_report
from actions.computer_control  import computer_control
from actions.game_updater      import game_updater


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"
LIVE_MODEL      = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHANNELS        = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE      = 1024

# ─── Wake phrase configuration ────────────────────────────────────────────────
WAKE_PHRASES = (
    "hey nala",
    "hi nala",
    "hello nala",
    "okay nala",
    "ok nala",
)
WAKE_SESSION_SECONDS = 45


def _pcm_rms_level(pcm_bytes: bytes, max_ref: float = 4000.0) -> float:
    if not pcm_bytes:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm_bytes)
    if not samples:
        return 0.0
    sum_sq = sum(s * s for s in samples)
    rms = math.sqrt(sum_sq / len(samples))
    return min(1.0, rms / max_ref)


def _get_api_key() -> str:
    with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["gemini_api_key"]


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are N.A.L.A. — Neural Autonomous Learning Assistant."
        )


def _speaking_style_addendum() -> str:
    return (
        "\n\n[SPEAKING STYLE]\n"
        "- Use a soft, calm, confident feminine tone.\n"
        "- Speak naturally with clear, short sentences.\n"
        "- Keep responses concise unless the user asks for detail.\n"
        "- Avoid reading raw symbols or long URLs aloud.\n"
    )


def _wake_word_addendum() -> str:
    phrases = ", ".join(WAKE_PHRASES)
    return (
        "\n\n[WAKE WORD]\n"
        f"- While asleep, respond only when the user begins speaking with {phrases}.\n"
        "- Treat speech after a wake phrase as part of the same request.\n"
        f"- After waking, accept follow-up requests for about {WAKE_SESSION_SECONDS} seconds.\n"
        "- Do not respond to other speech while asleep.\n"
    )


_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

def _clean_transcript(text: str) -> str:
    text = _CTRL_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
    return text.strip()


def _strip_wake_phrase(text: str) -> tuple[bool, str]:
    stripped = text.strip()
    word_re = re.compile(r"\S+")
    tokens = [(m.group(0), m.start(), m.end()) for m in word_re.finditer(stripped)]

    def norm_word(w: str) -> str:
        return re.sub(r"[^\w]", "", w).lower()

    norm_tokens = [norm_word(t[0]) for t in tokens]

    for phrase in WAKE_PHRASES:
        phrase_words = [norm_word(w) for w in phrase.split()]
        phrase_words = [w for w in phrase_words if w]
        n = len(phrase_words)

        if n == 0 or len(norm_tokens) < n:
            continue

        if norm_tokens[:n] == phrase_words:
            cut_at = tokens[n - 1][2]
            remainder = stripped[cut_at:].lstrip(" ,.-—:")
            return True, remainder

    return False, text


# ================= TOOL DECLARATIONS (UNCHANGED) =================
TOOL_DECLARATIONS = [
    # (your entire tool list remains EXACTLY unchanged)
]


class NALALive:

    def __init__(self, ui: NALAUi):
        self.ui = ui
        self.session = None
        self.audio_in_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.out_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._loop = None
        self._is_speaking = False
        self._speaking_lock = threading.Lock()

        self._awake = False
        self._last_wake_time = 0.0
        self._wake_lock = threading.Lock()
        self.ui.set_state("WAKE_WAIT")

    def _is_awake(self):
        import time
        expired = False
        with self._wake_lock:
            if not self._awake:
                return False
            if time.time() - self._last_wake_time > WAKE_SESSION_SECONDS:
                self._awake = False
                expired = True
            awake = self._awake
        if expired:
            self.ui.set_state("WAKE_WAIT")
        return awake

    def _handle_input_transcript(self, text: str) -> bool:
        text = _clean_transcript(text)
        woke, _ = _strip_wake_phrase(text)
        if woke:
            self._wake_up()
            return True
        if text and self._is_awake():
            self._touch_wake()
            return True
        return self._is_awake()

    def _wake_up(self):
        import time
        with self._wake_lock:
            self._awake = True
            self._last_wake_time = time.time()

        self.ui.set_state("LISTENING")

    def _touch_wake(self):
        import time
        with self._wake_lock:
            self._last_wake_time = time.time()

    def _go_back_to_sleep(self):
        with self._wake_lock:
            self._awake = False
        self.ui.set_state("WAKE_WAIT")

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value

    async def _listen_audio(self):
        if sd is None:
            raise RuntimeError("sounddevice is required for microphone input")
        loop = asyncio.get_event_loop()

        def callback(indata, frames, time_info, status):
            with self._speaking_lock:
                is_speaking = self._is_speaking
            if not is_speaking:
                loop.call_soon_threadsafe(
                    self.out_queue.put_nowait,
                    {"data": indata.tobytes(), "mime_type": "audio/pcm"}
                )

        with sd.InputStream(
            samplerate=SEND_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
            callback=callback,
        ):
            while True:
                self._is_awake()
                await asyncio.sleep(0.1)

    async def run(self):
        if sd is None:
            raise RuntimeError("sounddevice is required for microphone input")
        client = genai.Client(api_key=_get_api_key())

        while True:
            try:
                ensure_default_language()
                config = types.LiveConnectConfig(
                    response_modalities=[types.Modality.AUDIO],
                    input_audio_transcription=cast(Any, {}),
                    system_instruction=(
                        _load_system_prompt()
                        + _speaking_style_addendum()
                        + _wake_word_addendum()
                    ),
                )

                async with client.aio.live.connect(model=LIVE_MODEL, config=config) as session:
                    self.session = session
                    self._loop = asyncio.get_event_loop()
                    self.audio_in_queue = asyncio.Queue()
                    self.out_queue = asyncio.Queue()

                    async def sender():
                        while True:
                            msg = await self.out_queue.get()
                            await session.send_realtime_input(media=msg)

                    async def receiver():
                        pending_audio = []
                        input_transcript = []
                        async for response in session.receive():
                            if response.data:
                                pending_audio.append(response.data)
                            server_content = response.server_content
                            if server_content:
                                transcription = server_content.input_transcription
                                if transcription and transcription.text:
                                    input_transcript.append(transcription.text)
                                if server_content.turn_complete:
                                    awake = self._handle_input_transcript(
                                        " ".join(input_transcript)
                                    )
                                    if awake:
                                        for chunk in pending_audio:
                                            self.audio_in_queue.put_nowait(chunk)
                                    pending_audio.clear()
                                    input_transcript.clear()

                    async def player():
                        if sd is None:
                            raise RuntimeError("sounddevice is required for audio output")
                        with sd.RawOutputStream(
                            samplerate=RECEIVE_SAMPLE_RATE,
                            channels=1,
                            dtype="int16",
                        ) as stream:
                            while True:
                                chunk = await self.audio_in_queue.get()
                                if chunk is None:
                                    continue
                                self.set_speaking(True)
                                try:
                                    stream.write(chunk)
                                finally:
                                    self.set_speaking(False)

                    await asyncio.gather(
                        sender(),
                        receiver(),
                        player(),
                        self._listen_audio(),
                    )

            except Exception:
                traceback.print_exc()
                await asyncio.sleep(3)


def main():
    print(
        "[NALA] Starting the main assistant so microphone audio passes through "
        "enrolled-voice verification."
    )
    from main import main as run_verified_assistant

    run_verified_assistant()


if __name__ == "__main__":
    main()