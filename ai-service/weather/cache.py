"""Short-term, thread-safe TTL cache for weather observations by rounded grid cell.

Only successful, available weather observations are cached. Failures and
unavailable outcomes are NEVER cached so transient outages recover immediately.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

from weather.provider import WeatherFetchOutcome, WeatherProvider, validate_coordinates


@dataclass(frozen=True)
class _CacheEntry:
    outcome: WeatherFetchOutcome
    expires_at: float


class CachingWeatherProvider:
    """Wraps any WeatherProvider with an in-memory TTL cache keyed by rounded lat/lon.

    grid_precision=2 corresponds to ~1.1 km latitude grid cells.
    """

    def __init__(
        self,
        delegate: WeatherProvider,
        *,
        ttl_seconds: float = 600.0,
        grid_precision: int = 2,
        max_entries: int = 512,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds < 0.0:
            raise ValueError("ttl_seconds must be non-negative.")
        if grid_precision < 0 or grid_precision > 5:
            raise ValueError("grid_precision must be between 0 and 5.")
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")

        self._delegate = delegate
        self._ttl_seconds = ttl_seconds
        self._grid_precision = grid_precision
        self._max_entries = max_entries
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[float, float], _CacheEntry] = OrderedDict()

    def _cache_key(self, latitude: float, longitude: float) -> tuple[float, float]:
        return (round(latitude, self._grid_precision), round(longitude, self._grid_precision))

    def get_current_weather(self, latitude: float, longitude: float) -> WeatherFetchOutcome:
        lat, lon = validate_coordinates(latitude, longitude)
        if self._ttl_seconds == 0.0:
            return self._delegate.get_current_weather(lat, lon)

        key = self._cache_key(lat, lon)
        now = self._clock()

        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                if entry.expires_at > now:
                    self._entries.move_to_end(key)
                    return entry.outcome
                del self._entries[key]

        outcome = self._delegate.get_current_weather(lat, lon)

        if outcome.available and outcome.observation is not None:
            expires_at = self._clock() + self._ttl_seconds
            with self._lock:
                self._entries[key] = _CacheEntry(outcome=outcome, expires_at=expires_at)
                self._entries.move_to_end(key)
                while len(self._entries) > self._max_entries:
                    self._entries.popitem(last=False)

        return outcome

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
