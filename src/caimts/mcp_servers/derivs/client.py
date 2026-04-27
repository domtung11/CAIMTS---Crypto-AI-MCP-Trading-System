"""Binance Futures client wrapper (ccxt).

Isolates every ccxt-specific call behind a thin class so swapping
exchanges later is a one-file change. Holds the rate-limit bucket and
the within-run TTL cache so callers never worry about either.

All methods return either the normalized payload or raise a narrow
exception (`RateLimitedError`, `BadSymbolError`, `ExchangeError`,
`NotSupportedError`). The MCP server wrapper translates those into the
status envelope — keeping the exchange boundary clean.

Accepts spot-style symbols (`BTC/USDT`) — ccxt resolves these to the
matching perpetual via `defaultType=future`.
"""

from __future__ import annotations

import time
from typing import Any

import ccxt

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta.cache import TTLCache

SUPPORTED_TIMEFRAMES: frozenset[str] = frozenset(
    {"5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"}
)
_DEFAULT_HISTORY_LIMIT = 30
_MAX_HISTORY_LIMIT = 500
_DEFAULT_OI_TIMEFRAME = "1h"
_DEFAULT_LSR_TIMEFRAME = "1h"

# Single retry on ccxt.RequestTimeout in `_call`. BTC funding-rate fetches
# against Binance Futures occasionally timeout under network load (BTC is
# the heaviest-traffic perp). The retry adds at most ~0.5s latency on the
# failure path and removes the transient-error class entirely from
# caller-facing envelopes — most second attempts succeed within ccxt's
# default timeout window. Module-level so tests can monkeypatch the
# backoff to zero.
_TIMEOUT_RETRY_MAX_ATTEMPTS = 2
_TIMEOUT_RETRY_BACKOFF_SECONDS = 0.5


class RateLimitedError(Exception):
    """Local futures-bucket drain — no ccxt call was made."""


class BadSymbolError(Exception):
    """ccxt reported the symbol is unknown on Binance Futures."""


class ExchangeError(Exception):
    """Catch-all for other ccxt failures; carries the exception class name."""


class NotSupportedError(Exception):
    """Requested endpoint isn't exposed on Binance free tier (needs auth)."""


