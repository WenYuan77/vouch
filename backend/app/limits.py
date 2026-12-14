"""Abuse and cost controls for an anonymous public demo.

* ``RateLimiter`` - sliding-window limits per visitor, in memory. One process
  serves the demo; a multi-instance deployment would move this to Redis.
* ``BudgetGuard`` - a hard daily ceiling on model spend. When it is reached the
  API stops calling the model until the next UTC day.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import UTC, datetime


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int) -> None:
        self.windows = ((60.0, per_minute), (86_400.0, per_day))
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> int | None:
        """Record a hit. Returns None if allowed, else seconds until a retry can succeed."""
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > 86_400.0:
            hits.popleft()
        for window, limit in self.windows:
            recent = [t for t in hits if now - t <= window]
            if len(recent) >= limit:
                return max(1, round(window - (now - recent[0])))
        hits.append(now)
        if len(self._hits) > 20_000:  # bound memory under a flood of distinct visitors
            for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > 86_400.0]:
                del self._hits[stale]
        return None


class BudgetGuard:
    def __init__(self, daily_limit_usd: float, spent_today: float = 0.0) -> None:
        self.limit = daily_limit_usd
        self._day = datetime.now(UTC).date()
        self._spent = spent_today

    def _roll(self) -> None:
        today = datetime.now(UTC).date()
        if today != self._day:
            self._day, self._spent = today, 0.0

    def add(self, cost_usd: float) -> None:
        self._roll()
        self._spent += cost_usd

    @property
    def spent(self) -> float:
        self._roll()
        return self._spent

    @property
    def exhausted(self) -> bool:
        return self.spent >= self.limit
