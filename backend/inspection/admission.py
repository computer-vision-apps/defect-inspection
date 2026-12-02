"""Admission control for the public demo: a per-client request budget and a cap on simultaneous heavy requests.

Both are checked before a request body is read, so a refused request costs almost nothing. State is held in this
process only. That is enough for one container; running several copies would need shared counters.
"""
import math
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Lock

WINDOW_SECONDS = 60.0


class RateLimiter:
    """At most `per_minute` requests for each client in any sliding minute, remembering at most `max_clients`.

    When the table is full of clients that are all still inside their minute, new clients are refused rather than
    evicting a live budget: an attacker cannot reset their own limit by flooding the table with fresh keys.
    """

    def __init__(self, per_minute: int, max_clients: int = 10_000, now: Callable[[], float] = time.monotonic):
        self.per_minute, self.max_clients, self.now = per_minute, max_clients, now
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _recent(self, key: str, moment: float) -> deque[float]:
        hits = self._hits[key]
        while hits and hits[0] <= moment - WINDOW_SECONDS:
            hits.popleft()
        return hits

    def allow(self, key: str) -> bool:
        with self._lock:
            moment = self.now()
            if key not in self._hits:
                if len(self._hits) >= self.max_clients:
                    for other in [name for name in self._hits if not self._recent(name, moment)]:
                        del self._hits[other]
                if len(self._hits) >= self.max_clients:
                    return False
                self._hits[key] = deque()
            hits = self._recent(key, moment)
            if len(hits) >= self.per_minute:
                return False
            hits.append(moment)
            return True

    def retry_after(self, key: str) -> int:
        """Whole seconds until this client has budget again (at least 1)."""
        with self._lock:
            moment = self.now()
            hits = self._recent(key, moment) if key in self._hits else deque()
            if len(hits) < self.per_minute:
                return 1
            return max(1, math.ceil(hits[0] + WINDOW_SECONDS - moment))


class Concurrency:
    """A counter of simultaneous heavy requests. The slot is always given back, even if the request fails."""

    def __init__(self, limit: int):
        self.limit, self._active, self._lock = limit, 0, Lock()

    @contextmanager
    def slot(self) -> Iterator[bool]:
        with self._lock:
            taken = self._active < self.limit
            if taken:
                self._active += 1
        try:
            yield taken
        finally:
            if taken:
                with self._lock:
                    self._active -= 1
