"""Per-source request budgets with header feedback and exponential backoff (pure, no Qt).

The clock is injectable so tests never sleep. State that must survive a restart (a "not before"
time earned by a 429) round-trips through ``to_dict``/``from_dict``.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Mapping

# source -> (requests, per seconds). Conservative readings of each source's published limits;
# Openverse is the anonymous figure (5/hour, measured), credentials only raise it server-side.
BUDGETS: dict[str, tuple[int, float]] = {
    "aic": (60, 60.0),
    "nasa": (60, 60.0),
    "wikimedia": (60, 60.0),
    "picsum": (60, 60.0),
    "openverse": (5, 3600.0),
    "unsplash": (50, 3600.0),  # demo tier; 1000/h after approval — headers correct it upward
    "pexels": (200, 3600.0),
    "pixabay": (100, 60.0),
}
DEFAULT_BUDGET = (30, 60.0)
BACKOFF_BASE = 10.0
BACKOFF_MAX = 3600.0
_UNIX_TIME = 1_000_000_000  # a "reset" header above this is an absolute timestamp


def _header(headers: Mapping[str, str], *names: str) -> str | None:
    lowered = {k.lower(): v for k, v in headers.items()}
    for name in names:
        if name in lowered:
            return lowered[name]
    for key, value in lowered.items():  # Openverse: x-ratelimit-available-<scope>
        if key.startswith("x-ratelimit-available"):
            return value
    return None


def _number(raw: str | None) -> float | None:
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


class _Source:
    def __init__(self) -> None:
        self.sent: deque[float] = deque()
        self.remaining: int | None = None
        self.reset_at: float = 0.0
        self.failures = 0
        self.not_before = 0.0


class RateLimiter:
    def __init__(self, state: Mapping | None = None, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._sources: dict[str, _Source] = {}
        for source, entry in (state or {}).items():
            try:
                self._get(str(source)).not_before = float(entry["not_before"])
            except (KeyError, TypeError, ValueError):
                continue

    def _get(self, source: str) -> _Source:
        return self._sources.setdefault(source, _Source())

    def wait_seconds(self, source: str) -> float:
        """Seconds to wait before the next request to ``source`` (0 = go now)."""
        now = self._clock()
        state = self._get(source)
        limit, window = BUDGETS.get(source, DEFAULT_BUDGET)
        while state.sent and state.sent[0] <= now - window:
            state.sent.popleft()
        waits = [state.not_before - now]
        if len(state.sent) >= limit:
            waits.append(state.sent[0] + window - now)
        if state.remaining is not None and state.remaining <= 0 and state.reset_at > now:
            waits.append(state.reset_at - now)
        return max(0.0, *waits)

    def can_request(self, source: str) -> bool:
        return self.wait_seconds(source) <= 0

    def record_request(self, source: str) -> None:
        state = self._get(source)
        state.sent.append(self._clock())
        if state.remaining is not None:
            state.remaining -= 1

    def record_response(self, source: str, status: int, headers: Mapping[str, str] | None = None) -> None:
        """Feed every response: updates the budget from headers and the backoff from the status."""
        state = self._get(source)
        headers = headers or {}
        remaining = _number(_header(headers, "x-ratelimit-remaining", "ratelimit-remaining"))
        if remaining is not None:
            state.remaining = int(remaining)
        reset = _number(_header(headers, "x-ratelimit-reset", "ratelimit-reset"))
        if reset is not None:
            state.reset_at = reset if reset > _UNIX_TIME else self._clock() + reset
        if status == 429 or status >= 500:
            state.failures += 1
            delay = min(BACKOFF_BASE * 2 ** (state.failures - 1), BACKOFF_MAX)
            retry_after = _number(_header(headers, "retry-after"))
            if retry_after is not None and retry_after > 0:
                delay = min(max(delay, retry_after), BACKOFF_MAX)
            state.not_before = self._clock() + delay
        elif status < 400:
            state.failures = 0
            state.not_before = 0.0

    def to_dict(self) -> dict[str, dict[str, float]]:
        now = self._clock()
        return {s: {"not_before": st.not_before} for s, st in self._sources.items() if st.not_before > now}
