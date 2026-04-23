"""Disk cache for CoinGecko top-N-by-market-cap lookups (STORY-006).

The watchlist loader caches its resolved top-N list so that a momentary
CoinGecko outage during a scan doesn't block the whole run. Cache is a
single JSON file under the project root's `.cache/` directory (gitignored).

Entries are keyed by `(n, quote)` and include a `cached_at` timestamp —
entries older than `ttl_seconds` are treated as stale.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from caimts.common.atomic_io import atomic_write_json

logger = logging.getLogger(__name__)

DEFAULT_CACHE_PATH = Path(".cache/watchlist-top-n.json")
DEFAULT_TTL_SECONDS = 86_400.0  # 24 hours


def _entry_key(n: int, quote: str) -> str:
    return f"top_{n}_{quote.upper()}"


class WatchlistTopNCache:
    def __init__(
        self,
        path: Path | str = DEFAULT_CACHE_PATH,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
    ) -> None:
        self._path = Path(path)
        self._ttl_seconds = ttl_seconds

    def _read_all(self) -> dict[str, dict[str, object]]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("watchlist cache read failed (%s); treating as empty", exc)
            return {}
        if not isinstance(raw, dict):
            return {}
        return cast("dict[str, dict[str, object]]", raw)

    def get(self, n: int, quote: str, *, allow_stale: bool = False) -> list[str] | None:
        """Return cached symbols for (n, quote), or None if missing/stale.

        When `allow_stale=True`, return stale entries too — used as a
        last-ditch fallback when the upstream API is unavailable.
        """
        key = _entry_key(n, quote)
        entries = self._read_all()
        entry = entries.get(key)
        if not isinstance(entry, dict):
            return None

        symbols = entry.get("symbols")
        cached_at = entry.get("cached_at")
        if not isinstance(symbols, list) or not isinstance(cached_at, str):
            return None
        if not all(isinstance(s, str) for s in symbols):
            return None

        if not allow_stale:
            try:
                ts = datetime.fromisoformat(cached_at)
            except ValueError:
                return None
            age = (datetime.now(UTC) - ts).total_seconds()
            if age > self._ttl_seconds:
                return None

        return list(symbols)

    def put(self, n: int, quote: str, symbols: list[str]) -> None:
        """Store (n, quote) → symbols with current timestamp."""
        key = _entry_key(n, quote)
        entries = self._read_all()
        entries[key] = {
            "symbols": list(symbols),
            "cached_at": datetime.now(UTC).isoformat(),
        }
        atomic_write_json(self._path, entries)
