import threading
import time
from typing import Callable


class BotHealthMonitor:
    def __init__(self, name: str, target: Callable[[], object]) -> None:
        self.name = name
        self.target = target
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._failures = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name=f"{self.name}-health")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2)
            self._thread = None

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.target()
                self._failures = 0
            except Exception as exc:
                self._failures += 1
                if self._failures <= 3:
                    print(f"[BOT-HEALTH] {self.name} health check failed: {exc}")
                else:
                    print(f"[BOT-HEALTH] {self.name} still unhealthy; continuing to monitor")
            time.sleep(5)
