"""Unit tests for BinanceFuturesClient (ccxt mocked)."""

from __future__ import annotations

from typing import Any

import ccxt
import pytest

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.derivs.client import (
    BadSymbolError,
    BinanceFuturesClient,
    ExchangeError,
    NotSupportedError,
    RateLimitedError,
)
from caimts.mcp_servers.ta.cache import TTLCache


class _FakeExchange:
    """Minimal ccxt-shaped stand-in for Binance Futures."""

    def __init__(self) -> None:
        self.funding_calls = 0
        self.oi_calls = 0
        self.lsr_calls = 0
        self.bad_symbol = False
        self.rate_limit_exceeded = False
        self.generic_error = False
        # Number of leading calls (across all fetch_* methods) that raise
        # ccxt.RequestTimeout before succeeding. Decremented on each call.
        # Set to 1 to simulate a transient timeout that recovers on retry;
        # set to >= _TIMEOUT_RETRY_MAX_ATTEMPTS to simulate a persistent failure.
        self.timeout_attempts = 0

    def _maybe_raise(self, symbol: str) -> None:
        if self.timeout_attempts > 0:
            self.timeout_attempts -= 1
            raise ccxt.RequestTimeout("simulated transient timeout")
        if self.bad_symbol:
            raise ccxt.BadSymbol(symbol)
        if self.rate_limit_exceeded:
            raise ccxt.RateLimitExceeded("upstream 429")
        if self.generic_error:
            raise ccxt.NetworkError("simulated")

    def fetch_funding_rate_history(
        self, symbol: str, since: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        self.funding_calls += 1
        self._maybe_raise(symbol)
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 28800_000,  # 8h funding cycles
                "fundingRate": 0.0001 * (i - 1),
                "markPrice": 20000.0 + i,
            }
            for i in range(n)
        ]

    def fetch_open_interest_history(
        self,
        symbol: str,
        timeframe: str = "5m",
        since: int | None = None,
        limit: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        self.oi_calls += 1
        self._maybe_raise(symbol)
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 3_600_000,
                "openInterestAmount": 100000.0 + i,
                "openInterestValue": (100000.0 + i) * 20000.0,
            }
            for i in range(n)
        ]

    def fetch_long_short_ratio_history(
        self,
        symbol: str | None = None,
        timeframe: str | None = None,
        since: int | None = None,
        limit: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        self.lsr_calls += 1
        self._maybe_raise(symbol or "BTC/USDT")
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 3_600_000,
                "longShortRatio": 1.0 + i * 0.05,
            }
            for i in range(n)
        ]


def _make_client(bucket: TokenBucket | None = None) -> tuple[BinanceFuturesClient, _FakeExchange]:
    exchange = _FakeExchange()
    client = BinanceFuturesClient(
        exchange=exchange,
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )
    return client, exchange


# ---------- fetch_funding_rate_history -------------------------------------


def test_funding_rate_normalizes_payload() -> None:
    client, exchange = _make_client()
    rows = client.fetch_funding_rate_history("BTC/USDT", history_limit=3)
    assert len(rows) == 3
    assert set(rows[0].keys()) == {"symbol", "timestamp_ms", "funding_rate", "mark_price"}
    assert rows[0]["symbol"] == "BTC/USDT"
    assert isinstance(rows[0]["funding_rate"], float)
    assert isinstance(rows[0]["timestamp_ms"], int)
    assert exchange.funding_calls == 1


def test_funding_rate_cached_on_second_call() -> None:
    client, exchange = _make_client()
    client.fetch_funding_rate_history("BTC/USDT", history_limit=3)
    client.fetch_funding_rate_history("BTC/USDT", history_limit=3)
    assert exchange.funding_calls == 1


def test_funding_rate_validates_limit() -> None:
    client, _ = _make_client()
    with pytest.raises(ValueError, match="history_limit must be"):
        client.fetch_funding_rate_history("BTC/USDT", history_limit=0)
    with pytest.raises(ValueError, match="history_limit must be"):
        client.fetch_funding_rate_history("BTC/USDT", history_limit=10_000)


def test_funding_rate_bad_symbol_translates() -> None:
    client, exchange = _make_client()
    exchange.bad_symbol = True
    with pytest.raises(BadSymbolError):
        client.fetch_funding_rate_history("XYZ/USDT")


