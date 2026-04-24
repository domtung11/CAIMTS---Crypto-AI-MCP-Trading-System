"""Within-run TTL cache for News MCP tool responses (STORY-005).

Identical shape to `ta/cache.py` — kept separate for now because the
News server has distinct cache-key conventions (Reddit / RSS / Fear &
Greed). If they stay shape-identical through Sprint 3, extract to
`caimts.common.cache` as a follow-up.

Single-process, single-threaded (stdio MCP default). No locking. Entries
expire by monotonic clock so wall-clock jumps don't break it.
"""

from __future__ import annotations

import time
from typing import Any

_DEFAULT_TTL_SECONDS = 60.0


class TTLCache:
    """Dict-backed cache with per-entry TTL."""

    def __init__(self, default_ttl: float = _DEFAULT_TTL_SECONDS) -> None:
        if default_ttl <= 0:
            raise ValueError("default_ttl must be positive")
        self._default_ttl = default_ttl
        self._store: dict[Any, tuple[float, Any]] = {}

    def get(self, key: Any) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() >= expires_at:
            del self._store[key]
            return None
        return value

    def set(self, key: Any, value: Any, ttl: float | None = None) -> None:
        effective_ttl = self._default_ttl if ttl is None else ttl
        if effective_ttl <= 0:
            raise ValueError("ttl must be positive")
        self._store[key] = (time.monotonic() + effective_ttl, value)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)
