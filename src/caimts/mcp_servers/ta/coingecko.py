"""CoinGecko client used by `get_market_summary` for market-cap lookups.

Keeps a lazy-loaded symbol→id map from `/coins/list` (process-lifetime
cache). Ambiguous symbols (multiple coins share the ticker) return a
structured reason so the caller can surface `market_cap: null` cleanly.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta.cache import TTLCache

_COINGECKO_BASE = "https://api.coingecko.com/api/v3"
_MARKET_CAP_TTL_SECONDS = 60.0

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class MarketCapResult:
    """Outcome of a market-cap lookup.

    Exactly one of `value` / `reason` is populated:
    - On success: `value=<float>`, `reason=None`.
    - On failure: `value=None`, `reason` one of
      `"no_coingecko_match" | "ambiguous_coingecko_match"
        | "rate_limited" | "http_error"`.
    """

    value: float | None
    reason: str | None


class CoinGeckoClient:
    def __init__(
        self,
        client: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
        base_url: str = _COINGECKO_BASE,
    ) -> None:
        self._client = client or httpx.Client(base_url=base_url, timeout=10.0)
        self._bucket = bucket or TokenBucket(
            capacity=30, refill_rate=30, refill_interval_seconds=60
        )
        self._cache = cache or TTLCache(default_ttl=_MARKET_CAP_TTL_SECONDS)
        self._symbol_map: dict[str, list[str]] | None = None

    def _ensure_symbol_map(self) -> dict[str, list[str]] | None:
        """Return uppercased-symbol → list of CoinGecko ids.

        Cached for the process lifetime. Returns `None` on load failure
        (rate-limited or HTTP error) — callers should translate to
        `reason="rate_limited"`/`"http_error"` as appropriate.
        """
        if self._symbol_map is not None:
            return self._symbol_map

        if not self._bucket.acquire():
            return None

        try:
            resp = self._client.get("/coins/list")
            resp.raise_for_status()
        except httpx.HTTPError as exc:  # pragma: no cover - exercised via mocked error tests
            logger.warning("coingecko /coins/list failed: %s", type(exc).__name__)
            return None

        mapping: dict[str, list[str]] = {}
        for entry in resp.json():
            symbol = str(entry.get("symbol", "")).strip().upper()
            coin_id = str(entry.get("id", "")).strip()
            if not symbol or not coin_id:
                continue
            mapping.setdefault(symbol, []).append(coin_id)
        self._symbol_map = mapping
        return mapping

    def get_market_cap(self, base_symbol: str) -> MarketCapResult:
        normalized = base_symbol.strip().upper()
        cache_key = ("coingecko_market_cap", normalized)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        mapping = self._ensure_symbol_map()
        if mapping is None:
            # Don't cache transient failures.
            return MarketCapResult(value=None, reason="rate_limited")

        matches = mapping.get(normalized, [])
        if len(matches) == 0:
            result = MarketCapResult(value=None, reason="no_coingecko_match")
            self._cache.set(cache_key, result)
            return result
        if len(matches) > 1:
            result = MarketCapResult(value=None, reason="ambiguous_coingecko_match")
            self._cache.set(cache_key, result)
            return result

        if not self._bucket.acquire():
            return MarketCapResult(value=None, reason="rate_limited")

        coin_id = matches[0]
        try:
            resp = self._client.get(
                "/coins/markets",
                params={"ids": coin_id, "vs_currency": "usd"},
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:  # pragma: no cover - exercised via mocked error tests
            logger.warning("coingecko /coins/markets failed: %s", type(exc).__name__)
            return MarketCapResult(value=None, reason="http_error")

        payload = resp.json()
        if not payload:
            result = MarketCapResult(value=None, reason="no_coingecko_match")
            self._cache.set(cache_key, result)
            return result

        raw_cap = payload[0].get("market_cap")
        if raw_cap is None:
            result = MarketCapResult(value=None, reason="no_market_cap")
            self._cache.set(cache_key, result)
            return result

        result = MarketCapResult(value=float(raw_cap), reason=None)
        self._cache.set(cache_key, result)
        return result

    def list_top_n_by_market_cap(self, n: int) -> list[str] | None:
        """Return the top-N base symbols (uppercased) ordered by market cap.

        Returns `None` on rate-limit or HTTP error — callers are expected
        to fall back to a cached value. Used by the watchlist loader
        (STORY-006) to resolve a `top: N` preset.
        """
        if n <= 0 or n > 250:
            raise ValueError(f"n must be in 1..250 (got {n})")

        if not self._bucket.acquire():
            return None

        try:
            resp = self._client.get(
                "/coins/markets",
                params={
                    "vs_currency": "usd",
                    "order": "market_cap_desc",
                    "per_page": n,
                    "page": 1,
                    "sparkline": "false",
                },
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:  # pragma: no cover - exercised via mocked error tests
            logger.warning("coingecko /coins/markets (top-N) failed: %s", type(exc).__name__)
            return None

        symbols: list[str] = []
        for entry in resp.json():
            sym = str(entry.get("symbol", "")).strip().upper()
            if sym:
                symbols.append(sym)
        return symbols

    def close(self) -> None:
        self._client.close()
