from __future__ import annotations

from collections import deque
from collections.abc import Callable
import threading
import time


class SlidingWindowRateLimiter:
    """Thread-safe multi-window sliding rate limiter with 429 Retry-After support."""

    def __init__(
        self,
        limits: list[tuple[int, float]],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if not limits:
            raise ValueError("limits must not be empty")
        self._limits = list(limits)
        self._windows: list[deque[float]] = [deque() for _ in limits]
        self._clock = clock
        self._sleep = sleep_fn
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        """Block until a request slot is available across every configured window."""
        while True:
            wait_seconds = 0.0
            with self._lock:
                now = self._clock()
                if now < self._blocked_until:
                    wait_seconds = self._blocked_until - now
                else:
                    for (max_req, window_sec), timestamps in zip(
                        self._limits, self._windows, strict=True
                    ):
                        cutoff = now - window_sec
                        while timestamps and timestamps[0] <= cutoff:
                            timestamps.popleft()
                        if len(timestamps) >= max_req:
                            needed = (timestamps[0] + window_sec) - now
                            if needed > wait_seconds:
                                wait_seconds = needed

                    if wait_seconds <= 0.0:
                        for timestamps in self._windows:
                            timestamps.append(now)
                        return

            self._sleep(max(wait_seconds, 0.001))

    def on_rate_limited(self, retry_after_seconds: float) -> None:
        """Pause subsequent acquires after receiving HTTP 429."""
        delay = max(float(retry_after_seconds), 1.0)
        with self._lock:
            until = self._clock() + delay
            if until > self._blocked_until:
                self._blocked_until = until
