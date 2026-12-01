import asyncio
import contextlib
from typing import Awaitable, Callable


class SerialSpeechQueue:
    """Serialize speech utterances so they do not overlap."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None
        self._sender: Callable[[str], Awaitable[None]] | None = None
        self._closed = False
        self._draining = False

    async def start(self, sender: Callable[[str], Awaitable[None]]) -> None:
        self._sender = sender
        self._closed = False
        if self._worker_task is not None and not self._worker_task.done():
            return
        self._worker_task = asyncio.create_task(self._drain())

    async def enqueue(self, text: str) -> None:
        if not text or self._closed:
            return
        await self._queue.put(text)

    def pending_count(self) -> int:
        return self._queue.qsize()

    def is_idle(self) -> bool:
        return self._queue.empty() and not self._draining

    async def _drain(self) -> None:
        self._draining = True
        try:
            while True:
                item = await self._queue.get()
                if item is None:
                    break
                sender = self._sender
                if sender is None:
                    continue
                try:
                    await sender(item)
                except Exception:
                    # Keep processing later items rather than dying on one bad utterance.
                    continue
        except asyncio.CancelledError:
            raise
        finally:
            self._draining = False
            if self._worker_task is not None and asyncio.current_task() is self._worker_task:
                self._worker_task = None

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._worker_task is not None and not self._worker_task.done():
            await self._queue.put(None)
            try:
                await asyncio.wait_for(self._worker_task, timeout=1.5)
            except Exception:
                self._worker_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._worker_task
        self._worker_task = None
