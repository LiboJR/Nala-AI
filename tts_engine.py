"""
E.D.I.T.H. — Voice Interaction System: Text-to-Speech (Module 2)

Preferred Windows-friendly stack per your N.A.L.A. learnings:
edge-tts (synthesis) + sounddevice (playback). Avoids raw PyAudio / pyttsx3
installation friction entirely.
"""

import asyncio
import io
import tempfile
import os

import edge_tts
import soundfile as sf
import sounddevice as sd

import config


class TTSEngine:
    def __init__(self, voice: str = config.TTS_VOICE):
        self.voice = voice
        self._playing = False

    async def synthesize_to_file(self, text: str) -> str:
        """Render text to a temporary mp3 file, return its path."""
        communicate = edge_tts.Communicate(text, self.voice)
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        await communicate.save(path)
        return path

    async def speak(self, text: str):
        """Synthesize and play back. Interruptible: sets self._playing so the
        voice pipeline can decide to duck/cancel on new wake events."""
        if not text.strip():
            return
        path = await self.synthesize_to_file(text)
        try:
            data, samplerate = sf.read(path, dtype="float32")
            self._playing = True
            sd.play(data, samplerate)
            # Poll in short slices so a stop() call can cut playback quickly
            while sd.get_stream().active if sd.get_stream() else False:
                await asyncio.sleep(0.05)
                if not self._playing:
                    sd.stop()
                    break
            sd.wait()
        finally:
            self._playing = False
            try:
                os.remove(path)
            except OSError:
                pass

    def stop(self):
        self._playing = False
        sd.stop()


async def _demo():
    engine = TTSEngine()
    await engine.speak("E.D.I.T.H. voice system online.")


if __name__ == "__main__":
    asyncio.run(_demo())
