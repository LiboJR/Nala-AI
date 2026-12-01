"""
Superbrain — Neural Network Deep Analysis & Model Building
Enhanced with N.A.L.A. Voice Layer (Aoede — warm female TTS via edge-tts)

Everything from the original main.py is preserved exactly.
The VoiceReporter wraps log output so the engine speaks its own status
in a soft warm female voice as it runs — training progress, errors,
analysis milestones — all announced aloud without changing any ML logic.

Requirements:
    pip install edge-tts
    (or: pip install pyttsx3  — offline fallback if no internet)
"""

from core.engine import Engine
import os
import argparse
import logging
import threading
import asyncio
from typing import Dict, Any

# ══════════════════════════════════════════════════════════════════
# VOICE LAYER  —  Aoede-style warm female TTS
# Wraps the logger so every significant status line is also spoken.
# Falls back gracefully if TTS is unavailable.
# ══════════════════════════════════════════════════════════════════

class VoiceReporter:
    """
    Lightweight TTS wrapper that speaks log messages in a warm female voice.

    Primary:  edge-tts  (Microsoft neural TTS, requires internet, free)
              Voice: en-US-JennyNeural — closest freely available match
              to Gemini's Aoede: warm, calm, clear female voice.

    Fallback: pyttsx3   (offline, system TTS — lower quality but always works)
    Fallback: silent    (if neither is installed — everything still logs normally)

    Only a subset of messages are spoken to avoid constant interruptions:
    the most meaningful milestones (training start/end, analysis complete,
    errors). Verbose debug lines are skipped.
    """

    # Messages containing these substrings will be spoken aloud
    _SPEAK_TRIGGERS = [
        "initializing", "initialized", "starting", "completed",
        "finished", "error", "warning", "loaded", "loading",
        "training", "analysis", "connected", "output directory",
        "skipping", "not found", "unexpected",
    ]

    def __init__(self, voice: str = "en-US-JennyNeural", rate: str = "+0%",
                 volume: str = "+0%", enabled: bool = True):
        self.voice   = voice
        self.rate    = rate
        self.volume  = volume
        self.enabled = enabled
        self._queue: "asyncio.Queue | None" = None
        self._thread: "threading.Thread | None" = None
        self._method = self._detect_tts()
        if self._method and self.enabled:
            self._start_worker()

    def _detect_tts(self) -> str | None:
        try:
            import edge_tts  # noqa
            return "edge"
        except ImportError:
            pass
        try:
            import pyttsx3  # noqa
            return "pyttsx3"
        except ImportError:
            pass
        return None

    def _start_worker(self):
        """Spin up a background thread with its own event loop for async TTS."""
        import queue as qmod
        self._sync_queue: "qmod.Queue[str | None]" = qmod.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def _worker(self):
        """Background thread: drains the speech queue one utterance at a time."""
        import queue as qmod
        while True:
            text = self._sync_queue.get()
            if text is None:
                break
            try:
                if self._method == "edge":
                    asyncio.run(self._speak_edge(text))
                elif self._method == "pyttsx3":
                    self._speak_pyttsx3(text)
            except Exception:
                pass  # never let TTS crash the ML pipeline

    async def _speak_edge(self, text: str):
        import edge_tts
        import tempfile, subprocess, sys
        tts = edge_tts.Communicate(text, voice=self.voice,
                                    rate=self.rate, volume=self.volume)
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            path = f.name
        await tts.save(path)
        # Play with whatever is available on the platform
        if sys.platform == "win32":
            os.startfile(path)
            import time; time.sleep(max(1, len(text) * 0.055))
        else:
            subprocess.run(["mpg123", "-q", path],
                           capture_output=True, timeout=30)
        try:
            os.unlink(path)
        except Exception:
            pass

    def _speak_pyttsx3(self, text: str):
        import pyttsx3
        engine = pyttsx3.init()
        # Select a female voice if available
        voices = engine.getProperty("voices")
        for v in voices:
            if "female" in v.name.lower() or "zira" in v.name.lower() \
                    or "jenny" in v.name.lower() or "hazel" in v.name.lower():
                engine.setProperty("voice", v.id)
                break
        engine.setProperty("rate", 175)   # slightly slower = warmer feel
        engine.setProperty("volume", 0.9)
        engine.say(text)
        engine.runAndWait()

    def _should_speak(self, message: str) -> bool:
        lower = message.lower()
        return any(t in lower for t in self._SPEAK_TRIGGERS)

    def say(self, message: str):
        """Queue a message to be spoken. Non-blocking."""
        if not self.enabled or not self._method:
            return
        if not self._should_speak(message):
            return
        try:
            self._sync_queue.put_nowait(message)
        except Exception:
            pass

    def shutdown(self):
        if self._thread and self._sync_queue:
            self._sync_queue.put(None)


# ══════════════════════════════════════════════════════════════════
# VOICE-AWARE LOGGER
# Subclasses the standard logging.Logger so every log call also
# triggers speech without any changes to the Engine code.
# ══════════════════════════════════════════════════════════════════

