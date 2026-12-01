import asyncio
import importlib
import os
import re
import socket
import threading
import queue
import json
import sys
import traceback
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast

import webrtcvad

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - optional dependency on some machines
    sd = None

from google import genai
from google.genai import types
from google.genai.errors import APIError
from ui import NALAUi
from memory.memory_manager import (
    load_memory, update_memory, format_memory_for_prompt,
    append_interaction, format_interactions_for_prompt,
    record_task_adaptation, format_task_adaptation_for_prompt,
    ensure_default_language,
)

from actions.file_processor import file_processor
from actions.gemini_auth import (
    is_authentication_error,
    looks_like_real_api_key,
    wait_for_replacement_api_key,
)
from actions.voice_identity import (
    VoiceIdentityError,
    clear_voiceprint,
    create_voiceprint,
    get_api_key as get_voice_identity_api_key,
    load_voiceprint,
    matches_enrolled_voice,
    save_voiceprint,
)
from actions.flight_finder     import flight_finder
from actions.open_app          import open_app
from actions.weather_report    import weather_action
from actions.send_message      import send_message
from actions.reminder          import reminder
from actions.computer_settings import computer_settings
from actions.screen_processor  import screen_process, warmup_session
from actions.youtube_video     import youtube_video
from actions.desktop           import desktop_control
from actions.browser_control   import browser_control
from actions.file_controller   import file_controller
from actions.code_helper       import code_helper
from actions.dev_agent         import dev_agent
from actions.web_search        import web_search as web_search_action
from actions.web_search        import multimedia_search_results
from actions.research          import research as research_action
from actions.research          import summarize_findings as summarize_research_findings
from actions.news_report       import news_report
from actions.dove_market_intelligence import dove_market_intelligence
from actions.computer_control  import computer_control

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from financial_advisor_agent import financial_advisor_agent
from actions.game_updater      import game_updater
from actions.money_maker       import (
    build_online_income_plan,
    generate_autonomous_money_workflow,
    generate_income_workflow,
)
from speech_queue import SerialSpeechQueue
from bot_health import BotHealthMonitor
from speech_style import polish_for_speech


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


BASE_DIR        = get_base_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
PROMPT_PATH     = BASE_DIR / "core" / "prompt.txt"
LIVE_MODEL          = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000
RECEIVE_SAMPLE_RATE = 24000
# Smaller chunks and tighter poll intervals reduce end-to-end audio latency.
CHUNK_SIZE          = 160
LISTEN_POLL_INTERVAL = 0.0015
PLAYBACK_POLL_TIMEOUT = 0.0025
NEWS_MONITOR_INTERVAL_SECONDS = 60 * 60

PERFORMANCE_PROFILES: dict[str, dict[str, float | int]] = {
    "normal": {
        "listen_poll_interval": 0.005,
        "playback_poll_timeout": 0.008,
        "reconnect_delay": 0.45,
        "audio_queue_maxsize": 96,
        "out_queue_maxsize": 24,
        "task_concurrency": 4,
    },
    "turbo": {
        "listen_poll_interval": 0.0015,
        "playback_poll_timeout": 0.0025,
        "reconnect_delay": 0.16,
        "audio_queue_maxsize": 112,
        "out_queue_maxsize": 24,
        "task_concurrency": 8,
    },
    "lightspeed": {
        "listen_poll_interval": LISTEN_POLL_INTERVAL,
        "playback_poll_timeout": PLAYBACK_POLL_TIMEOUT,
        "reconnect_delay": 0.06,
        "audio_queue_maxsize": 112,
        "out_queue_maxsize": 24,
        "task_concurrency": 8,
    },
    "adaptive": {
        "listen_poll_interval": 0.0025,
        "playback_poll_timeout": 0.004,
        "reconnect_delay": 0.20,
        "audio_queue_maxsize": 112,
        "out_queue_maxsize": 24,
        "task_concurrency": 6,
    },
}

DEFAULT_PERFORMANCE_MODE = "lightspeed"
DEFAULT_VOICE_MIMIC_ENABLED = True
DEFAULT_VOICE_MIMIC_INTENSITY = 65
DEFAULT_FULL_CONTROL_MODE = True
SOUNDDEVICE_AVAILABLE = sd is not None
class ReconnectRequested(RuntimeError):
    """Raised when the runtime wants to reconnect gracefully instead of crashing the loop."""


# Dedicated pool for blocking tool calls (browser/computer/file control etc).
# A larger pool keeps desktop automation responsive when multiple commands fire quickly.
TOOL_EXECUTOR = ThreadPoolExecutor(max_workers=32, thread_name_prefix="nala-tool")

AGENT_PREWARM_MODULES = (
    "actions.dev_agent",
    "actions.code_helper",
    "agent.planner",
    "agent.executor",
    "agent.error_handler",
)


def _looks_like_real_api_key(value: Any) -> bool:
    return looks_like_real_api_key(value)


def _get_api_key(*, silent: bool = False) -> str:
    try:
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except FileNotFoundError:
        data = {}
    except (OSError, json.JSONDecodeError, UnicodeError) as exc:
        if not silent:
            print(f"[ERROR] Failed to read API config file: {exc}")
        data = {}

    if isinstance(data, dict):
        key = data.get("gemini_api_key", "")
        if _looks_like_real_api_key(key):
            return key.strip()
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env_key = os.getenv(env_name, "")
        if _looks_like_real_api_key(env_key):
            return env_key.strip()
    return ""


def _load_runtime_config() -> dict[str, Any]:
    try:
        with open(API_CONFIG_PATH, "r", encoding="utf-8") as f:
            return dict(json.load(f) or {})
    except FileNotFoundError:
        # Config file doesn't exist yet, return empty config
        return {}
    except Exception as exc:
        print(f"[WARNING] Failed to load runtime config: {exc}")
        return {}


def _save_runtime_config(updates: dict[str, Any]) -> None:
    data = _load_runtime_config()
    data.update(updates)
    with open(API_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)


def _get_performance_mode() -> str:
    mode = str(_load_runtime_config().get("performance_mode", DEFAULT_PERFORMANCE_MODE)).strip().lower()
    if mode not in PERFORMANCE_PROFILES:
        return DEFAULT_PERFORMANCE_MODE
    return mode


def _get_voice_mimic_config() -> tuple[bool, int]:
    cfg = _load_runtime_config()
    enabled = bool(cfg.get("voice_mimic_enabled", DEFAULT_VOICE_MIMIC_ENABLED))
    try:
        intensity = int(cfg.get("voice_mimic_intensity", DEFAULT_VOICE_MIMIC_INTENSITY))
    except Exception:
        intensity = DEFAULT_VOICE_MIMIC_INTENSITY
    intensity = max(0, min(100, intensity))
    return enabled, intensity


def _get_full_control_mode() -> bool:
    cfg = _load_runtime_config()
    return bool(cfg.get("full_control_mode", DEFAULT_FULL_CONTROL_MODE))


def _is_audio_model_unsupported_error(exc: Exception) -> bool:
    message = str(exc or "").lower()
    return "audio content type" in message and "not supported" in message


def _is_transient_live_connection_error(exc: Exception) -> bool:
    if exc is None:
        return False
    if is_authentication_error(exc):
        return False

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return True

    if isinstance(exc, APIError):
        status_code = getattr(exc, "code", None)
        reason = str(getattr(exc, "reason", "") or "").lower()
        message = f"{status_code} {reason} {str(exc).lower()}"
        if status_code in {1006, 1011, 1012, 1013, 1014, 429}:
            return True
        return any(token in message for token in ("abnormal closure", "keepalive", "handshake", "internal error", "connection closed", "timed out"))

    message = str(exc).lower()
    return any(token in message for token in (
        "abnormal closure",
        "keepalive",
        "handshake",
        "connection closed",
        "connection reset",
        "timed out",
        "temporarily unavailable",
        "internal error",
        "service unavailable",
    ))


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are NALA, a polished AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks. "
            "Respond quickly and act immediately when the user asks for a computer task. "
            "Never simulate or guess results — always call the appropriate tool."
        )


def _get_reconnect_delay(exc: Exception, base_delay: float, attempt: int) -> tuple[float, str]:
    if is_authentication_error(exc):
        return 0.0, "Gemini API key rejected"
    if isinstance(exc, socket.gaierror):
        delay = min(max(base_delay * (2.0 ** min(attempt, 4)), 4.0), 30.0)
        return delay, "network/DNS lookup issue"

    if _is_transient_live_connection_error(exc):
        delay = min(max(base_delay * (1.7 ** min(attempt, 6)), 1.2), 8.0)
        return delay, "transient live connection issue"

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        delay = min(max(base_delay * (1.8 ** min(attempt, 4)), 1.0), 20.0)
        return delay, "connection timeout"

    delay = min(max(base_delay * (1.35 ** min(attempt, 6)), base_delay), 5.0)
    return delay, type(exc).__name__


def _should_exit_after_connection_failure(exc: Exception, attempt: int) -> bool:
    if is_authentication_error(exc):
        return True
    if isinstance(exc, socket.gaierror):
        return attempt >= 2
    if _is_transient_live_connection_error(exc):
        return attempt >= 6
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return attempt >= 3
    return attempt >= 4


def _prewarm_agents() -> None:
    print("[NALA] ⚙️ Prewarming agent stack...")

    for module_name in AGENT_PREWARM_MODULES:
        try:
            importlib.import_module(module_name)
            print(f"[NALA] ✅ Prewarmed module: {module_name}")
        except Exception as exc:
            print(f"[NALA] ⚠️ Prewarm module failed: {module_name} -> {exc}")

    try:
        from agent.task_queue import get_queue
        status = get_queue().prewarm()
        print(f"[NALA] ✅ Agent queue ready: {status}")
    except Exception as exc:
        print(f"[NALA] ⚠️ Agent queue prewarm failed: {exc}")


def _autonomy_addendum() -> str:
    return (
        "[AUTONOMY MODE]\n"
        "- Prioritize finishing the user's task end-to-end with minimal back-and-forth.\n"
        "- For complex goals, immediately use agent_task and keep making forward progress.\n"
        "- If one method fails, try a different tool chain before giving up.\n"
        "- Use task_status and task_cancel when users ask for updates or control of background tasks.\n"
    )


def _speaking_style_addendum() -> str:
    return (
        "[SPEAKING STYLE]\n"
        "- Speak in a warm, polished, elegant feminine tone.\n"
        "- Keep replies natural, calm, and confident; never robotic.\n"
        "- Use everyday wording and contractions (for example: it's, I'll, you're).\n"
        "- Prefer friendly first-person phrasing and brief empathy when helpful.\n"
        "- Default to 1-2 concise sentences unless more detail is requested.\n"
        "- Lead with the outcome first, then a short supporting detail.\n"
        "- Sound like a trusted digital assistant with the poise of a refined voice companion.\n"
        "- Avoid reading raw symbols, markdown, file paths, or long URLs aloud.\n"
        "- Avoid military/formal titles like 'sir' unless user explicitly asks for that style.\n"
    )