def test_funding_rate_rate_limit_bucket_drain() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    client, exchange = _make_client(bucket=drained)
    with pytest.raises(RateLimitedError):
        client.fetch_funding_rate_history("BTC/USDT")
    assert exchange.funding_calls == 0


def test_funding_rate_upstream_rate_limit_translates() -> None:
    client, exchange = _make_client()
    exchange.rate_limit_exceeded = True
    with pytest.raises(RateLimitedError):
        client.fetch_funding_rate_history("BTC/USDT")


def test_funding_rate_generic_error_translates() -> None:
    client, exchange = _make_client()
    exchange.generic_error = True
    with pytest.raises(ExchangeError):
        client.fetch_funding_rate_history("BTC/USDT")


def test_funding_rate_request_timeout_retries_once_and_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One transient timeout → retry → success within the same call.

    BTC funding-rate fetches against Binance Futures hit ccxt.RequestTimeout
    occasionally under network load. The client retries once before
    surfacing the error so callers don't see transient failures.
    """
    monkeypatch.setattr(
        "caimts.mcp_servers.derivs.client._TIMEOUT_RETRY_BACKOFF_SECONDS", 0.0
    )
    client, exchange = _make_client()
    exchange.timeout_attempts = 1  # fail once, then succeed
    rows = client.fetch_funding_rate_history("BTC/USDT", history_limit=3)
    assert len(rows) == 3
    assert exchange.funding_calls == 2  # one failed + one succeeded


def test_funding_rate_request_timeout_persistent_translates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two consecutive timeouts → ExchangeError('RequestTimeout').

    The retry budget is exactly one — a second timeout surfaces as a
    caller-visible error rather than retrying indefinitely.
    """
    monkeypatch.setattr(
        "caimts.mcp_servers.derivs.client._TIMEOUT_RETRY_BACKOFF_SECONDS", 0.0
    )
    client, exchange = _make_client()
    exchange.timeout_attempts = 2  # fail both attempts
    with pytest.raises(ExchangeError) as exc_info:
        client.fetch_funding_rate_history("BTC/USDT")
    assert "RequestTimeout" in str(exc_info.value)
    assert exchange.funding_calls == 2


# ---------- fetch_open_interest_history -------------------------------------


def test_open_interest_normalizes_payload() -> None:
    client, _ = _make_client()
    rows = client.fetch_open_interest_history("BTC/USDT", timeframe="1h", limit=3)
    assert set(rows[0].keys()) == {
        "symbol",
        "timestamp_ms",
        "open_interest_amount",
        "open_interest_value",
    }
    assert isinstance(rows[0]["open_interest_amount"], float)


def test_open_interest_validates_timeframe() -> None:
    client, _ = _make_client()
    with pytest.raises(ValueError, match="unsupported timeframe"):
        client.fetch_open_interest_history("BTC/USDT", timeframe="7m")


def test_open_interest_cached_on_second_call() -> None:
    client, exchange = _make_client()
    client.fetch_open_interest_history("BTC/USDT", timeframe="1h", limit=3)
    client.fetch_open_interest_history("BTC/USDT", timeframe="1h", limit=3)
    assert exchange.oi_calls == 1


# ---------- fetch_long_short_ratio_history ----------------------------------


def test_long_short_ratio_normalizes_payload() -> None:
    client, _ = _make_client()
    rows = client.fetch_long_short_ratio_history("BTC/USDT", timeframe="1h", limit=3)
    assert set(rows[0].keys()) == {"symbol", "timestamp_ms", "long_short_ratio"}
    assert rows[0]["long_short_ratio"] == pytest.approx(1.0)


def test_long_short_ratio_validates_timeframe() -> None:
    client, _ = _make_client()
    with pytest.raises(ValueError, match="unsupported timeframe"):
        client.fetch_long_short_ratio_history("BTC/USDT", timeframe="3m")


# ---------- fetch_liquidations (unsupported on free tier) -------------------


def test_fetch_liquidations_always_raises_not_supported() -> None:
    client, _ = _make_client()
    with pytest.raises(NotSupportedError):
        client.fetch_liquidations("BTC/USDT")
