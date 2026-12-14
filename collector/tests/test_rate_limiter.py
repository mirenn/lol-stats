from __future__ import annotations

from lol_stats.rate_limiter import SlidingWindowRateLimiter


class FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_sliding_window_throttles_when_capacity_full() -> None:
    clock = FakeClock()
    limiter = SlidingWindowRateLimiter(
        [(2, 1.0), (4, 10.0)],
        clock=clock.time,
        sleep_fn=clock.sleep,
    )

    limiter.acquire()
    limiter.acquire()
    assert clock.sleeps == []

    # 3rd request hits the 2 req / 1.0s limit -> waits ~1.0s
    limiter.acquire()
    assert len(clock.sleeps) == 1
    assert clock.sleeps[0] >= 1.0

    # 4th request fits in 1s window and 10s window
    limiter.acquire()
    assert len(clock.sleeps) == 1

    # 5th request hits the 4 req / 10.0s window -> waits until 110.0
    limiter.acquire()
    assert clock.time() >= 110.0


def test_on_rate_limited_enforces_retry_after() -> None:
    clock = FakeClock(initial=50.0)
    limiter = SlidingWindowRateLimiter(
        [(10, 1.0)],
        clock=clock.time,
        sleep_fn=clock.sleep,
    )

    limiter.acquire()
    limiter.on_rate_limited(5.0)
    limiter.acquire()

    assert any(s >= 5.0 for s in clock.sleeps)
    assert clock.time() >= 55.0
