"""Tool-level tests for the derivatives MCP server.

Call tool functions directly (bypassing the MCP transport) with a
deterministic fake client installed in place of the module-level
singleton.
"""

from __future__ import annotations

from typing import Any

import pytest

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.derivs import server as derivs_server
from caimts.mcp_servers.derivs.client import (
    BinanceFuturesClient,
)
from caimts.mcp_servers.ta.cache import TTLCache


class _FakeFuturesExchange:
    def __init__(self) -> None:
        self.funding_calls = 0
        self.oi_calls = 0
        self.lsr_calls = 0

    def fetch_funding_rate_history(
        self, symbol: str, since: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        self.funding_calls += 1
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 28800_000,
                "fundingRate": 0.0001,
                "markPrice": 20000.0,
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
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 3_600_000,
                "openInterestAmount": 100000.0,
                "openInterestValue": 2_000_000_000.0,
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
        n = limit or 3
        return [
            {
                "symbol": symbol,
                "timestamp": 1_700_000_000_000 + i * 3_600_000,
                "longShortRatio": 1.1,
            }
            for i in range(n)
        ]


@pytest.fixture(autouse=True)
def reset_server_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(derivs_server, "_client", None)


def _install(
    monkeypatch: pytest.MonkeyPatch,
    bucket: TokenBucket | None = None,
) -> _FakeFuturesExchange:
    exchange = _FakeFuturesExchange()
    client = BinanceFuturesClient(
        exchange=exchange,
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )
    monkeypatch.setattr(derivs_server, "_client", client)
    return exchange


# ---------- get_funding_rate ----------------------------------------------


def test_get_funding_rate_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_funding_rate("BTC/USDT", history_limit=3)
    assert result["status"] == "ok"
    data = result["data"]
    assert len(data) == 3
    assert set(data[0].keys()) == {"symbol", "timestamp_ms", "funding_rate", "mark_price"}


def test_get_funding_rate_invalid_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_funding_rate("BTC/USDT", history_limit=0)
    assert result == {"status": "error", "reason": "invalid_limit"}


def test_get_funding_rate_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    _install(monkeypatch, bucket=drained)
    result = derivs_server.get_funding_rate("BTC/USDT")
    assert result["status"] == "rate_limited"


# ---------- get_open_interest ---------------------------------------------


def test_get_open_interest_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_open_interest("BTC/USDT", timeframe="1h", limit=3)
    assert result["status"] == "ok"
    data = result["data"]
    assert len(data) == 3
    assert set(data[0].keys()) == {
        "symbol",
        "timestamp_ms",
        "open_interest_amount",
        "open_interest_value",
    }


def test_get_open_interest_unknown_timeframe(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_open_interest("BTC/USDT", timeframe="3m")
    assert result == {"status": "error", "reason": "unknown_timeframe"}


# ---------- get_long_short_ratio -----------------------------------------


def test_get_long_short_ratio_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_long_short_ratio("BTC/USDT", timeframe="1h", limit=3)
    assert result["status"] == "ok"
    data = result["data"]
    assert len(data) == 3
    assert set(data[0].keys()) == {"symbol", "timestamp_ms", "long_short_ratio"}


def test_get_long_short_ratio_unknown_timeframe(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_long_short_ratio("BTC/USDT", timeframe="2m")
    assert result == {"status": "error", "reason": "unknown_timeframe"}


# ---------- get_liquidations (null-with-reason on free tier) --------------


def test_get_liquidations_returns_null_with_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    result = derivs_server.get_liquidations("BTC/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    assert "reason" in result
    assert "liquidations" in result["reason"] or "auth" in result["reason"]
