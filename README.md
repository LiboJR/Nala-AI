# E.D.I.T.H. — Working Prototype

Built from your `E.D.I.T.H. System Specification` PDF. The spec covers ten
modules including satellite intelligence, drone integration, and smart
glasses — genuinely a multi-month build. This prototype implements the
core loop for real (you can talk to it, it remembers things, it reads
files, it does enrolled-only face recognition) and wires the rest as clean
extension points, per the spec's own "Future Expansion Framework" section.

## What's actually working

| Module (spec #) | Status | File |
|---|---|---|
| 1. Conversational Intelligence | **Real** — Gemini Live, function calling | `voice_pipeline.py` |
| 2. Voice Interaction | **Real** — wake word on streaming transcript, edge-tts | `voice_pipeline.py`, `tts_engine.py` |
| 3. Facial Recognition | **Real**, enrolled-only | `vision_module.py` |
| 4. Computer Vision | **Partial** — OCR + face detection real; object detection stubbed for optional YOLO | `vision_module.py` |
| 5. Satellite Intelligence | **Stub** — deliberately out of scope for a prototype; needs Sentinel Hub/Earth Engine API keys and a real UI | — |
| 6. Long-Term Memory | **Real** — SQLite, 5 categories from the spec | `memory.py` |
| 7. Personal Command Center | **Real** — Tkinter HUD, your existing palette/tick-loop pattern | `hud.py` |
| 8. Research & Intelligence | **Not built** — this is really "give the model web_search + a report template," easy to add once the core loop is solid | — |
| 9. File Intelligence | **Real** — PDF/DOCX/XLSX/CSV/TXT/JSON | `file_intel.py` |
| 10. Future Expansion | Tool-registry pattern in `voice_pipeline.py` (`build_tool_registry`) makes adding drone/smart-home/IoT tools a matter of writing a function + a schema entry, not a redesign | — |

## Setup

```bash
pip install -r requirements.txt
export GEMINI_API_KEY="your-key-here"
python main.py
```

On Linux, Tkinter may need: `sudo apt install python3-tk`

## Architecture notes (matches your Mark-XXXIX conventions)

- **Audio always streams** to Gemini Live; wake word is detected on
  `input_transcription` fragments, not `turn_complete` — same reasoning as
  your existing build (waiting for turn_complete makes wake feel laggy).
- **Drop-oldest queue** (`_out_q.full()` → `get_nowait()` → `put_nowait()`)
  in `voice_pipeline.py` prevents the websocket keepalive cascade you hit
  before.
- **`array`-based RMS**, not `audioop` (removed in Python 3.13+).
- **Single master tick loop** in the HUD (`_schedule_tick`), not competing
  `root.after()` chains.
- **`edge-tts` + `sounddevice`**, not raw PyAudio/pyttsx3.
- Model name is `gemini-2.5-flash-native-audio-preview-09-2025` for Live /
  `gemini-2.5-flash` for text — check the Gemini docs for the current Live
  model string before you ship, these rotate.

## Face recognition — the hard rule is in the code, not just the docs

`vision_module.py`'s `FaceRecognitionModule` has no code path to any
external or private database. `identify()` only ever returns a name for
faces you explicitly enrolled via `enroll_face(name, frame)`; everyone
else comes back `"unknown"`. If you extend this, keep that property —
don't wire in a lookup against anything the user didn't personally add.

## Reasonable next steps, in order

1. Get the voice loop talking end-to-end with your Gemini key (this is the
   part most worth testing first — everything else hangs off it).
2. Add `file_intel` and `vision_module` functions into the tool registry
   in `voice_pipeline.py` so EDITH can act on files/faces by voice, not
   just via direct function calls.
3. Decide whether this converges with Mark-XXXIX or stays a separate
   build — the module boundaries here (`memory.py`, `voice_pipeline.py`,
   `hud.py`) are intentionally close to your existing file layout to make
   that merge easier if you want it later.
4. Satellite/drone/IoT modules: build them as new files that export a
   small set of functions + tool schema entries, same shape as
   `file_intel.py`. Nothing else needs to change.
