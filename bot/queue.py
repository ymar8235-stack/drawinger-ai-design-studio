"""Job queue: heavy engines run in worker threads, never blocking the bot loop."""
from __future__ import annotations

import logging
import queue
import threading
import traceback

log = logging.getLogger("drawinger.queue")


class JobQueue:
    def __init__(self, workers: int = 1):
        self._q: "queue.Queue" = queue.Queue()
        self._threads = []
        for i in range(workers):
            t = threading.Thread(target=self._loop, name=f"engine-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def submit(self, fn, on_done=None, on_error=None):
        self._q.put((fn, on_done, on_error))

    def _loop(self):
        while True:
            fn, on_done, on_error = self._q.get()
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001
                log.error("job failed: %s\n%s", exc, traceback.format_exc())
                if on_error:
                    try:
                        on_error(exc)
                    except Exception:  # noqa: BLE001
                        log.error("on_error failed", exc_info=True)
            else:
                if on_done:
                    try:
                        on_done(result)
                    except Exception:  # noqa: BLE001
                        log.error("on_done failed", exc_info=True)
            finally:
                self._q.task_done()
