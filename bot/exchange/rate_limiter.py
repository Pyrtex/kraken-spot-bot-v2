from __future__ import annotations

import threading
import time


class RateLimiter:
    def __init__(self, max_rps: int, clock=time.monotonic, sleeper=time.sleep) -> None:
        if max_rps <= 0:
            raise ValueError("max_rps must be > 0")
        self.max_rps = max_rps
        self._min_interval = 1.0 / float(max_rps)
        self._clock = clock
        self._sleep = sleeper
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            wait_for = self._next_allowed - now
            if wait_for > 0:
                self._sleep(wait_for)
                now = self._clock()
            self._next_allowed = max(self._next_allowed, now) + self._min_interval