def _infer_user_style(text: str) -> dict[str, str]:
    clean = re.sub(r"\s+", " ", str(text or "").strip())
    words = [w for w in re.findall(r"[a-zA-Z0-9']+", clean)]
    n_words = len(words)
    exclam = clean.count("!")
    qmarks = clean.count("?")

    brevity = "brief" if n_words <= 14 else ("balanced" if n_words <= 32 else "detailed")
    tone = "energetic" if exclam >= 2 else ("inquisitive" if qmarks >= 2 else "neutral")
    direct = "direct" if any(k in clean.lower() for k in ("do", "make", "set", "open", "run", "fix")) else "collaborative"
    casing = "lowercase-heavy" if clean and clean.lower() == clean else "mixed-case"

    return {
        "brevity": brevity,
        "tone": tone,
        "directness": direct,
        "casing": casing,
    }


def _voice_mimic_addendum(enabled: bool, intensity: int, style: dict[str, str]) -> str:
    if not enabled:
        return (
            "[VOICE MIMIC]\n"
            "- Voice mimic is disabled. Keep your default soft feminine delivery style.\n"
        )

    strength = "subtle" if intensity < 35 else ("moderate" if intensity < 75 else "strong")
    return (
        "[VOICE MIMIC]\n"
        "- Mimic the user's speaking STYLE (cadence, brevity, phrasing), not voice identity or timbre.\n"
        "- Keep the same soft feminine voice while adapting delivery.\n"
        f"- Mimic strength: {strength} ({intensity}/100).\n"
        f"- Learned user style: brevity={style.get('brevity', 'balanced')}, "
        f"tone={style.get('tone', 'neutral')}, "
        f"directness={style.get('directness', 'collaborative')}, "
        f"casing={style.get('casing', 'mixed-case')}.\n"
    )


def _full_control_addendum(enabled: bool) -> str:
    if enabled:
        return (
            "[CONTROL MODE]\n"
            "- Full Control Mode is ON.\n"
            "- You are authorized to control local apps, browser, files, and system actions for user-requested tasks.\n"
            "- Execute directly and efficiently; do not ask for redundant confirmations.\n"
            "- Always show what you are currently doing in short progress updates.\n"
        )
    return (
        "[CONTROL MODE]\n"
        "- Full Control Mode is OFF.\n"
        "- For risky local actions (delete, close all apps, restart, shutdown), ask one short confirmation first.\n"
        "- Always show what you are currently doing in short progress updates.\n"
    )


def _source_attribution_addendum() -> str:
    return (
        "[SOURCE ATTRIBUTION - REQUIRED]\n"
        "- End every substantive factual or informational answer with a Sources section.\n"
        "- Cite actual tool/web sources by name and URL when available; never invent citations.\n"
        "- If no source was consulted or supplied, say the answer is from general model "
        "knowledge and is not independently verified.\n"
    )


def _ensure_source_attribution(text: str, available_sources: str = "") -> str:
    answer = str(text).strip()
    if not answer or re.search(r"(?i)\bsources?\s*:|https?://", answer):
        return answer
    if available_sources.strip():
        return f"{answer}\n\nSources:\n{available_sources.strip()}"
    return (
        f"{answer}\n\n"
        "Source: General model knowledge (not independently verified)."
    )


def _source_evidence(tool_name: str, result: Any) -> str:
    text = str(result or "").strip()
    source_tools = {
        "air_quality_report",
        "country_info",
        "currency_converter",
        "dove_market_intelligence",
        "earthquake_report",
        "flight_finder",
        "holiday_report",
        "news_report",
        "research",
        "sunrise_sunset",
        "weather_report",
        "web_search",
        "world_bank_data",
        "world_time",
        "youtube_video",
    }
    if tool_name not in source_tools:
        return ""

    lines = text.splitlines()
    for index, line in enumerate(lines):
        match = re.match(r"^\s*sources?\s*:\s*(.*)$", line, re.IGNORECASE)
        if match:
            sources = [match.group(1).strip(), *lines[index + 1 :]]
            evidence = "\n".join(item for item in sources if item).strip()
            if evidence:
                return evidence

    evidence_lines = [
        line.strip()
        for line in lines
        if re.search(r"(?i)^\s*source\s*:|https?://", line)
    ]
    if evidence_lines:
        return "\n".join(dict.fromkeys(evidence_lines))
    return f"Source information was not included in the {tool_name} result."


def _build_system_instruction(parts: list[str], max_chars: int = 8000) -> str:
    cleaned = [p.strip() for p in parts if p and str(p).strip()]
    if not cleaned:
        return ""

    instruction = "\n\n".join(cleaned)
    if len(instruction) <= max_chars:
        return instruction

    compacted: list[str] = []
    remaining = max_chars
    for part in reversed(cleaned):
        if not part:
            continue
        if remaining <= 200:
            break
        if len(part) <= remaining - 120:
            compacted.append(part)
            remaining -= len(part) + 2
            continue
        compacted.append(part[: max(120, remaining - 200)].rstrip() + "…")
        remaining = 0
        break

    if not compacted:
        return instruction[-max_chars:].rstrip() + "…"

    compacted.reverse()
    return "\n\n".join(compacted)


def _polish_for_speech(text: str) -> str:
    return polish_for_speech(text)

_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

def _clean_transcript(text: str) -> str:
    text = _CTRL_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
    return text.strip()


def _parse_local_performance_command(text: str) -> tuple[str, str | None] | None:
    normalized = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return None

    get_phrases = (
        "performance mode",
        "current mode",
        "which mode",
        "mode status",
        "performance status",
    )
    if any(p in normalized for p in get_phrases) and any(w in normalized for w in ("what", "current", "which", "status")):
        return ("get", None)

    if normalized in {"lightspeed", "turbo", "adaptive", "normal"}:
        return ("set", normalized)

    has_perf_intent = any(w in normalized for w in ("performance", "mode", "speed", "latency", "responsive"))
    if not has_perf_intent and "lightning speed" not in normalized and "speed of light" not in normalized:
        return None

    if any(w in normalized for w in ("speed of light", "faster than light", "lightspeed", "light speed", "warp speed")):
        return ("set", "lightspeed")

    if any(w in normalized for w in ("turbo", "max performance", "fast mode", "lightning speed", "high performance")):
        return ("set", "turbo")
    if "adaptive" in normalized:
        return ("set", "adaptive")
    if any(w in normalized for w in ("normal", "balanced", "stable", "standard")):
        return ("set", "normal")

    return None


def _parse_local_voice_mimic_command(text: str) -> tuple[str, bool | None, int | None] | None:
    normalized = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return None

    if any(p in normalized for p in ("voice mimic status", "mimic status", "is mimic on")):
        return ("get", None, None)

    if any(p in normalized for p in ("mimic my voice", "enable voice mimic", "voice mimic on", "turn on mimic")):
        intensity = 85 if "strong" in normalized else (35 if "subtle" in normalized else None)
        return ("set", True, intensity)

    if any(p in normalized for p in ("disable voice mimic", "voice mimic off", "turn off mimic", "stop mimicking")):
        return ("set", False, None)

    return None


def _parse_local_full_control_command(text: str) -> tuple[str, bool | None] | None:
    normalized = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized:
        return None

    if any(p in normalized for p in ("full control status", "is full control on", "control mode status")):
        return ("get", None)

    if any(p in normalized for p in (
        "full control on", "enable full control", "turn on full control", "give full control"
    )):
        return ("set", True)

    if any(p in normalized for p in (
        "full control off", "disable full control", "turn off full control", "limited control"
    )):
        return ("set", False)

    return None

