"""DeFiLlama client (STORY-003b).

Real-time, keyless access to chain-level DeFi metrics. Three endpoints
drive three MCP tools: chain TVL history, DEX volume history, and
stablecoin circulating supply history.

Chain names follow DeFiLlama's casing (e.g. "Ethereum", "BSC",
"OP Mainnet"). A small ticker→chain map handles the common L1/L2
swing-trade universe. Unknown tickers raise `DeFiLlamaUnknownChainError`;
the server translates that into a `not_a_defi_chain` null-with-reason.

Unlike `SantimentClient`, no API key is required — DeFiLlama is a public,
community-operated data source. Requests are rate-limited via a
conservative local TokenBucket (30/min) and cached for 10 minutes.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta.cache import TTLCache

logger = logging.getLogger(__name__)

API_BASE = "https://api.llama.fi"
STABLECOINS_BASE = "https://stablecoins.llama.fi"

_DEFAULT_RATE_PER_MIN = 30
_DEFAULT_CACHE_TTL_SECONDS = 600.0  # 10 min — TVL/volume move slowly
_SECONDS_PER_DAY = 86_400

# Starter map. Values match DeFiLlama's `name` field from /v2/chains (title-case,
# sometimes multi-word). Extend as the watchlist grows.
DEFAULT_TICKER_TO_CHAIN: dict[str, str] = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "BNB": "BSC",
    "TRX": "Tron",
    "MATIC": "Polygon",
    "POL": "Polygon",
    "ARB": "Arbitrum",
    "OP": "OP Mainnet",
    "AVAX": "Avalanche",
    "NEAR": "Near",
    "APT": "Aptos",
    "SUI": "Sui",
    "ATOM": "Cosmos",
    "HYPE": "Hyperliquid L1",
}


class DeFiLlamaRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class DeFiLlamaUnknownChainError(Exception):
    """Asset ticker has no DeFiLlama chain mapping."""


class DeFiLlamaHTTPError(Exception):
    """Non-rate-limit HTTP failure reaching DeFiLlama."""


def _slice_recent_days(
    entries: list[dict[str, Any]], window_days: int, date_key: str = "date"
) -> list[dict[str, Any]]:
    """Return only entries whose `date_key` (unix seconds) falls within
    the last `window_days` of the most recent entry.

    DeFiLlama time series span years; we slice client-side so tools stay
    O(window) instead of O(history).
    """
    if not entries:
        return []
    # Find most recent timestamp to anchor the window.
    timestamps: list[int] = []
    for e in entries:
        raw = e.get(date_key)
        if raw is None:
            continue
        try:
            timestamps.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not timestamps:
        return []
    latest_ts = max(timestamps)
    cutoff = latest_ts - (window_days * _SECONDS_PER_DAY)
    filtered: list[dict[str, Any]] = []
    for e in entries:
        raw = e.get(date_key)
        if raw is None:
            continue
        try:
            ts = int(raw)
        except (TypeError, ValueError):
            continue
        if ts >= cutoff:
            filtered.append(e)
    return filtered


def _slice_recent_pairs(
    pairs: list[list[Any]], window_days: int
) -> list[list[Any]]:
    """Same as `_slice_recent_days` but for `[[ts, value], ...]` shape."""
    if not pairs:
        return []
    timestamps: list[int] = []
    for p in pairs:
        if not p:
            continue
        try:
            timestamps.append(int(p[0]))
        except (TypeError, ValueError, IndexError):
            continue
    if not timestamps:
        return []
    latest_ts = max(timestamps)
    cutoff = latest_ts - (window_days * _SECONDS_PER_DAY)
    filtered: list[list[Any]] = []
    for p in pairs:
        if not p:
            continue
        try:
            ts = int(p[0])
        except (TypeError, ValueError, IndexError):
            continue
        if ts >= cutoff:
            filtered.append(p)
    return filtered


class DeFiLlamaClient:
    """Keyless HTTP client for DeFiLlama's free public APIs."""

    def __init__(
        self,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
        ticker_to_chain: dict[str, str] | None = None,
    ) -> None:
        self._http = http or httpx.Client(timeout=15.0)
        self._bucket = bucket or TokenBucket(
            capacity=_DEFAULT_RATE_PER_MIN,
            refill_rate=_DEFAULT_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)
        self._ticker_to_chain = (
            dict(ticker_to_chain)
            if ticker_to_chain is not None
            else dict(DEFAULT_TICKER_TO_CHAIN)
        )

    def chain_for_ticker(self, symbol: str) -> str | None:
        """Extract the base ticker from a trading pair and map to a
        DeFiLlama chain name. Returns None if unmapped.
        """
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_chain.get(ticker)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise DeFiLlamaRateLimitedError("local_bucket_drained")

    def _get_json(self, url: str) -> Any:
        try:
            resp = self._http.get(url)
        except httpx.HTTPError as exc:
            raise DeFiLlamaHTTPError(type(exc).__name__) from exc
        if resp.status_code == 429:
            raise DeFiLlamaRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise DeFiLlamaHTTPError(f"status={resp.status_code}")
        if resp.status_code == 404:
            raise DeFiLlamaHTTPError("not_found")
        if resp.status_code >= 400:
            raise DeFiLlamaHTTPError(f"status={resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise DeFiLlamaHTTPError("non_json_response") from exc

    def fetch_chain_tvl_history(
        self, chain: str, window_days: int
    ) -> list[dict[str, Any]]:
        """Fetch chain TVL history, sliced to the most recent `window_days`.

        Returns entries of shape `{"date": int, "tvl": float}`.
        """
        cache_key = ("chain_tvl", chain, window_days)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        url = f"{API_BASE}/v2/historicalChainTvl/{quote(chain)}"
        payload = self._get_json(url)
        if not isinstance(payload, list):
            raise DeFiLlamaHTTPError("unexpected_shape")

        parsed: list[dict[str, Any]] = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            date = entry.get("date")
            tvl = entry.get("tvl")
            if date is None or tvl is None:
                continue
            try:
                parsed.append({"date": int(date), "tvl": float(tvl)})
            except (TypeError, ValueError):
                continue

        sliced = _slice_recent_days(parsed, window_days)
        self._cache.set(cache_key, sliced)
        return sliced

    def fetch_dex_volume_chart(
        self, chain: str, window_days: int
    ) -> list[list[float]]:
        """Fetch DEX volume chart for a chain, sliced to `window_days`.

        Returns `[[ts, volume], ...]` pairs.
        """
        cache_key = ("dex_volume", chain, window_days)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        url = f"{API_BASE}/overview/dexs/{quote(chain)}"
        payload = self._get_json(url)
        if not isinstance(payload, dict):
            raise DeFiLlamaHTTPError("unexpected_shape")

        raw_chart = payload.get("totalDataChart") or []
        parsed_pairs: list[list[float]] = []
        for pair in raw_chart:
            if not isinstance(pair, list) or len(pair) < 2:
                continue
            try:
                ts = int(pair[0])
                vol = float(pair[1]) if pair[1] is not None else None
            except (TypeError, ValueError):
                continue
            if vol is None:
                continue
            parsed_pairs.append([ts, vol])

        sliced = _slice_recent_pairs(parsed_pairs, window_days)
        self._cache.set(cache_key, sliced)
        return sliced

    def fetch_stablecoin_supply(
        self, chain: str, window_days: int
    ) -> list[dict[str, Any]]:
        """Fetch stablecoin circulating supply history for a chain.

        Returns entries of shape
        `{"date": int, "total_circulating_usd": float|None}`,
        sliced to `window_days`.
        """
        cache_key = ("stablecoin_supply", chain, window_days)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        url = f"{STABLECOINS_BASE}/stablecoincharts/{quote(chain)}"
        payload = self._get_json(url)
        if not isinstance(payload, list):
            raise DeFiLlamaHTTPError("unexpected_shape")

        parsed: list[dict[str, Any]] = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            date_raw = entry.get("date")
            if date_raw is None:
                continue
            try:
                date = int(date_raw)
            except (TypeError, ValueError):
                continue
            circulating = entry.get("totalCirculatingUSD") or {}
            pegged_usd = circulating.get("peggedUSD") if isinstance(circulating, dict) else None
            value: float | None
            try:
                value = float(pegged_usd) if pegged_usd is not None else None
            except (TypeError, ValueError):
                value = None
            parsed.append({"date": date, "total_circulating_usd": value})

        sliced = _slice_recent_days(parsed, window_days)
        self._cache.set(cache_key, sliced)
        return sliced

    def close(self) -> None:
        self._http.close()
