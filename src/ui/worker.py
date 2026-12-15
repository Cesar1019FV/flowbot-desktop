"""Hilo de trabajo y cola de eventos. Único módulo que conoce threading."""

from __future__ import annotations

import queue
import threading
from typing import Any, Callable

from errors import AppError, StopRequested

JobFn = Callable[[Any, Callable[[dict], None], threading.Event], None]


class Worker:
    def __init__(self) -> None:
        self._queue: queue.Queue[dict] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def emit(self, event: dict) -> None:
        self._queue.put(event)

    def start(self, fn: JobFn, job: Any) -> bool:
        if self.running:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, args=(fn, job), daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def drain(self) -> list[dict]:
        events: list[dict] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                return events

    def _run(self, fn: JobFn, job: Any) -> None:
        try:
            fn(job, self.emit, self._stop)
        except StopRequested:
            self.emit({"type": "log", "msg": "Detenido por el usuario."})
        except AppError as exc:
            self.emit({"type": "error", "msg": exc.user_message, "code": exc.code, "fatal": True})
        except Exception as exc:  # noqa: BLE001
            self.emit({"type": "error", "msg": f"Error inesperado: {exc}", "code": "UNEXPECTED", "fatal": True})
        finally:
            self.emit({"type": "idle"})
