"""Timeout watchdog — kills stale or unresponsive CLI processes."""
from __future__ import annotations

import threading
import time
from typing import Callable


class Watchdog:
    """Monitors a process for startup and stale timeouts.

    Call ``ping()`` whenever new output is received to reset the stale timer.
    """

    def __init__(
        self,
        startup_timeout: float = 90.0,
        stale_timeout: float = 300.0,
        on_timeout: Callable[[str], None] | None = None,
        check_interval: float = 15.0,
    ) -> None:
        self.startup_timeout = startup_timeout
        self.stale_timeout = stale_timeout
        self.on_timeout = on_timeout
        self.check_interval = check_interval

        self._last_output_time = time.time()
        self._got_output = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Start the watchdog background thread."""
        self._last_output_time = time.time()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the watchdog thread."""
        self._stop_event.set()
        if self._thread is not None:
            try:
                self._thread.join(timeout=5)
            except Exception:
                pass

    def ping(self) -> None:
        """Signal that output was received, resetting the stale timer."""
        self._last_output_time = time.time()
        self._got_output = True

    @property
    def timed_out_label(self) -> str | None:
        """Return the timeout label if timed out, else None."""
        return self._timed_out_label

    def _run(self) -> None:
        self._timed_out_label: str | None = None
        while not self._stop_event.is_set():
            self._stop_event.wait(self.check_interval)
            if self._stop_event.is_set():
                break
            elapsed = time.time() - self._last_output_time
            timeout = self.stale_timeout if self._got_output else self.startup_timeout
            if elapsed > timeout:
                label = "stale" if self._got_output else "startup"
                self._timed_out_label = label
                if self.on_timeout:
                    self.on_timeout(label)
                break