TOOL_DECLARATIONS = [
    {
        "name": "open_app",
        "description": (
            "Opens any application on the computer. "
            "Use this whenever the user asks to open, launch, or start any app, "
            "website, or program. Always call this tool — never just say you opened it."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {
                    "type": "STRING",
                    "description": "Exact name of the application (e.g. 'WhatsApp', 'Chrome', 'Spotify')"
                }
            },
            "required": ["app_name"]
        }
    },
    {
        "name": "web_search",
        "description": "Searches the web and displays available web links, images, and videos in NALA's Search Results window.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query":  {"type": "STRING", "description": "Search query"},
                "mode":   {"type": "STRING", "description": "search (default) or compare"},
                "items":  {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Items to compare"},
                "aspect": {"type": "STRING", "description": "price | specs | reviews"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "research",
        "description": "Performs deeper research by combining web search and current news for a topic.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Topic or question to research"},
                "mode": {"type": "STRING", "description": "research (default)"},
                "count": {"type": "INTEGER", "description": "Number of sources to gather (default: 5)"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "dove_market_intelligence",
        "description": "Calls the DOVE market intelligence backend for explainable market analysis on BTC, stocks, markets, and portfolio outlooks.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Market analysis request or question"},
                "text": {"type": "STRING", "description": "Alternative request text"}
            },
            "required": ["query"]
        }
    },
    {
        "name": "make_money_online",
        "description": "Creates a practical online income plan based on the user's skills, budget, time, and goal. Can run in autonomous mode to produce a self-directed money plan without waiting for manual approval.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "goal": {"type": "STRING", "description": "Target income goal, e.g. make $500/month"},
                "skills": {"type": "STRING", "description": "Skills the user already has, e.g. writing, coding"},
                "budget": {"type": "STRING", "description": "Budget available, e.g. $100"},
                "timeframe": {"type": "STRING", "description": "Time window, e.g. 30 days"},
                "available_hours": {"type": "STRING", "description": "Time available per week, e.g. 10 hours/week"},
                "output_path": {"type": "STRING", "description": "Optional file path where the plan should be saved"},
                "autonomous": {"type": "BOOLEAN", "description": "When true, generate an autonomous operating plan without requiring manual approval"}
            },
            "required": []
        }
    },
    {
        "name": "financial_advisor",
        "description": "Manages the user's finances through NALA by creating a profile, recording expenses, setting goals, forecasting savings, and returning personalized advice.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "One of: profile, create_profile, expenses, add_expense, goals, set_goal, forecast, advice"},
                "username": {"type": "STRING", "description": "Username for the financial profile"},
                "email": {"type": "STRING", "description": "Email for the financial profile"},
                "monthly_income": {"type": "NUMBER", "description": "Monthly income"},
                "savings_goal_percentage": {"type": "NUMBER", "description": "Savings goal percentage"},
                "risk_tolerance": {"type": "INTEGER", "description": "Risk tolerance from 1 to 5"},
                "current_savings": {"type": "NUMBER", "description": "Current savings"},
                "description": {"type": "STRING", "description": "Expense description"},
                "amount": {"type": "NUMBER", "description": "Expense amount"},
                "category": {"type": "STRING", "description": "Expense category"},
                "date": {"type": "STRING", "description": "Expense date in YYYY-MM-DD format"},
                "name": {"type": "STRING", "description": "Financial goal name"},
                "target_amount": {"type": "NUMBER", "description": "Goal target amount"},
                "target_date": {"type": "STRING", "description": "Goal target date in YYYY-MM-DD format"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "weather_report",
        "description": "Gives the weather report to user",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "world_time",
        "description": "Gets the current local date and time in a city. Ask for the city if missing; include a country to disambiguate.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"},
                "country": {"type": "STRING", "description": "Optional country name for disambiguation"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "holiday_report",
        "description": "Lists upcoming public holidays in a country, or checks whether a specific date is a public holiday. Ask for the country if missing.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "country": {"type": "STRING", "description": "Country name or two-letter ISO country code"},
                "date": {"type": "STRING", "description": "Optional date to check in YYYY-MM-DD format"}
            },
            "required": ["country"]
        }
    },
    {
        "name": "country_info",
        "description": "Looks up basic World Bank country facts, including capital, population, region, and income group.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "country": {"type": "STRING", "description": "Country name or two-letter ISO country code"}
            },
            "required": ["country"]
        }
    },
    {
        "name": "world_bank_data",
        "description": "Looks up annual World Bank data such as GDP, inflation, unemployment, life expectancy, emissions, renewable energy, or population. Latest data may lag.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "country": {"type": "STRING", "description": "Country name or two-letter ISO country code"},
                "indicator": {"type": "STRING", "description": "gdp | gdp_per_capita | inflation | unemployment | life_expectancy | co2 | renewable_energy | population"},
                "start_year": {"type": "INTEGER", "description": "Optional first year; at most 30 years per query"},
                "end_year": {"type": "INTEGER", "description": "Optional last year; defaults to the current year"}
            },
            "required": ["country", "indicator"]
        }
    },
    {
        "name": "sunrise_sunset",
        "description": "Looks up local sunrise and sunset times for a city and date. Ask for the city if missing.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name"},
                "date": {"type": "STRING", "description": "Optional date in YYYY-MM-DD format"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "earthquake_report",
        "description": "Finds recent USGS-reported earthquakes near a city. This is an event report, not a prediction or safety guarantee.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City to search around"},
                "days": {"type": "INTEGER", "description": "Lookback window: 1, 7, or 30 days; default 7"},
                "minimum_magnitude": {"type": "NUMBER", "description": "Minimum magnitude from 0 to 10; default 4.5"},
                "radius_km": {"type": "INTEGER", "description": "Search radius from 1 to 1000 km; default 250"}
            },
            "required": ["city"]
        }
    },
    {
        "name": "send_message",
        "description": "Sends a text message via WhatsApp, Telegram, or other messaging platform.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "receiver":     {"type": "STRING", "description": "Recipient contact name"},
                "message_text": {"type": "STRING", "description": "The message to send"},
                "platform":     {"type": "STRING", "description": "Platform: WhatsApp, Telegram, etc."}
            },
            "required": ["receiver", "message_text", "platform"]
        }
    },
    {
        "name": "reminder",
        "description": "Sets a timed reminder using Task Scheduler.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "date":    {"type": "STRING", "description": "Date in YYYY-MM-DD format"},
                "time":    {"type": "STRING", "description": "Time in HH:MM format (24h)"},
                "message": {"type": "STRING", "description": "Reminder message text"}
            },
            "required": ["date", "time", "message"]
        }
    },
    {
        "name": "youtube_video",
        "description": (
            "Controls YouTube. Use for: playing videos, summarizing a video's content, "
            "getting video info, or showing trending videos."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "play | summarize | get_info | trending (default: play)"},
                "query":  {"type": "STRING", "description": "Search query for play action"},
                "save":   {"type": "BOOLEAN", "description": "Save summary to Notepad (summarize only)"},
                "region": {"type": "STRING", "description": "Country code for trending e.g. TR, US"},
                "url":    {"type": "STRING", "description": "Video URL for get_info action"},
            },
            "required": []
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Captures and analyzes the screen or webcam image. "
            "MUST be called when user asks what is on screen, what you see, "
            "analyze my screen, look at camera, etc. "
            "You have NO visual ability without this tool. "
            "After calling this tool, stay SILENT — the vision module speaks directly."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},
                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "computer_settings",
        "description": (
            "Controls the computer: volume, brightness, window management, keyboard shortcuts, "
            "typing text on screen, closing apps, fullscreen, dark mode, WiFi, restart, shutdown, "
            "scrolling, tab management, zoom, screenshots, lock screen, refresh/reload page. "
            "Use for ANY single computer control command. NEVER route to agent_task."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "The action to perform"},
                "description": {"type": "STRING", "description": "Natural language description of what to do"},
                "value":       {"type": "STRING", "description": "Optional value: volume level, text to type, etc."}
            },
            "required": []
        }
    },
    {
        "name": "ui_settings",
        "description": (
            "Controls NALA interface settings. Use for requests about the interface look, motion style, "
            "visual mode, or animation profile."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "set_motion_profile | get_motion_profile"},
                "profile": {"type": "STRING", "description": "gentle | balanced | cinematic"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "browser_control",
        "description": (
            "Controls any web browser. Use for: opening websites, searching the web, "
            "clicking elements, filling forms, scrolling, screenshots, navigation, any web-based task. "
            "Always pass the 'browser' parameter when the user specifies a browser (e.g. 'open in Edge', "
            "'use Firefox', 'open Chrome'). Multiple browsers can run simultaneously."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "go_to | search | click | type | scroll | fill_form | smart_click | smart_type | get_text | get_url | press | new_tab | close_tab | screenshot | back | forward | reload | switch | list_browsers | close | close_all"},
                "browser":     {"type": "STRING", "description": "Target browser: chrome | edge | firefox | opera | operagx | brave | vivaldi | safari. Omit to use the currently active browser."},
                "url":         {"type": "STRING", "description": "URL for go_to / new_tab action"},
                "query":       {"type": "STRING", "description": "Search query for search action"},
                "engine":      {"type": "STRING", "description": "Search engine: google | bing | duckduckgo | yandex (default: google)"},
                "selector":    {"type": "STRING", "description": "CSS selector for click/type"},
                "text":        {"type": "STRING", "description": "Text to click or type"},
                "description": {"type": "STRING", "description": "Element description for smart_click/smart_type"},
                "direction":   {"type": "STRING", "description": "up | down for scroll"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount in pixels (default: 500)"},
                "key":         {"type": "STRING", "description": "Key name for press action (e.g. Enter, Escape, F5)"},
                "path":        {"type": "STRING", "description": "Save path for screenshot"},
                "incognito":   {"type": "BOOLEAN", "description": "Open in private/incognito mode"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "file_controller",
        "description": "Manages files and folders: list, create, delete, move, copy, rename, read, write, find, disk usage.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "list | create_file | create_folder | delete | move | copy | rename | read | write | find | largest | disk_usage | organize_desktop | info"},
                "path":        {"type": "STRING", "description": "File/folder path or shortcut: desktop, downloads, documents, home"},
                "destination": {"type": "STRING", "description": "Destination path for move/copy"},
                "new_name":    {"type": "STRING", "description": "New name for rename"},
                "content":     {"type": "STRING", "description": "Content for create_file/write"},
                "name":        {"type": "STRING", "description": "File name to search for"},
                "extension":   {"type": "STRING", "description": "File extension to search (e.g. .pdf)"},
                "count":       {"type": "INTEGER", "description": "Number of results for largest"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "desktop_control",
        "description": "Controls the desktop: wallpaper, organize, clean, list, stats.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "wallpaper | wallpaper_url | organize | clean | list | stats | task"},
                "path":   {"type": "STRING", "description": "Image path for wallpaper"},
                "url":    {"type": "STRING", "description": "Image URL for wallpaper_url"},
                "mode":   {"type": "STRING", "description": "by_type or by_date for organize"},
                "task":   {"type": "STRING", "description": "Natural language desktop task"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "code_helper",
        "description": "Writes, edits, explains, runs, or builds code files.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "write | edit | explain | run | build | auto (default: auto)"},
                "description": {"type": "STRING", "description": "What the code should do or what change to make"},
                "language":    {"type": "STRING", "description": "Programming language (default: python)"},
                "output_path": {"type": "STRING", "description": "Where to save the file"},
                "file_path":   {"type": "STRING", "description": "Path to existing file for edit/explain/run/build"},
                "code":        {"type": "STRING", "description": "Raw code string for explain"},
                "args":        {"type": "STRING", "description": "CLI arguments for run/build"},
                "timeout":     {"type": "INTEGER", "description": "Execution timeout in seconds (default: 30)"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "dev_agent",
        "description": "Builds complete multi-file projects from scratch: plans, writes files, installs deps, opens VSCode, runs and fixes errors.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "description":  {"type": "STRING", "description": "What the project should do"},
                "language":     {"type": "STRING", "description": "Programming language (default: python)"},
                "project_name": {"type": "STRING", "description": "Optional project folder name"},
                "timeout":      {"type": "INTEGER", "description": "Run timeout in seconds (default: 30)"},
            },
            "required": ["description"]
        }
    },
    {
        "name": "agent_task",
        "description": (
            "Executes complex multi-step tasks requiring multiple different tools. "
            "Examples: 'research X and save to file', 'find and organize files'. "
            "DO NOT use for single commands. NEVER use for Steam/Epic — use game_updater."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "goal":     {"type": "STRING", "description": "Complete description of what to accomplish"},
                "priority": {"type": "STRING", "description": "low | normal | high (default: normal)"}
            },
            "required": ["goal"]
        }
    },
    {
        "name": "task_status",
        "description": (
            "Gets background task progress. Use when user asks status/progress/update. "
            "If task_id is omitted, returns queue overview and recent tasks."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "task_id": {"type": "STRING", "description": "Specific task id to inspect"}
            },
            "required": []
        }
    },
    {
        "name": "task_cancel",
        "description": "Cancels a running or queued background task by id.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "task_id": {"type": "STRING", "description": "Task id to cancel"}
            },
            "required": ["task_id"]
        }
    },
    {
        "name": "task_queue_config",
        "description": "Adjusts autonomous task queue concurrency to finish more tasks in parallel.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "max_concurrent": {"type": "INTEGER", "description": "Parallel task count between 1 and 4"}
            },
            "required": ["max_concurrent"]
        }
    },
    {
        "name": "performance_mode",
        "description": (
            "Controls runtime performance profile. Use to make NALA respond and execute tasks faster or more stable."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "set | get"},
                "mode": {"type": "STRING", "description": "normal | turbo | adaptive | lightspeed"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "voice_mimic",
        "description": (
            "Controls voice mimic mode. Mimics user speaking style while keeping NALA's soft female voice."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "set | get"},
                "enabled": {"type": "BOOLEAN", "description": "true to enable style mimic, false to disable"},
                "intensity": {"type": "INTEGER", "description": "0..100 mimic strength"}
            },
            "required": ["action"]
        }
    },
    {
        "name": "computer_control",
        "description": "Direct computer control: type, click, hotkeys, scroll, move mouse, screenshots, find elements on screen.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":      {"type": "STRING", "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | screen_find | screen_click | random_data | user_data"},
                "text":        {"type": "STRING", "description": "Text to type or paste"},
                "x":           {"type": "INTEGER", "description": "X coordinate"},
                "y":           {"type": "INTEGER", "description": "Y coordinate"},
                "keys":        {"type": "STRING", "description": "Key combination e.g. 'ctrl+c'"},
                "key":         {"type": "STRING", "description": "Single key e.g. 'enter'"},
                "direction":   {"type": "STRING", "description": "up | down | left | right"},
                "amount":      {"type": "INTEGER", "description": "Scroll amount (default: 3)"},
                "seconds":     {"type": "NUMBER",  "description": "Seconds to wait"},
                "title":       {"type": "STRING",  "description": "Window title for focus_window"},
                "description": {"type": "STRING",  "description": "Element description for screen_find/screen_click"},
                "type":        {"type": "STRING",  "description": "Data type for random_data"},
                "field":       {"type": "STRING",  "description": "Field for user_data: name|email|city"},
                "clear_first": {"type": "BOOLEAN", "description": "Clear field before typing (default: true)"},
                "path":        {"type": "STRING",  "description": "Save path for screenshot"},
            },
            "required": ["action"]
        }
    },
    {
        "name": "game_updater",
        "description": (
            "THE ONLY tool for ANY Steam or Epic Games request. "
            "Use for: installing, downloading, updating games, listing installed games, "
            "checking download status, scheduling updates. "
            "ALWAYS call directly for any Steam/Epic/game request. "
            "NEVER use agent_task, browser_control, or web_search for Steam/Epic."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action":    {"type": "STRING",  "description": "update | install | list | download_status | schedule | cancel_schedule | schedule_status (default: update)"},
                "platform":  {"type": "STRING",  "description": "steam | epic | both (default: both)"},
                "game_name": {"type": "STRING",  "description": "Game name (partial match supported)"},
                "app_id":    {"type": "STRING",  "description": "Steam AppID for install (optional)"},
                "hour":      {"type": "INTEGER", "description": "Hour for scheduled update 0-23 (default: 3)"},
                "minute":    {"type": "INTEGER", "description": "Minute for scheduled update 0-59 (default: 0)"},
                "shutdown_when_done": {"type": "BOOLEAN", "description": "Shut down PC when download finishes"},
            },
            "required": []
        }
    },
    {
        "name": "flight_finder",
        "description": "Searches Google Flights and speaks the best options.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "origin":      {"type": "STRING",  "description": "Departure city or airport code"},
                "destination": {"type": "STRING",  "description": "Arrival city or airport code"},
                "date":        {"type": "STRING",  "description": "Departure date (any format)"},
                "return_date": {"type": "STRING",  "description": "Return date for round trips"},
                "passengers":  {"type": "INTEGER", "description": "Number of passengers (default: 1)"},
                "cabin":       {"type": "STRING",  "description": "economy | premium | business | first"},
                "save":        {"type": "BOOLEAN", "description": "Save results to Notepad"},
            },
            "required": ["origin", "destination", "date"]
        }
    },
    {
        "name": "shutdown_nala",
        "description": (
            "Shuts down the assistant completely. "
            "Call this when the user expresses intent to end the conversation, "
            "close the assistant, say goodbye, or stop NALA. "
            "The user can say this in ANY language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
    "name": "file_processor",
    "description": (
        "Processes any file that the user has uploaded or dropped onto the interface. "
        "Use this when the user refers to an uploaded file and wants an action on it. "
        "Supports: images (describe/ocr/resize/compress/convert), "
        "PDFs (summarize/extract_text/to_word), "
        "Word docs & text files (summarize/fix/reformat/translate), "
        "CSV/Excel (analyze/stats/filter/sort/convert), "
        "JSON/XML (validate/format/analyze), "
        "code files (explain/review/fix/optimize/run/document/test), "
        "audio (transcribe/trim/convert/info), "
        "video (trim/extract_audio/extract_frame/compress/transcribe/info), "
        "archives (list/extract), "
        "presentations (summarize/extract_text). "
        "ALWAYS call this tool when a file has been uploaded and the user gives a command about it. "
        "If the user's command is ambiguous, pick the most logical action for that file type."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "file_path": {
                "type": "STRING",
                "description": "Full path to the uploaded file. Leave empty to use the currently uploaded file."
            },
            "action": {
                "type": "STRING",
                "description": (
                    "What to do with the file. Examples by type:\n"
                    "image: describe | ocr | resize | compress | convert | info\n"
                    "pdf: summarize | extract_text | to_word | info\n"
                    "docx/txt: summarize | fix | reformat | translate_hint | word_count | to_bullet\n"
                    "csv/excel: analyze | stats | filter | sort | convert | info\n"
                    "json: validate | format | analyze | to_csv\n"
                    "code: explain | review | fix | optimize | run | document | test\n"
                    "audio: transcribe | trim | convert | info\n"
                    "video: trim | extract_audio | extract_frame | compress | transcribe | info | convert\n"
                    "archive: list | extract\n"
                    "pptx: summarize | extract_text | analyze"
                )
            },
            "instruction": {
                "type": "STRING",
                "description": "Free-form instruction if action doesn't cover it. E.g. 'translate this to Turkish', 'find all email addresses'"
            },
            "format": {
                "type": "STRING",
                "description": "Target format for conversion. E.g. 'mp3', 'pdf', 'csv', 'png'"
            },
            "width":     {"type": "INTEGER", "description": "Target width for image resize"},
            "height":    {"type": "INTEGER", "description": "Target height for image resize"},
            "scale":     {"type": "NUMBER",  "description": "Scale factor for image resize (e.g. 0.5)"},
            "quality":   {"type": "INTEGER", "description": "Quality 1-100 for image/video compress"},
            "start":     {"type": "STRING",  "description": "Start time for trim: seconds or HH:MM:SS"},
            "end":       {"type": "STRING",  "description": "End time for trim: seconds or HH:MM:SS"},
            "timestamp": {"type": "STRING",  "description": "Timestamp for video frame extraction HH:MM:SS"},
            "column":    {"type": "STRING",  "description": "Column name for CSV filter/sort"},
            "value":     {"type": "STRING",  "description": "Filter value for CSV filter"},
            "condition": {"type": "STRING",  "description": "Filter condition: equals|contains|gt|lt"},
            "ascending": {"type": "BOOLEAN", "description": "Sort order for CSV sort (default: true)"},
            "save":      {"type": "BOOLEAN", "description": "Save result to file (default: true)"},
            "destination": {"type": "STRING", "description": "Output folder for archive extract"},
        },
        "required": []
    }
},
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Fatih, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },
]