class BinanceFuturesClient:
    def __init__(
        self,
        exchange: Any | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        self._exchange = exchange or ccxt.binance(
            {"enableRateLimit": False, "options": {"defaultType": "future"}}
        )
        # Binance Futures public weight limits are generous; mirror spot's
        # 60-per-minute bucket for simplicity and safety.
        self._bucket = bucket or TokenBucket(
            capacity=60, refill_rate=60, refill_interval_seconds=60
        )
        self._cache = cache or TTLCache()

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise RateLimitedError()

    def _call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        """Invoke ``fn`` with one retry on ``ccxt.RequestTimeout``.

        Other ccxt exception classes are NOT retried — bad symbols and
        unsupported endpoints are permanent; retrying rate-limit errors
        would amplify the pressure that caused them. ``RequestTimeout``
        is the only class with high-confidence retry value.
        """
        timeout_attempts = 0
        while True:
            try:
                return fn(*args, **kwargs)
            except ccxt.RequestTimeout as exc:
                timeout_attempts += 1
                if timeout_attempts >= _TIMEOUT_RETRY_MAX_ATTEMPTS:
                    raise ExchangeError("RequestTimeout") from exc
                if _TIMEOUT_RETRY_BACKOFF_SECONDS > 0:
                    time.sleep(_TIMEOUT_RETRY_BACKOFF_SECONDS)
                continue
            except ccxt.BadSymbol as exc:
                raise BadSymbolError(str(exc)) from exc
            except ccxt.NotSupported as exc:
                raise NotSupportedError(str(exc)) from exc
            except ccxt.RateLimitExceeded as exc:
                raise RateLimitedError(str(exc)) from exc
            except ccxt.BaseError as exc:
                raise ExchangeError(type(exc).__name__) from exc

    def fetch_funding_rate_history(
        self, symbol: str, history_limit: int = _DEFAULT_HISTORY_LIMIT
    ) -> list[dict[str, Any]]:
        if not 1 <= history_limit <= _MAX_HISTORY_LIMIT:
            raise ValueError(f"history_limit must be 1..{_MAX_HISTORY_LIMIT}")

        cache_key = ("funding_rate_history", symbol, history_limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(
            self._exchange.fetch_funding_rate_history, symbol, None, history_limit
        )

        rows: list[dict[str, Any]] = []
        for entry in raw:
            rows.append(
                {
                    "symbol": str(entry.get("symbol") or symbol),
                    "timestamp_ms": (
                        int(entry["timestamp"]) if entry.get("timestamp") is not None else None
                    ),
                    "funding_rate": (
                        float(entry["fundingRate"])
                        if entry.get("fundingRate") is not None
                        else None
                    ),
                    "mark_price": (
                        float(entry["markPrice"]) if entry.get("markPrice") is not None else None
                    ),
                }
            )
        self._cache.set(cache_key, rows)
        return rows

    def fetch_open_interest_history(
        self,
        symbol: str,
        timeframe: str = _DEFAULT_OI_TIMEFRAME,
        limit: int = _DEFAULT_HISTORY_LIMIT,
    ) -> list[dict[str, Any]]:
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"unsupported timeframe: {timeframe}")
        if not 1 <= limit <= _MAX_HISTORY_LIMIT:
            raise ValueError(f"limit must be 1..{_MAX_HISTORY_LIMIT}")

        cache_key = ("open_interest_history", symbol, timeframe, limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(
            self._exchange.fetch_open_interest_history, symbol, timeframe, None, limit
        )

        rows: list[dict[str, Any]] = []
        for entry in raw:
            rows.append(
                {
                    "symbol": str(entry.get("symbol") or symbol),
                    "timestamp_ms": (
                        int(entry["timestamp"]) if entry.get("timestamp") is not None else None
                    ),
                    "open_interest_amount": (
                        float(entry["openInterestAmount"])
                        if entry.get("openInterestAmount") is not None
                        else None
                    ),
                    "open_interest_value": (
                        float(entry["openInterestValue"])
                        if entry.get("openInterestValue") is not None
                        else None
                    ),
                }
            )
        self._cache.set(cache_key, rows)
        return rows

    def fetch_long_short_ratio_history(
        self,
        symbol: str,
        timeframe: str = _DEFAULT_LSR_TIMEFRAME,
        limit: int = _DEFAULT_HISTORY_LIMIT,
    ) -> list[dict[str, Any]]:
        if timeframe not in SUPPORTED_TIMEFRAMES:
            raise ValueError(f"unsupported timeframe: {timeframe}")
        if not 1 <= limit <= _MAX_HISTORY_LIMIT:
            raise ValueError(f"limit must be 1..{_MAX_HISTORY_LIMIT}")

        cache_key = ("long_short_ratio_history", symbol, timeframe, limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        raw = self._call(
            self._exchange.fetch_long_short_ratio_history, symbol, timeframe, None, limit
        )

        rows: list[dict[str, Any]] = []
        for entry in raw:
            rows.append(
                {
                    "symbol": str(entry.get("symbol") or symbol),
                    "timestamp_ms": (
                        int(entry["timestamp"]) if entry.get("timestamp") is not None else None
                    ),
                    "long_short_ratio": (
                        float(entry["longShortRatio"])
                        if entry.get("longShortRatio") is not None
                        else None
                    ),
                }
            )
        self._cache.set(cache_key, rows)
        return rows

    def fetch_liquidations(self, symbol: str) -> list[dict[str, Any]]:
        """Historical liquidations require a signed Binance request.

        Always raises `NotSupportedError` on the free tier. The server
        translates this into a structured null-with-reason envelope so the
        analyst can treat missing liquidation data as an explicit gap.
        """
        raise NotSupportedError("binance_historical_liquidations_require_auth")
