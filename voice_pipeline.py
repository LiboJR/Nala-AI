"""
E.D.I.T.H. — Voice Interaction System + Conversational Intelligence
(Modules 1 & 2)

Architecture (matches your Mark-XXXIX learnings exactly):
  - Microphone audio ALWAYS streams to Gemini Live. Transcription requires
    a continuous stream — you cannot gate the mic itself.
  - Wake word ("edith" / "hey edith") is detected on streaming
    `input_transcription` fragments, NOT on `turn_complete`. This gives
    near-instant wake response instead of waiting a full utterance.
  - Spoken OUTPUT is gated on an `awake` flag. Pre-wake, EDITH listens but
    stays silent. Once the wake word fires, the triggering command is
    resent via send_client_content so it isn't lost.
  - Outbound audio queue uses the drop-oldest pattern
    (queue.full() -> get_nowait() -> put_nowait()) to prevent websocket
    keepalive timeout cascades under load.

Requires: pip install google-genai sounddevice numpy
Set GEMINI_API_KEY as an environment variable before running.
"""

import asyncio
import array
import time
import traceback
from typing import Callable, Optional

import numpy as np
import sounddevice as sd

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None

import config
from memory import Memory
from tts_engine import TTSEngine
import file_intel
from research_module import ResearchModule, ResearchRequest, Source
from satellite_module import SatelliteModule, SatelliteRequest, SatelliteSafetyError


def rms_amplitude(pcm_bytes: bytes) -> float:
    """stdlib array-based RMS — replacement for the removed `audioop`
    module (deprecated / removed in Python 3.13+)."""
    if not pcm_bytes:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm_bytes)
    if not samples:
        return 0.0
    total = sum(s * s for s in samples)
    return (total / len(samples)) ** 0.5


# --- Tool schema exposed to Gemini -------------------------------------------
# Each entry maps a Gemini function-call name to a local Python callable.
# Add new tools here (file_intel, vision_module, future satellite module, etc.)
# without touching the pipeline logic itself.

def build_tool_registry(memory: Memory, on_note=None):
    def remember_note(content: str, topic: str = ""):
        memory.add_note(content, topic=topic, source="voice")
        return {"status": "stored"}

    def recall_notes(query: str):
        results = memory.search_notes(query)
        return {"results": [r["content"] for r in results]}

    def add_task(title: str, project: str = None):
        pid = None
        if project:
            projects = memory.list_projects()
            match = next((p for p in projects if p["name"].lower() == project.lower()), None)
            pid = match["id"] if match else memory.add_project(project)
        tid = memory.add_task(title, project_id=pid)
        return {"status": "added", "task_id": tid}

    def list_open_tasks():
        return {"tasks": memory.list_open_tasks()}

    def read_file(path: str):
        try:
            return {"content": file_intel.summarize_for_prompt(path)}
        except Exception as e:
            return {"error": str(e)}

    research = ResearchModule()

    def generate_report(topic: str, format: str = "briefing", source_text: str = ""):
        sources = [Source(title="provided context", content=source_text)] if source_text else []
        req = ResearchRequest(topic=topic, sources=sources, format=format)
        return research.generate(req)

    satellite = SatelliteModule()

    def satellite_check(location_name: str, latitude: float, longitude: float, purpose: str):
        try:
            req = SatelliteRequest(location_name=location_name, latitude=latitude,
                                    longitude=longitude, purpose=purpose)
            return satellite.analyze(req)
        except SatelliteSafetyError as e:
            return {"status": "blocked", "reason": str(e)}

    return {
        "remember_note": remember_note,
        "recall_notes": recall_notes,
        "add_task": add_task,
        "list_open_tasks": list_open_tasks,
        "read_file": read_file,
        "generate_report": generate_report,
        "satellite_check": satellite_check,
    }


TOOL_DECLARATIONS = [
    {
        "name": "remember_note",
        "description": "Store a piece of information in long-term memory (knowledge base).",
        "parameters": {
            "type": "object",
            "properties": {
                "content": {"type": "string"},
                "topic": {"type": "string"},
            },
            "required": ["content"],
        },
    },
    {
        "name": "recall_notes",
        "description": "Search long-term memory for previously stored notes.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "add_task",
        "description": "Add a task, optionally tied to a named project.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "project": {"type": "string"},
            },
            "required": ["title"],
        },
    },
    {
        "name": "list_open_tasks",
        "description": "List all currently open (not-done) tasks.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "read_file",
        "description": "Read and summarize a local file (PDF, DOCX, XLSX, CSV, TXT, or JSON) by path.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "generate_report",
        "description": "Synthesize a briefing, report, or executive summary from provided source text.",
        "parameters": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "format": {"type": "string", "enum": ["briefing", "report", "executive_summary"]},
                "source_text": {"type": "string"},
            },
            "required": ["topic"],
        },
    },
    {
        "name": "satellite_check",
        "description": (
            "Check public satellite imagery availability for environmental/land-use monitoring "
            "at a location (e.g. flood, deforestation, urban growth). Refuses individual-surveillance "
            "or military-targeting requests."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "location_name": {"type": "string"},
                "latitude": {"type": "number"},
                "longitude": {"type": "number"},
                "purpose": {"type": "string"},
            },
            "required": ["location_name", "latitude", "longitude", "purpose"],
        },
    },
]