class VoiceLogger(logging.Logger):
    """Standard logger that also speaks important messages."""

    def set_voice(self, reporter: VoiceReporter):
        self._voice = reporter

    def info(self, msg, *args, **kwargs):
        super().info(msg, *args, **kwargs)
        self._maybe_speak(msg, args)

    def warning(self, msg, *args, **kwargs):
        super().warning(msg, *args, **kwargs)
        self._maybe_speak(f"Warning: {msg}", args)

    def error(self, msg, *args, **kwargs):
        super().error(msg, *args, **kwargs)
        self._maybe_speak(f"Error: {msg}", args)

    def _maybe_speak(self, msg, args):
        reporter = getattr(self, "_voice", None)
        if reporter:
            try:
                text = str(msg) % args if args else str(msg)
                reporter.say(text)
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════════
# ORIGINAL CODE — unchanged except logger uses VoiceLogger
# ══════════════════════════════════════════════════════════════════

logging.setLoggerClass(VoiceLogger)
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s - %(levelname)s - %(message)s")
logger: VoiceLogger = logging.getLogger(__name__)  # type: ignore


def parse_arguments() -> argparse.Namespace:
    """
    Parses command-line arguments for the Superbrain project.

    Returns:
        argparse.Namespace: An object containing the parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="Superbrain Project: Neural network deep analysis and model building.")
    parser.add_argument("--dataset", type=str, default="synthetic_brain_data",
                        help="Name of the dataset to use (e.g., 'synthetic_brain_data', 'cifar10').")
    parser.add_argument("--model_config", type=str, default="config/superbrain_model.json",
                        help="Path to the model configuration file (JSON/YAML).")
    parser.add_argument("--analysis_config", type=str, default="config/superbrain_analysis.json",
                        help="Path to the analysis configuration file (JSON/YAML).")
    parser.add_argument("--output_dir", type=str, default="output",
                        help="Directory to save models, logs, and analysis results.")
    parser.add_argument("--device", type=str, default="cuda", choices=["cuda", "cpu"],
                        help="Device to use for training and analysis ('cuda' or 'cpu').")
    parser.add_argument("--epochs", type=int, default=10,
                        help="Number of training epochs.")
    parser.add_argument("--batch_size", type=int, default=64,
                        help="Batch size for training and evaluation.")
    parser.add_argument("--learning_rate", type=float, default=0.001,
                        help="Learning rate for the optimizer.")
    parser.add_argument("--skip_training", action="store_true",
                        help="If set, skip the training phase and proceed directly to analysis.")
    parser.add_argument("--pretrain_path", type=str, default=None,
                        help="Path to a pre-trained model checkpoint.")
    parser.add_argument("--no_voice", action="store_true",
                        help="Disable voice announcements (silent mode).")
    parser.add_argument("--voice", type=str, default="en-US-JennyNeural",
                        help="edge-tts voice name (default: en-US-JennyNeural — warm female).")
    return parser.parse_args()


def main() -> None:
    """
    The main entry point for the Superbrain project.
    Configures and launches the deep analysis and model building processes.
    """
    args = parse_arguments()

    # ── Voice layer ───────────────────────────────────────────────
    voice = VoiceReporter(
        voice=args.voice,
        enabled=not args.no_voice,
    )
    logger.set_voice(voice)  # type: ignore[attr-defined]
    # ─────────────────────────────────────────────────────────────

    os.makedirs(args.output_dir, exist_ok=True)
    logger.info(f"Output directory set to: {os.path.abspath(args.output_dir)}")

    config: Dict[str, Any] = {
        "dataset_name":       args.dataset,
        "model_config_path":  args.model_config,
        "analysis_config_path": args.analysis_config,
        "output_dir":         args.output_dir,
        "device":             args.device,
        "training_epochs":    args.epochs,
        "batch_size":         args.batch_size,
        "learning_rate":      args.learning_rate,
        "skip_training":      args.skip_training,
        "pretrain_path":      args.pretrain_path,
    }

    try:
        logger.info("Initializing Superbrain Engine...")
        engine = Engine(config)
        logger.info("Engine initialized successfully.")

        if not args.skip_training:
            logger.info("Starting model training process...")
            engine.run_training()
            logger.info("Model training completed.")
        elif args.pretrain_path:
            logger.info(
                f"Skipping training. Loading pre-trained model from "
                f"{args.pretrain_path} for analysis.")
        else:
            logger.warning(
                "Skipping training, but no pre-trained model path provided. "
                "Analysis might not be meaningful.")

        logger.info("Starting deep analysis workflow...")
        engine.run_analysis()
        logger.info("Deep analysis completed.")
        logger.info("Superbrain project run finished successfully!")

    except FileNotFoundError as e:
        logger.error(f"Configuration or data file not found: {e}")
        logger.error("Please ensure all paths are correct.")
    except Exception as e:
        logger.exception(f"An unexpected error occurred during Superbrain execution: {e}")
        logger.error("Please review the logs for more details.")
    finally:
        voice.shutdown()


if __name__ == "__main__":
    os.makedirs("config", exist_ok=True)
    if not os.path.exists("config/superbrain_model.json"):
        with open("config/superbrain_model.json", "w") as f:
            f.write('{"name": "DefaultSuperbrain", "layers": [], "output_features": 10}')
    if not os.path.exists("config/superbrain_analysis.json"):
        with open("config/superbrain_analysis.json", "w") as f:
            f.write('{"analysis_types": ["feature_visualization", "activation_patterns"],'
                    ' "visualization_output_dir": "output/analysis_viz"}')
    main()
