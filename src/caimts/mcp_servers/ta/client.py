"""Binance spot client wrapper (ccxt).

Isolates every ccxt-specific call behind a thin class so swapping
exchanges later is a one-file change. Holds the rate-limit bucket and
the within-run TTL cache so callers never worry about either.

All methods return either the normalized payload or raise a narrow
exception (`RateLimitedError`, `BadSymbolError`, `ExchangeError`). The
MCP server wrapper translates those into the status envelope — keeping
the exchange boundary clean.
"""

from __future__ import annotations

from typing import Any

import ccxt

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta.cache import TTLCache

SUPPORTED_TIMEFRAMES: frozenset[str] = frozenset({"4h", "1d", "1w"})
_DEFAULT_OHLCV_LIMIT = 200
_MAX_OHLCV_LIMIT = 1000


class RateLimitedError(Exception):
    """Local Binance-bucket drain — no ccxt call was made."""


class BadSymbolError(Exception):
    """ccxt reported the symbol is unknown to the exchange."""


class ExchangeError(Exception):
    """Catch-all for other ccxt failures; carries the exception class name."""


class BinanceClient:
    def __init__(
        self,
        exchange: Any | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        # `enableRateLimit=False` — we drive rate limiting ourselves via
        # the token bucket; don't double-throttle via ccxt's built-in.
        self._exchange = exchange or ccxt.binance({"enableRateLimit": False})
        self._bucket = bucket or TokenBucket(
            capacity=60, refill_rate=60, refill_interval_seconds=60
        )
        self._cache = cache or TTLCache()

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise RateLimitedError()

    def _call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except ccxt.BadSymbol as exc:
            raise BadSymbolError(str(exc)) from exc
        except ccxt.RateLimitExceeded as exc:
            # Upstream 429 — treat like a bucket drain from the caller's POV.
            raise RateLimitedError(str(exc)) from exc
        except ccxt.BaseError as exc:
            raise ExchangeError(type(exc).__name__) from exc

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = _DEFAULT_OHLCV_LIMIT,
    ) -> list[dict[str, float | int]]:
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"unsupported timeframe: {timeframe}")
        if not 1 <= limit <= _MAX_OHLCV_LIMIT:
            raise ValueError(f"limit must be 1..{_MAX_OHLCV_LIMIT}")

        cache_key = ("ohlcv", symbol, timeframe, limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(self._exchange.fetch_ohlcv, symbol, timeframe, None, limit)

        rows: list[dict[str, float | int]] = []
        for ts, o, h, low, c, v in raw:
            rows.append(
                {
                    "timestamp_ms": int(ts),
                    "open": float(o),
                    "high": float(h),
                    "low": float(low),
                    "close": float(c),
                    "volume": float(v),
                }
            )
        self._cache.set(cache_key, rows)
        return rows

    def fetch_ticker(self, symbol: str) -> dict[str, Any]:
        cache_key = ("ticker", symbol)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(self._exchange.fetch_ticker, symbol)
        last = raw.get("last")
        if last is None:
            raise ExchangeError("ticker_missing_last")

        def _opt(key: str) -> float | None:
            value = raw.get(key)
            return float(value) if value is not None else None

        summary = {
            "last": float(last),
            "percentage_24h": _opt("percentage"),
            "base_volume": _opt("baseVolume"),
            "quote_volume": _opt("quoteVolume"),
        }
        self._cache.set(cache_key, summary)
        return summary

    def fetch_order_book(self, symbol: str, depth: int = 20) -> dict[str, Any]:
        if depth < 1:
            raise ValueError("depth must be >= 1")

        cache_key = ("orderbook", symbol, depth)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(self._exchange.fetch_order_book, symbol, depth)
        snapshot = {
            "bids": [[float(p), float(s)] for p, s in raw.get("bids", [])],
            "asks": [[float(p), float(s)] for p, s in raw.get("asks", [])],
            "timestamp_ms": int(raw["timestamp"]) if raw.get("timestamp") is not None else None,
        }
        self._cache.set(cache_key, snapshot)
        return snapshot