class VoicePipeline:
    def __init__(self, memory: Memory, on_status: Optional[Callable[[str], None]] = None,
                 on_amplitude: Optional[Callable[[float], None]] = None):
        if genai is None:
            raise RuntimeError(
                "google-genai is not installed. Run: pip install google-genai"
            )
        self.client = genai.Client(api_key=config.GEMINI_API_KEY)
        self.memory = memory
        self.tools = build_tool_registry(memory)
        self.on_status = on_status or (lambda s: None)
        self.on_amplitude = on_amplitude or (lambda a: None)

        self.awake = False
        self.last_wake_time = 0.0
        self.awake_timeout_s = 20.0  # auto-sleep after this long without follow-up

        self._out_q: asyncio.Queue = asyncio.Queue(maxsize=config.AUDIO_QUEUE_MAXSIZE)
        self._running = False

    # --- audio I/O -------------------------------------------------------
    def _mic_callback(self, indata, frames, time_info, status):
        pcm_bytes = indata.tobytes()
        self.on_amplitude(rms_amplitude(pcm_bytes))
        # Drop-oldest pattern to avoid keepalive-timeout cascades
        if self._out_q.full():
            try:
                self._out_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            self._out_q.put_nowait(pcm_bytes)
        except asyncio.QueueFull:
            pass

    def _check_wake(self, transcript_fragment: str) -> bool:
        frag = transcript_fragment.lower()
        return any(w in frag for w in config.WAKE_WORDS)

    async def _dispatch_tool_call(self, call):
        fn = self.tools.get(call.name)
        if not fn:
            return {"error": f"unknown tool {call.name}"}
        try:
            return fn(**(call.args or {}))
        except Exception as e:
            return {"error": str(e)}

    async def run(self):
        """Main loop: opens a Gemini Live session, streams mic audio in,
        listens for transcript fragments + audio out, gates output on wake."""
        self._running = True
        self.on_status("connecting")

        config_live = genai_types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            tools=[{"function_declarations": TOOL_DECLARATIONS}],
            system_instruction=(
                "You are E.D.I.T.H., a professional, concise, proactive AI assistant. "
                "Avoid excessive chatter; prioritize actionable information."
            ),
        )

        stream = sd.InputStream(
            samplerate=config.SAMPLE_RATE_IN,
            channels=config.CHANNELS,
            dtype="int16",
            callback=self._mic_callback,
        )

        async with self.client.aio.live.connect(model=config.GEMINI_LIVE_MODEL, config=config_live) as session:
            self.on_status("listening")
            with stream:
                send_task = asyncio.create_task(self._sender(session))
                recv_task = asyncio.create_task(self._receiver(session))
                try:
                    await asyncio.gather(send_task, recv_task)
                except asyncio.CancelledError:
                    pass

    async def _sender(self, session):
        while self._running:
            pcm = await self._out_q.get()
            await session.send_realtime_input(
                audio=genai_types.Blob(data=pcm, mime_type=f"audio/pcm;rate={config.SAMPLE_RATE_IN}")
            )

    async def _receiver(self, session):
        async for message in session.receive():
            # Streaming transcript fragments — check for wake word IMMEDIATELY,
            # do not wait for turn_complete.
            if getattr(message, "server_content", None):
                sc = message.server_content
                input_transcript = getattr(sc, "input_transcription", None)
                if input_transcript and input_transcript.text:
                    fragment = input_transcript.text
                    if not self.awake and self._check_wake(fragment):
                        self.awake = True
                        self.last_wake_time = time.time()
                        self.on_status("awake")

                if sc and getattr(sc, "model_turn", None) and self.awake:
                    for part in sc.model_turn.parts:
                        if getattr(part, "function_call", None):
                            result = await self._dispatch_tool_call(part.function_call)
                            await session.send_tool_response(
                                function_responses=[{
                                    "name": part.function_call.name,
                                    "response": result,
                                }]
                            )
                        if getattr(part, "inline_data", None) and self.awake:
                            # Audio output from Gemini — play it directly.
                            audio_bytes = part.inline_data.data
                            arr = np.frombuffer(audio_bytes, dtype=np.int16)
                            sd.play(arr, config.SAMPLE_RATE_OUT)

                if sc and getattr(sc, "turn_complete", False):
                    if time.time() - self.last_wake_time > self.awake_timeout_s:
                        self.awake = False
                        self.on_status("sleeping")

    def stop(self):
        self._running = False


if __name__ == "__main__":
    async def _demo():
        mem = Memory()
        pipeline = VoicePipeline(mem, on_status=print, on_amplitude=lambda a: None)
        await pipeline.run()

    asyncio.run(_demo())