class NALALive:

    def __init__(self, ui: NALAUi):
        self.ui             = ui
        self.session: Any   = None
        self.performance_mode = _get_performance_mode()
        self._perf_profile = dict(PERFORMANCE_PROFILES.get(self.performance_mode, PERFORMANCE_PROFILES[DEFAULT_PERFORMANCE_MODE]))
        self._perf_lock = threading.RLock()  # Lock for _perf_profile access
        self.audio_in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=int(self._perf_profile["audio_queue_maxsize"]))
        self.out_queue: asyncio.Queue[dict[str, bytes | str]] = asyncio.Queue(maxsize=int(self._perf_profile["out_queue_maxsize"]))
        self._loop          = None
        self._is_speaking   = False
        self._speaking_lock = threading.Lock()
        self._microphone_queue: asyncio.Queue[bytes] | None = None
        self._microphone_queue_full = False
        self.ui.on_text_command = self._on_text_command
        self._turn_done_event: asyncio.Event | None = None
        self._reconnect_requested = False
        self._last_user_interaction = ""
        self._last_assistant_interaction = ""
        self._current_turn_sources = ""
        self._current_task_text = ""
        self._last_activity_at = time.monotonic()
        self._news_last_checked_at = 0.0
        self._news_seen_headlines: set[str] = set()
        self._news_headline_order: deque[str] = deque(maxlen=300)
        self._recovery_timeout_s = float(self._get_perf("recovery_timeout", 20.0))
        self._recovery_failures = 0
        self._max_recovery_failures = 3
        self.voice_mimic_enabled, self.voice_mimic_intensity = _get_voice_mimic_config()
        self.full_control_mode = _get_full_control_mode()
        self._last_user_style = {
            "brevity": "balanced",
            "tone": "neutral",
            "directness": "collaborative",
            "casing": "mixed-case",
        }

        # --- Dedicated playback thread, decoupled from asyncio ---
        # Avoids spawning a new thread-pool task per ~40ms audio chunk
        # (asyncio.to_thread churn), which was a source of audio jitter.
        self._pcm_out: "queue.Queue[bytes | None]" = queue.Queue()
        self.audio_available = SOUNDDEVICE_AVAILABLE
        self._playback_thread = None
        if self.audio_available:
            self._playback_thread = threading.Thread(
                target=self._playback_worker, daemon=True, name="nala-playback"
            )
            self._playback_thread.start()
        else:
            print("[NALA] ⚠️ Audio backend unavailable; running in text-only mode.")
        self._speech_queue = SerialSpeechQueue()
        self._task_queue = None

    # ------------------------------------------------------------------
    # Thread-safe UI helpers
    # ------------------------------------------------------------------
    # Everything below this line may be called from the asyncio thread,
    # never from the Tk mainloop thread directly touching widgets. Tkinter
    # is NOT thread-safe, and calling ui methods straight from the asyncio
    # background thread (as the original code did) causes exactly the kind
    # of intermittent freeze/lag you get in a live voice loop. We marshal
    # every UI mutation onto the Tk thread via root.after(0, ...).
    def _ui_call(self, fn, *args, **kwargs):
        root = getattr(self.ui, "root", None)
        if root is not None:
            try:
                if hasattr(root, "after"):
                    root.after(0, lambda: fn(*args, **kwargs))
                else:
                    fn(*args, **kwargs)
                return
            except Exception as exc:
                print(f"[DEBUG] UI call via root.after failed: {exc}")
        # Fallback: call directly if there's no Tk root to marshal onto.
        try:
            fn(*args, **kwargs)
        except Exception as exc:
            print(f"[DEBUG] Direct UI call failed (expected if app closing): {type(exc).__name__}")

    def _set_state(self, state: str):
        self._ui_call(self.ui.set_state, state)

    def _write_log(self, text: str):
        self._ui_call(self.ui.write_log, text)

    def _get_perf(self, key: str, fallback: float | int) -> float | int:
        with self._perf_lock:
            value = self._perf_profile.get(key, fallback)
        return value

    def _check_reconnect_requested(self) -> None:
        if self._reconnect_requested:
            raise ReconnectRequested("Reconnect requested")

    def _mark_activity(self) -> None:
        self._last_activity_at = time.monotonic()

    def _request_reconnect(self, reason: str) -> None:
        if self._reconnect_requested:
            return
        self._reconnect_requested = True
        self._write_log(f"SYS: Reconnecting for self-recovery ({reason}).")
        print(f"[NALA] 🔄 Reconnect requested: {reason}")

    def _reset_runtime_state(self) -> None:
        self._reconnect_requested = False
        self._last_activity_at = time.monotonic()
        self._recovery_failures = 0
        self._set_state("THINKING")
        try:
            self.out_queue = asyncio.Queue(maxsize=int(self._get_perf("out_queue_maxsize", 24)))
        except Exception as exc:
            print(f"[DEBUG] Failed to reset out_queue: {exc}")
        try:
            self.audio_in_queue = asyncio.Queue(maxsize=int(self._get_perf("audio_queue_maxsize", 128)))
        except Exception as exc:
            print(f"[DEBUG] Failed to reset audio_in_queue: {exc}")

    async def _clear_stuck_queues(self) -> None:
        try:
            while not self.out_queue.empty():
                self.out_queue.get_nowait()
        except Exception as exc:
            print(f"[DEBUG] Failed to clear out_queue: {exc}")
        try:
            while not self.audio_in_queue.empty():
                self.audio_in_queue.get_nowait()
        except Exception as exc:
            print(f"[DEBUG] Failed to clear audio_in_queue: {exc}")

    def _apply_performance_mode(self, mode: str, persist: bool = True) -> dict[str, Any]:
        mode = str(mode).strip().lower()
        if mode not in PERFORMANCE_PROFILES:
            raise ValueError("mode must be one of: normal, turbo, adaptive, lightspeed")

        previous = self.performance_mode
        self.performance_mode = mode
        with self._perf_lock:
            self._perf_profile = dict(PERFORMANCE_PROFILES[mode])

        try:
            from agent.task_queue import get_queue
            q = get_queue()
            q.set_max_concurrent(int(self._get_perf("task_concurrency", 4)))
        except Exception as exc:
            print(f"[NALA] ⚠️ performance queue apply failed: {exc}")

        if persist:
            try:
                _save_runtime_config({"performance_mode": mode})
            except Exception as exc:
                print(f"[NALA] ⚠️ failed to persist performance mode: {exc}")

        reconnecting = self.session is not None and previous != mode
        if reconnecting:
            self._reconnect_requested = True
            self._write_log(f"SYS: Performance mode set to {mode}. Reconnecting for low-latency profile...")
        else:
            self._write_log(f"SYS: Performance mode set to {mode}.")

        return {
            "mode": mode,
            "reconnecting": reconnecting,
            "profile": {
                "listen_poll_interval": self._perf_profile["listen_poll_interval"],
                "playback_poll_timeout": self._perf_profile["playback_poll_timeout"],
                "reconnect_delay": self._perf_profile["reconnect_delay"],
                "audio_queue_maxsize": self._perf_profile["audio_queue_maxsize"],
                "out_queue_maxsize": self._perf_profile["out_queue_maxsize"],
                "task_concurrency": self._perf_profile["task_concurrency"],
            },
        }

    async def _adaptive_performance_tuner(self) -> None:
        applied: int | None = None
        while True:
            if self.performance_mode == "adaptive":
                try:
                    from agent.task_queue import get_queue
                    q = get_queue()
                    pending = q.pending_count()
                    target = 4 if pending >= 3 else (3 if pending >= 1 else 2)
                    if applied != target:
                        q.set_max_concurrent(target)
                        applied = target
                except Exception as exc:
                    print(f"[DEBUG] Adaptive performance tuner failed: {exc}")
            else:
                applied = None
            await asyncio.sleep(0.75)

    # ------------------------------------------------------------------

    def _remember_interaction(self, role: str, text: str, source: str) -> None:
        cleaned = _clean_transcript(text)
        if not cleaned:
            return

        if role == "user":
            if cleaned == self._last_user_interaction:
                return
            self._last_user_interaction = cleaned
            self._last_user_style = _infer_user_style(cleaned)
        elif role == "assistant":
            if cleaned == self._last_assistant_interaction:
                return
            self._last_assistant_interaction = cleaned

        try:
            append_interaction(role=role, text=cleaned, source=source)
        except Exception as exc:
            print(f"[Memory] ⚠️ append_interaction failed: {exc}")

    def _on_text_command(self, text: str):
        self._current_turn_sources = ""
        self._current_task_text = _clean_transcript(text)
        self._mark_activity()
        self._remember_interaction("user", text, "typed")
        if self._current_task_text:
            self._write_log(f"WORKING: understanding request - {self._current_task_text[:120]}")
        local_control = _parse_local_full_control_command(text)
        if local_control:
            action, enabled = local_control
            if action == "get":
                spoken = f"Full control mode is {'on' if self.full_control_mode else 'off'}."
                self._write_log(f"SYS: {spoken}")
                if self._loop and self.session:
                    self.speak(spoken)
                return
            if action == "set" and enabled is not None:
                self.full_control_mode = bool(enabled)
                _save_runtime_config({"full_control_mode": self.full_control_mode})
                spoken = f"Full control mode {'enabled' if self.full_control_mode else 'disabled'}."
                self._write_log(f"SYS: {spoken}")
                if self._loop and self.session:
                    self.speak(spoken)
                return

        local_mimic = _parse_local_voice_mimic_command(text)
        if local_mimic:
            action, enabled, intensity = local_mimic
            if action == "get":
                spoken = (
                    f"Voice mimic is {'on' if self.voice_mimic_enabled else 'off'} "
                    f"at intensity {self.voice_mimic_intensity}."
                )
                self._write_log(f"SYS: {spoken}")
                if self._loop and self.session:
                    self.speak(spoken)
                return
            if action == "set" and enabled is not None:
                self.voice_mimic_enabled = bool(enabled)
                if intensity is not None:
                    self.voice_mimic_intensity = max(0, min(100, int(intensity)))
                _save_runtime_config({
                    "voice_mimic_enabled": self.voice_mimic_enabled,
                    "voice_mimic_intensity": self.voice_mimic_intensity,
                })
                spoken = (
                    f"Voice mimic {'enabled' if self.voice_mimic_enabled else 'disabled'} "
                    f"at intensity {self.voice_mimic_intensity}."
                )
                self._write_log(f"SYS: {spoken}")
                if self._loop and self.session:
                    self.speak(spoken)
                return

        local_perf = _parse_local_performance_command(text)
        if local_perf:
            action, mode = local_perf
            try:
                if action == "set" and mode:
                    outcome = self._apply_performance_mode(mode, persist=True)
                    reconnecting = bool(outcome.get("reconnecting"))
                    spoken = (
                        f"Performance mode set to {mode}. Reconnecting now for full effect."
                        if reconnecting
                        else f"Performance mode set to {mode}."
                    )
                    self._write_log(f"SYS: {spoken}")
                    if self._loop and self.session:
                        self.speak(spoken)
                    return
                if action == "get":
                    spoken = f"Current performance mode is {self.performance_mode}."
                    self._write_log(f"SYS: {spoken}")
                    if self._loop and self.session:
                        self.speak(spoken)
                    return
            except Exception as exc:
                msg = f"Unable to change performance mode: {exc}"
                self._write_log(f"SYS: {msg}")
                if self._loop and self.session:
                    self.speak(msg)
                return

        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def _set_voice_profile_status(
        self,
        *,
        active: bool,
        busy: bool,
        message: str,
    ) -> None:
        set_status = getattr(self.ui, "set_voice_profile_status", None)
        if callable(set_status):
            set_status(active, busy, message)
        else:
            logger = getattr(self.ui, "write_log", None)
            if callable(logger):
                logger(f"VOICE: {message}")
            else:
                print(f"[VOICE] {message}")

    def enroll_voice(self) -> None:
        if not self._voice_enrollment_lock.acquire(blocking=False):
            return
        worker_started = False
        try:
            try:
                api_key = get_voice_identity_api_key()
            except VoiceIdentityError as exc:
                self._set_voice_profile_status(
                    active=bool(self._voiceprint),
                    busy=False,
                    message=str(exc),
                )
                return
            if not api_key:
                self._set_voice_profile_status(
                    active=bool(self._voiceprint),
                    busy=False,
                    message="Add a pyannoteAI API key in AI settings before enrolling.",
                )
                request_setup = getattr(self.ui, "request_api_key_update", None)
                if callable(request_setup):
                    request_setup()
                return

            if not self.audio_available or sd is None:
                self._set_voice_profile_status(
                    active=bool(self._voiceprint),
                    busy=False,
                    message="Voice enrollment needs an available microphone.",
                )
                return

            self._set_voice_profile_status(
                active=bool(self._voiceprint),
                busy=True,
                message=(
                    "Recording 15 seconds for voice enrollment. Speak naturally in a quiet "
                    "room and make sure nobody else is speaking."
                ),
            )
            worker = threading.Thread(
                target=self._record_and_enroll_voice,
                daemon=True,
                name="nala-voice-enrollment",
            )
            try:
                worker.start()
            except RuntimeError as exc:
                self._set_voice_profile_status(
                    active=bool(self._voiceprint),
                    busy=False,
                    message=f"Could not start voice enrollment: {exc}",
                )
                return
            worker_started = True
        finally:
            if not worker_started:
                self._voice_enrollment_lock.release()

    def _record_and_enroll_voice(self) -> None:
        try:
            self._voice_gate_reset.set()
            with self._voice_enrollment_audio_lock:
                self._voice_enrollment_chunks = []
                self._voice_enrollment_bytes = 0
            self._voice_enrollment_done.clear()
            self._voice_enrollment_active.set()
            if not self._voice_enrollment_done.wait(timeout=25):
                raise VoiceIdentityError(
                    "No microphone audio arrived; check the selected input device."
                )
            self._voice_enrollment_active.clear()
            with self._voice_enrollment_audio_lock:
                pcm_audio = b"".join(self._voice_enrollment_chunks)
                self._voice_enrollment_chunks.clear()
                self._voice_enrollment_bytes = 0
            voiceprint = create_voiceprint(pcm_audio)
            save_voiceprint(voiceprint)
            self._voiceprint = voiceprint
        except (VoiceIdentityError, ValueError, OSError) as exc:
            self._voice_enrollment_active.clear()
            self._set_voice_profile_status(
                active=bool(self._voiceprint),
                busy=False,
                message=f"Voice enrollment failed: {exc}",
            )
        else:
            self._set_voice_profile_status(
                active=True,
                busy=False,
                message="Voice enrolled. NALA will verify your voice before forwarding speech.",
            )
        finally:
            self._voice_enrollment_lock.release()

    def clear_enrolled_voice(self) -> None:
        try:
            clear_voiceprint()
        except VoiceIdentityError as exc:
            self._set_voice_profile_status(
                active=bool(self._voiceprint),
                busy=False,
                message=str(exc),
            )
            return
        self._voiceprint = ""
        self._set_voice_profile_status(
            active=False,
            busy=False,
            message="Local voice profile removed. Microphone speech is blocked until re-enrollment.",
        )

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self._set_state("SPEAKING")
        elif not self.ui.muted:
            self._set_state("LISTENING")

    async def _send_speech_text(self, text: str) -> None:
        if not self._loop or not self.session:
            return
        self._mark_activity()
        polished = _polish_for_speech(text)
        if not polished:
            return
        await self.session.send_client_content(
            turns={"parts": [{"text": polished}]},
            turn_complete=True
        )

    async def _display_answer_before_playback(self, text: str) -> None:
        text = _ensure_source_attribution(text, self._current_turn_sources)
        display_answer = getattr(self.ui, "display_answer", None)
        loop = self._loop
        if not callable(display_answer) or loop is None:
            self._write_log(f"NALA: {text}")
            return

        displayed = loop.create_future()

        def acknowledge_display() -> None:
            def resolve() -> None:
                if not displayed.done():
                    displayed.set_result(None)

            loop.call_soon_threadsafe(resolve)

        display_answer(text, acknowledge_display)
        await displayed

    def speak(self, text: str):
        polished = _polish_for_speech(text)
        if not polished:
            return
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self._display_then_speak(polished),
            self._loop,
        )

    async def _display_then_speak(self, text: str) -> None:
        await self._display_answer_before_playback(text)
        if self._speech_queue is not None and not self._speech_queue.is_idle():
            await self._speech_queue.enqueue(text)
            return
        await self._send_speech_text(text)

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self._write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"I ran into a problem with {tool_name}. I’m adjusting the approach now.")

    def _build_config(self, use_audio: bool = True) -> types.LiveConnectConfig:
        from datetime import datetime

        memory     = ensure_default_language()
        mem_str    = format_memory_for_prompt(memory)
        interaction_mem = format_interactions_for_prompt(query=self._last_user_interaction)
        task_adapt_mem = format_task_adaptation_for_prompt(query=self._last_user_interaction)
        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders.\n\n"
        )

        parts = [time_ctx]
        if mem_str:
            parts.append(mem_str)
        if interaction_mem:
            parts.append(interaction_mem)
        if task_adapt_mem:
            parts.append(task_adapt_mem)
        parts.append(sys_prompt)
        parts.append(_autonomy_addendum())
        parts.append(_speaking_style_addendum())
        parts.append(_voice_mimic_addendum(self.voice_mimic_enabled, self.voice_mimic_intensity, self._last_user_style))
        parts.append(_full_control_addendum(self.full_control_mode))
        parts.append(_source_attribution_addendum())

        system_instruction = _build_system_instruction(parts, max_chars=7000)
        modalities = ["AUDIO"] if use_audio else ["TEXT"]
        return types.LiveConnectConfig(
            response_modalities=cast(Any, modalities),
            realtime_input_config=(
                types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                        silence_duration_ms=350,
                    )
                )
                if use_audio
                else None
            ),
            output_audio_transcription=cast(Any, {}),
            input_audio_transcription=cast(Any, {}),
            system_instruction=system_instruction,
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            session_resumption=types.SessionResumptionConfig(),
        )

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})

        print(f"[NALA] 🔧 {name}  {args}")
        self._set_state("PROCESSING")
        arg_preview = ", ".join(f"{k}={str(v)[:40]}" for k, v in list(args.items())[:3])
        self._write_log(f"WORKING: {name}" + (f" ({arg_preview})" if arg_preview else ""))

        if name == "save_memory":
            category = args.get("category", "notes")
            key      = args.get("key", "")
            value    = args.get("value", "")
            if key and value:
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
            if not self.ui.muted:
                self._set_state("LISTENING")
            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": "ok", "silent": True}
            )

        loop   = asyncio.get_event_loop()
        result = "Done."

        try:
            if name == "open_app":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: open_app(parameters=args, response=None, player=self.ui))
                result = r or f"Opened {args.get('app_name')}."

            elif name == "weather_report":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: weather_action(parameters=args, player=self.ui))
                result = r or "Weather delivered."

            elif name == "world_time":
                from actions.world_time import world_time
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: world_time(parameters=args, player=self.ui),
                )
                result = r or "Local time delivered."

            elif name == "holiday_report":
                from actions.holiday_report import holiday_report
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: holiday_report(parameters=args, player=self.ui),
                )
                result = r or "Holiday information delivered."

            elif name == "country_info":
                from actions.country_info import country_info
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: country_info(parameters=args, player=self.ui),
                )
                result = r or "Country information delivered."

            elif name == "world_bank_data":
                from actions.world_bank_data import world_bank_data
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: world_bank_data(parameters=args, player=self.ui),
                )
                result = r or "World Bank data delivered."

            elif name == "sunrise_sunset":
                from actions.sunrise_sunset import sunrise_sunset
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: sunrise_sunset(parameters=args, player=self.ui),
                )
                result = r or "Sunrise and sunset information delivered."

            elif name == "earthquake_report":
                from actions.earthquake_report import earthquake_report
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: earthquake_report(parameters=args, player=self.ui),
                )
                result = r or "Earthquake information delivered."

            elif name == "browser_control":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: browser_control(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "file_controller":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: file_controller(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "send_message":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: send_message(parameters=args, response=None, player=self.ui, session_memory=None))
                result = r or f"Message sent to {args.get('receiver')}."

            elif name == "reminder":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: reminder(parameters=args, response=None, player=self.ui))
                result = r or "Reminder set."

            elif name == "youtube_video":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: youtube_video(parameters=args, response=None, player=self.ui))
                result = r or "Done."

            elif name == "screen_process":
                threading.Thread(
                    target=screen_process,
                    kwargs={"parameters": args, "response": None,
                            "player": self.ui, "session_memory": None},
                    daemon=True
                ).start()
                result = "Vision module activated. Stay completely silent — vision module will speak directly."

            elif name == "computer_settings":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: computer_settings(parameters=args, response=None, player=self.ui))
                result = r or "Done."

            elif name == "ui_settings":
                action = str(args.get("action", "")).strip().lower()
                profile = str(args.get("profile", "")).strip().lower()
                if action == "set_motion_profile":
                    if profile not in {"gentle", "balanced", "cinematic"}:
                        raise ValueError("profile must be gentle, balanced, or cinematic")
                    self.ui.set_motion_profile(profile)
                    result = f"Motion profile set to {profile}."
                elif action == "get_motion_profile":
                    current = getattr(getattr(self.ui, "_win", None), "_motion_profile", None)
                    result = {"motion_profile": current or "cinematic"}
                else:
                    raise ValueError("ui_settings action must be set_motion_profile or get_motion_profile")

            elif name == "desktop_control":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: desktop_control(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "code_helper":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: code_helper(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "dev_agent":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: dev_agent(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "agent_task":
                from agent.task_queue import get_queue, TaskPriority
                priority_map = {"low": TaskPriority.LOW, "normal": TaskPriority.NORMAL, "high": TaskPriority.HIGH}
                priority = priority_map.get(args.get("priority", "normal").lower(), TaskPriority.NORMAL)
                goal = str(args.get("goal", "")).strip()
                if not goal:
                    raise ValueError("agent_task requires a non-empty goal")

                def _on_task_complete(task_id: str, task_result: str):
                    self._write_log(f"TASK[{task_id}] done: {str(task_result)[:160]}")

                def _on_task_progress(task_id: str, progress: str):
                    self._write_log(f"TASK[{task_id}] {progress[:180]}")

                q = get_queue()
                q.set_max_concurrent(max(2, int(self._perf_profile.get("task_concurrency", 4))))
                task_id = q.submit(
                    goal=goal,
                    priority=priority,
                    speak=self.speak,
                    on_progress=_on_task_progress,
                    on_complete=_on_task_complete,
                )
                result   = f"Task started (ID: {task_id})."

            elif name == "task_status":
                from agent.task_queue import get_queue
                q = get_queue()
                task_id = str(args.get("task_id", "")).strip()
                if task_id:
                    st = q.get_status(task_id)
                    if st is None:
                        result = {"error": f"Task '{task_id}' not found", "task_id": task_id}
                    else:
                        result = st
                else:
                    result = q.get_overview()

            elif name == "task_cancel":
                from agent.task_queue import get_queue
                task_id = str(args.get("task_id", "")).strip()
                if not task_id:
                    raise ValueError("task_cancel requires task_id")
                ok = get_queue().cancel(task_id)
                result = {"task_id": task_id, "cancelled": ok}

            elif name == "task_queue_config":
                from agent.task_queue import get_queue
                max_concurrent = int(args.get("max_concurrent", 3))
                applied = get_queue().set_max_concurrent(max_concurrent)
                result = {"max_concurrent": applied}

            elif name == "performance_mode":
                action = str(args.get("action", "")).strip().lower()
                if action == "set":
                    mode = str(args.get("mode", "")).strip().lower()
                    if not mode:
                        raise ValueError("performance_mode set requires mode")
                    result = self._apply_performance_mode(mode, persist=True)
                elif action == "get":
                    result = {
                        "mode": self.performance_mode,
                        "profile": {
                            "listen_poll_interval": self._perf_profile["listen_poll_interval"],
                            "playback_poll_timeout": self._perf_profile["playback_poll_timeout"],
                            "reconnect_delay": self._perf_profile["reconnect_delay"],
                            "audio_queue_maxsize": self._perf_profile["audio_queue_maxsize"],
                            "out_queue_maxsize": self._perf_profile["out_queue_maxsize"],
                            "task_concurrency": self._perf_profile["task_concurrency"],
                        },
                    }
                else:
                    raise ValueError("performance_mode action must be set or get")

            elif name == "voice_mimic":
                action = str(args.get("action", "")).strip().lower()
                if action == "set":
                    if "enabled" not in args:
                        raise ValueError("voice_mimic set requires enabled")
                    self.voice_mimic_enabled = bool(args.get("enabled"))
                    if "intensity" in args and args.get("intensity") is not None:
                        raw_intensity = args.get("intensity")
                        self.voice_mimic_intensity = max(0, min(100, int(cast(Any, raw_intensity))))
                    _save_runtime_config({
                        "voice_mimic_enabled": self.voice_mimic_enabled,
                        "voice_mimic_intensity": self.voice_mimic_intensity,
                    })
                    result = {
                        "enabled": self.voice_mimic_enabled,
                        "intensity": self.voice_mimic_intensity,
                    }
                elif action == "get":
                    result = {
                        "enabled": self.voice_mimic_enabled,
                        "intensity": self.voice_mimic_intensity,
                        "style": self._last_user_style,
                    }
                else:
                    raise ValueError("voice_mimic action must be set or get")

            elif name == "web_search":
                query = str(args.get("query", "")).strip()
                media_future = (
                    loop.run_in_executor(
                        TOOL_EXECUTOR,
                        lambda: multimedia_search_results(query),
                    )
                    if query and str(args.get("mode", "search")).lower() != "compare"
                    else None
                )
                if media_future is not None:
                    def display_results_when_ready(future):
                        try:
                            self.ui.display_search_results(future.result())
                        except Exception as exc:
                            print(f"[NALA] Search result display unavailable: {exc}")

                    media_future.add_done_callback(display_results_when_ready)

                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: web_search_action(
                        parameters=args,
                        player=self.ui,
                        executor=TOOL_EXECUTOR,
                    ),
                )
                result = r or "Done."
            elif name == "research":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: research_action(parameters=args, player=self.ui))
                result = r or "Done."
            elif name == "dove_market_intelligence":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: dove_market_intelligence(parameters=args, player=self.ui))
                result = r or "Done."
            elif name == "financial_advisor":
                result = financial_advisor_agent(parameters=args, player=self.ui, speak=self.speak)
            elif name == "make_money_online":
                if args.get("autonomous"):
                    result = generate_autonomous_money_workflow(
                        goal=args.get("goal"),
                        skills=args.get("skills"),
                        budget=args.get("budget"),
                        timeframe=args.get("timeframe"),
                        available_hours=args.get("available_hours"),
                        output_path=args.get("output_path"),
                    )
                else:
                    result = generate_income_workflow(
                        goal=args.get("goal"),
                        skills=args.get("skills"),
                        budget=args.get("budget"),
                        timeframe=args.get("timeframe"),
                        available_hours=args.get("available_hours"),
                        output_path=args.get("output_path"),
                    )
            elif name == "file_processor":
                if not args.get("file_path") and self.ui.current_file:
                    args["file_path"] = self.ui.current_file
                r = await loop.run_in_executor(
                    TOOL_EXECUTOR,
                    lambda: file_processor(parameters=args, player=self.ui, speak=self.speak)
                )
                result = r or "Done."

            elif name == "computer_control":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: computer_control(parameters=args, player=self.ui))
                result = r or "Done."

            elif name == "game_updater":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: game_updater(parameters=args, player=self.ui, speak=self.speak))
                result = r or "Done."

            elif name == "flight_finder":
                r = await loop.run_in_executor(TOOL_EXECUTOR, lambda: flight_finder(parameters=args, player=self.ui))
                result = r or "Done."

            elif name in {"shutdown_nala"}:
                self._write_log("SYS: NALA shutting down.")
                self.speak("Goodbye. I’m signing off now.")
                def _shutdown():
                    import os
                    os._exit(0)
                threading.Thread(target=_shutdown, daemon=True).start()

            else:
                result = f"Unknown tool: {name}"

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            self.speak_error(name, str(e))
            self._write_log(f"WORKING: {name} failed - {str(e)[:120]}")

        source_evidence = _source_evidence(name, result)
        display_sources = getattr(self.ui, "display_sources", None)
        if source_evidence and callable(display_sources):
            previous_sources = self._current_turn_sources.splitlines()
            added_sources = [
                line for line in source_evidence.splitlines()
                if line not in previous_sources
            ]
            if added_sources:
                self._current_turn_sources = "\n".join(
                    [*previous_sources, *added_sources]
                )
            display_sources(source_evidence)

        if not self.ui.muted:
            self._set_state("LISTENING")

        self._write_log(f"WORKING: {name} completed")

        print(f"[NALA] 📤 {name} → {str(result)[:80]}")
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result}
        )

    async def _send_realtime(self):
        try:
            while True:
                self._check_reconnect_requested()
                msg = await self.out_queue.get()
                self._mark_activity()
                await self.session.send_realtime_input(media=msg)
        except asyncio.CancelledError:
            raise
        except ReconnectRequested:
            return
        except Exception as e:
            self._request_reconnect(f"send_realtime failed: {type(e).__name__}")
            raise

    async def _listen_audio(self):
        if not self.audio_available:
            print("[NALA] ⚠️ Mic disabled: sounddevice is not available.")
            return

        audio_module = sd
        if audio_module is None:
            print("[NALA] ⚠️ Mic disabled: sounddevice is not available.")
            return

        print("[NALA] 🎤 Mic started")
        loop = asyncio.get_event_loop()
        self._microphone_queue = asyncio.Queue(maxsize=12_000)

        def _enqueue(data: bytes):
            microphone_queue = self._microphone_queue
            if microphone_queue is None:
                return
            try:
                microphone_queue.put_nowait(data)
            except asyncio.QueueFull:
                if not self._microphone_queue_full:
                    print("[NALA] ⚠️ Voice verification queue full; microphone frame dropped.")
                    self._microphone_queue_full = True
            else:
                self._microphone_queue_full = False

        def callback(indata, frames, time_info, status):
            with self._speaking_lock:
                nala_speaking = self._is_speaking
            if nala_speaking or self.ui.muted:
                return
            data = indata.tobytes()
            if self._voice_enrollment_active.is_set():
                with self._voice_enrollment_audio_lock:
                    self._voice_enrollment_chunks.append(data)
                    self._voice_enrollment_bytes += len(data)
                    captured_bytes = self._voice_enrollment_bytes
                if captured_bytes >= 15 * SEND_SAMPLE_RATE * 2:
                    self._voice_enrollment_done.set()
                return
            self._mark_activity()
            loop.call_soon_threadsafe(_enqueue, data)

        try:
            with audio_module.InputStream(
                samplerate=SEND_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
                blocksize=CHUNK_SIZE,
                callback=callback,
            ):
                print("[NALA] 🎤 Mic stream open")
                while True:
                    self._check_reconnect_requested()
                    await asyncio.sleep(float(self._get_perf("listen_poll_interval", LISTEN_POLL_INTERVAL)))
        except asyncio.CancelledError:
            raise
        except ReconnectRequested:
            return
        except Exception as e:
            self._request_reconnect(f"microphone failed: {type(e).__name__}")
            print(f"[NALA] ❌ Mic: {e}")
            raise

    async def _filter_microphone(self) -> None:
        microphone_queue = self._microphone_queue
        while microphone_queue is None:
            await asyncio.sleep(0.01)
            microphone_queue = self._microphone_queue
        vad = webrtcvad.Vad(2)
        pre_roll: deque[bytes] = deque(maxlen=20)
        utterance: list[bytes] = []
        speech_run = 0
        speech_frames = 0
        silence_frames = 0

        while True:
            self._check_reconnect_requested()
            frame = await microphone_queue.get()
            if self._voice_gate_reset.is_set() or not self._voiceprint:
                pre_roll.clear()
                utterance.clear()
                speech_run = 0
                speech_frames = 0
                silence_frames = 0
                self._voice_gate_reset.clear()
                continue
            if len(frame) != CHUNK_SIZE * 2:
                self._write_log("VOICE: Dropped a malformed microphone audio frame.")
                continue
            has_speech = vad.is_speech(frame, SEND_SAMPLE_RATE)

            if not utterance:
                pre_roll.append(frame)
                speech_run = speech_run + 1 if has_speech else 0
                if speech_run < 3:
                    continue
                utterance = list(pre_roll)
                speech_frames = speech_run
                silence_frames = 0
                continue

            utterance.append(frame)
            if has_speech:
                speech_frames += 1
                silence_frames = 0
            else:
                silence_frames += 1

            if silence_frames >= 45 or len(utterance) >= 3000:
                if speech_frames >= 30:
                    await self._verify_and_forward_utterance(utterance)
                pre_roll.clear()
                utterance = []
                speech_run = 0
                speech_frames = 0
                silence_frames = 0

    async def _verify_and_forward_utterance(self, frames: list[bytes]) -> None:
        voiceprint = self._voiceprint
        if not voiceprint:
            return
        pcm_audio = b"".join(frames)
        try:
            matched = await asyncio.to_thread(
                matches_enrolled_voice,
                pcm_audio,
                voiceprint,
            )
        except (VoiceIdentityError, ValueError) as exc:
            self._write_log(f"VOICE: Verification failed; microphone turn blocked. {exc}")
            return
        if not matched or self._voiceprint != voiceprint:
            self._write_log("VOICE: Speaker not recognized; microphone turn ignored.")
            return

        self._write_log("VOICE: Enrolled speaker verified.")
        for frame in frames:
            await self.out_queue.put({"data": frame, "mime_type": "audio/pcm"})
            await asyncio.sleep(CHUNK_SIZE / SEND_SAMPLE_RATE)

    async def _receive_audio(self):
        print("[NALA] 👂 Recv started")
        out_buf, in_buf, audio_turn = [], [], []

        try:
            while True:
                self._check_reconnect_requested()
                async for response in self.session.receive():
                    self._mark_activity()

                    if response.data:
                        if self._turn_done_event and self._turn_done_event.is_set():
                            self._turn_done_event.clear()
                        audio_turn.append(response.data)

                    if response.server_content:
                        sc = response.server_content

                        if sc.output_transcription and sc.output_transcription.text:
                            txt = _clean_transcript(sc.output_transcription.text)
                            if txt:
                                out_buf.append(txt)

                        if sc.input_transcription and sc.input_transcription.text:
                            txt = _clean_transcript(sc.input_transcription.text)
                            if txt:
                                if not in_buf:
                                    self._current_turn_sources = ""
                                in_buf.append(txt)

                        if sc.turn_complete:
                            full_in = " ".join(in_buf).strip()
                            if full_in:
                                self._write_log(f"You: {full_in}")
                                self._remember_interaction("user", full_in, "voice")
                            in_buf = []

                            full_out = " ".join(out_buf).strip()
                            if full_out:
                                await self._display_answer_before_playback(full_out)
                                self._remember_interaction("assistant", full_out, "voice")
                            out_buf = []

                            for chunk in audio_turn:
                                await self.audio_in_queue.put(chunk)
                            audio_turn.clear()
                            if self._turn_done_event:
                                self._turn_done_event.set()

                    if response.tool_call:
                        fn_responses = []
                        for fc in (response.tool_call.function_calls or []):
                            print(f"[NALA] 📞 {fc.name}")
                            fr = await self._execute_tool(fc)
                            fn_responses.append(fr)
                        try:
                            await self.session.send_tool_response(function_responses=fn_responses)
                        except Exception as tool_exc:
                            self._request_reconnect(f"tool response failed: {type(tool_exc).__name__}")
                            raise
        except asyncio.CancelledError:
            raise
        except ReconnectRequested:
            return
        except Exception as e:
            self._request_reconnect(f"receive loop failed: {type(e).__name__}")
            print(f"[NALA] ❌ Recv: {e}")
            traceback.print_exc()
            raise

    def _playback_worker(self):
        """
        Dedicated OS thread that owns the output audio stream and just
        blocks on stream.write(). No asyncio, no thread-pool task spawned
        per chunk — this is the tight, low-jitter path.
        """
        if not self.audio_available:
            print("[NALA] ⚠️ Playback disabled: sounddevice is not available.")
            return

        audio_module = sd
        if audio_module is None:
            print("[NALA] ⚠️ Playback disabled: sounddevice is not available.")
            return

        stream = audio_module.RawOutputStream(
            samplerate=RECEIVE_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
            blocksize=CHUNK_SIZE,
        )
        stream.start()
        print("[NALA] 🔊 Playback thread started")
        try:
            while True:
                chunk = self._pcm_out.get()
                if chunk is None:  # sentinel: stop signal
                    break
                stream.write(chunk)
        finally:
            stream.stop()
            stream.close()

    async def _play_audio(self):
        """
        Pulls decoded PCM off audio_in_queue (asyncio) and hands it to the
        dedicated playback thread via a plain queue.Queue. Speaking-state
        flips are still driven from here since that's cheap/non-blocking.
        """
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        self.audio_in_queue.get(),
                        timeout=float(self._get_perf("playback_poll_timeout", PLAYBACK_POLL_TIMEOUT))
                    )
                except asyncio.TimeoutError:
                    if (
                        self._turn_done_event
                        and self._turn_done_event.is_set()
                        and self.audio_in_queue.empty()
                    ):
                        self.set_speaking(False)
                        self._turn_done_event.clear()
                    continue
                self._mark_activity()
                self.set_speaking(True)
                self._pcm_out.put(chunk)
        except asyncio.CancelledError:
            raise
        except ReconnectRequested:
            return
        except Exception as e:
            self._request_reconnect(f"playback failed: {type(e).__name__}")
            print(f"[NALA] ❌ Play: {e}")
            raise
        finally:
            self.set_speaking(False)

    async def _watchdog_loop(self) -> None:
        try:
            while True:
                self._check_reconnect_requested()
                if time.monotonic() - self._last_activity_at >= self._recovery_timeout_s:
                    self._request_reconnect("inactivity watchdog")
                    return
                await asyncio.sleep(0.75)
        except asyncio.CancelledError:
            raise
        except ReconnectRequested:
            return
        except Exception as e:
            self._request_reconnect(f"watchdog failed: {type(e).__name__}")
            raise

    async def _self_heal_loop(self) -> None:
        while True:
            await asyncio.sleep(1.5)
            if not self.session:
                continue
            if self._reconnect_requested:
                self._recovery_failures += 1
                if self._recovery_failures >= self._max_recovery_failures:
                    print("[NALA] 🛠️ Recovery threshold reached; forcing a fresh reconnect")
                    self._request_reconnect("recovery threshold reached")
                continue
            if time.monotonic() - self._last_activity_at >= self._recovery_timeout_s:
                self._recovery_failures += 1
                self._request_reconnect("stalled session")

    def _remember_news_headline(self, headline: str) -> bool:
        key = " ".join(headline.casefold().split())
        if not key or key in self._news_seen_headlines:
            return False
        if len(self._news_headline_order) == self._news_headline_order.maxlen:
            self._news_seen_headlines.discard(self._news_headline_order[0])
        self._news_headline_order.append(key)
        self._news_seen_headlines.add(key)
        return True

    async def _news_monitor_loop(self) -> None:
        self._write_log("SYS: Global news monitoring is active; checking hourly while NALA is running.")
        while True:
            wait_seconds = NEWS_MONITOR_INTERVAL_SECONDS - (
                time.monotonic() - self._news_last_checked_at
            )
            if wait_seconds > 0:
                await asyncio.sleep(wait_seconds)
            self._news_last_checked_at = time.monotonic()

            try:
                report = await asyncio.to_thread(
                    news_report,
                    {"query": "latest major global news", "count": 5},
                )
                report_sections = re.split(r"(?m)(?=^\d+\.\s+)", report)
                fresh_sections = []
                for section in report_sections:
                    match = re.match(r"\d+\.\s+(.+)", section.strip())
                    if match and self._remember_news_headline(match.group(1)):
                        fresh_sections.append(section.strip())

                if fresh_sections:
                    findings = "\n\n".join(fresh_sections)
                    briefing = await asyncio.to_thread(
                        summarize_research_findings,
                        "new major global news and practical responses",
                        findings,
                    )
                    self._write_log(f"NEWS BRIEFING: {briefing}")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                print(f"[NALA] News monitoring failed: {exc}")
                self._write_log("SYS: News check failed; NALA will retry in about an hour.")

    async def _wait_for_session_tasks(self, session_tasks: list[asyncio.Task]) -> None:
        try:
            while True:
                if self._reconnect_requested:
                    return
                done, _ = await asyncio.wait(session_tasks, timeout=0.2, return_when=asyncio.FIRST_COMPLETED)
                if self._reconnect_requested:
                    return
                if not done:
                    continue
                for task in done:
                    if task.cancelled():
                        continue
                    try:
                        await task
                    except ReconnectRequested:
                        return
                    except Exception as exc:
                        raise exc
        finally:
            for task in session_tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*session_tasks, return_exceptions=True)

    def _build_session_tasks(self) -> list[asyncio.Task]:
        session_tasks = [
            asyncio.create_task(self._send_realtime()),
            asyncio.create_task(self._receive_audio()),
            asyncio.create_task(self._adaptive_performance_tuner()),
            asyncio.create_task(self._watchdog_loop()),
            asyncio.create_task(self._self_heal_loop()),
            asyncio.create_task(self._news_monitor_loop()),
        ]
        if self.audio_available:
            session_tasks.extend([
                asyncio.create_task(self._listen_audio()),
                asyncio.create_task(self._filter_microphone()),
                asyncio.create_task(self._play_audio()),
            ])
        else:
            print("[NALA] ⚠️ Skipping audio capture/playback tasks because the backend is unavailable.")
        return session_tasks

    async def run(self) -> bool:
        api_key = _get_api_key()
        if not api_key:
            self._set_state("OFFLINE")
            self._write_log("SYS: No valid Gemini API key configured. Please provide a real key in the setup dialog.")
            print("[NALA] ⚠️ No valid Gemini API key configured. Please provide a real key before starting.")
            return False

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"}
        )

        attempt = 0
        while True:
            try:
                print("[NALA] 🔌 Connecting...")
                self._set_state("THINKING")

                config = self._build_config(use_audio=True)
                try:
                    async with (
                        client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                        asyncio.TaskGroup() as tg,
                    ):
                        self._reconnect_requested = False
                        self.session = session
                        self._loop = asyncio.get_event_loop()
                        self.audio_in_queue = asyncio.Queue(maxsize=int(self._get_perf("audio_queue_maxsize", 128)))
                        self.out_queue = asyncio.Queue(maxsize=int(self._get_perf("out_queue_maxsize", 24)))
                        self._turn_done_event = asyncio.Event()
                        await self._speech_queue.start(self._send_speech_text)

                        print("[NALA] ✅ Connected.")
                        self._set_state("LISTENING")
                        self._write_log("SYS: NALA online.")
                        self._mark_activity()

                        session_tasks = self._build_session_tasks()
                        await self._wait_for_session_tasks(session_tasks)
                except Exception as e:
                    if not _is_audio_model_unsupported_error(e):
                        raise

                    print("[NALA] ⚠️ Audio model rejected audio; retrying in text-only mode.")
                    config = self._build_config(use_audio=False)
                    async with (
                        client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                        asyncio.TaskGroup() as tg,
                    ):
                        self._reconnect_requested = False
                        self.session = session
                        self._loop = asyncio.get_event_loop()
                        self.audio_in_queue = asyncio.Queue(maxsize=int(self._get_perf("audio_queue_maxsize", 128)))
                        self.out_queue = asyncio.Queue(maxsize=int(self._get_perf("out_queue_maxsize", 24)))
                        self._turn_done_event = asyncio.Event()
                        await self._speech_queue.start(self._send_speech_text)

                        print("[NALA] ✅ Connected in text-only mode.")
                        self._set_state("LISTENING")
                        self._write_log("SYS: NALA online in text-only mode.")
                        self._mark_activity()

                        session_tasks = self._build_session_tasks()
                        await self._wait_for_session_tasks(session_tasks)

            except Exception as e:
                self.session = None
                self._loop = None
                if is_authentication_error(e):
                    self._set_state("OFFLINE")
                    self._write_log(
                        "SYS: Gemini rejected the API key. Open AI settings, replace "
                        "the Gemini key, and save; NALA will reconnect when it changes."
                    )
                    print(
                        "[NALA] ⛔ Gemini rejected the configured API key; "
                        "waiting for a replacement in AI settings."
                    )
                    request_key_update = getattr(self.ui, "request_api_key_update", None)
                    if callable(request_key_update):
                        request_key_update()
                    api_key = await wait_for_replacement_api_key(
                        api_key,
                        lambda: _get_api_key(silent=True),
                    )
                    client = genai.Client(
                        api_key=api_key,
                        http_options={"api_version": "v1beta"},
                    )
                    attempt = 0
                    self._write_log("SYS: Updated Gemini key detected. Reconnecting.")
                    continue

                print(f"[NALA] ⚠️ {e}")
                traceback.print_exc()
                self._recovery_failures += 1
                if self._recovery_failures >= self._max_recovery_failures:
                    self._write_log("SYS: Auto-recovery threshold reached. Reconnecting with a fresh session.")
                reconnect_delay, reason = _get_reconnect_delay(e, float(self._get_perf("reconnect_delay", 0.35)), attempt)
                attempt += 1
                if _should_exit_after_connection_failure(e, attempt):
                    self._set_state("OFFLINE")
                    self._write_log("SYS: Live connection unavailable. Exiting.")
                    print(f"[NALA] ⛔ Exiting after {attempt} failed connection attempts.")
                    return False
                print(f"[NALA] 🔄 Reconnecting in {reconnect_delay:.2f}s... ({reason})")
                await asyncio.sleep(reconnect_delay)
                continue

            self.set_speaking(False)
            if getattr(self, "_speech_queue", None) is not None:
                try:
                    await self._speech_queue.close()
                except Exception as exc:
                    print(f"[DEBUG] Failed to close speech queue: {exc}")
            self._set_state("THINKING")
            self.session = None
            self._loop = None
            reconnect_delay, reason = _get_reconnect_delay(RuntimeError("session closed"), float(self._get_perf("reconnect_delay", 0.35)), attempt)
            attempt += 1
            print(f"[NALA] 🔄 Reconnecting in {reconnect_delay:.2f}s... ({reason})")
            await asyncio.sleep(reconnect_delay)

def main():
    ui = NALAUi("face.png")

    def runner():
        ui.wait_for_api_key()
        try:
            warmup_session()
        except Exception as exc:
            print(f"[NALA] ⚠️ Vision warmup failed: {exc}")
        threading.Thread(target=_prewarm_agents, daemon=True, name="nala-prewarm").start()
        nala = NALALive(ui)

        def keep_alive():
            if getattr(nala, "_loop", None) is None:
                return
            if getattr(nala, "session", None) is None:
                return

        monitor = BotHealthMonitor("nala-main", keep_alive)
        monitor.start()
        try:
            should_exit = asyncio.run(nala.run())
            if should_exit is False:
                try:
                    if hasattr(ui.root, "after"):
                        ui.root.after(0, ui.root.quit)
                    else:
                        ui.root.quit()
                except Exception as exc:
                    print(f"[DEBUG] Failed to quit UI: {exc}")
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")
        finally:
            monitor.stop()

    threading.Thread(target=runner, daemon=True).start()
    ui.root.mainloop()

if __name__ == "__main__":
    main()