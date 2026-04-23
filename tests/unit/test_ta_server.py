"""Tool-level tests for the TA MCP server.

We call the tool functions directly (bypassing the MCP transport) and
patch `_binance_client` / `_coingecko_client` with deterministic fakes.
"""

from __future__ import annotations

from typing import Any

import ccxt
import pytest

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta import server as ta_server
from caimts.mcp_servers.ta.cache import TTLCache
from caimts.mcp_servers.ta.client import BinanceClient
from caimts.mcp_servers.ta.coingecko import MarketCapResult


class _FakeExchange:
    """Minimal ccxt-shaped fake exchange.

    Records call counts so tests can assert caching.
    """

    def __init__(self) -> None:
        self.ohlcv_calls = 0
        self.ticker_calls = 0
        self.orderbook_calls = 0
        self.symbols_error: bool = False

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        since: int | None = None,
        limit: int | None = None,
    ) -> list[list[float]]:
        self.ohlcv_calls += 1
        if self.symbols_error:
            raise ccxt.BadSymbol(symbol)
        rows: list[list[float]] = []
        base = 20000.0
        for i in range(limit or 10):
            ts = 1_577_836_800_000 + i * 86_400_000
            rows.append([ts, base, base + 1, base - 1, base + 0.5, 100.0])
        return rows

    def fetch_ticker(self, symbol: str) -> dict[str, Any]:
        self.ticker_calls += 1
        if self.symbols_error:
            raise ccxt.BadSymbol(symbol)
        return {"last": 20000.0, "percentage": 1.5, "baseVolume": 1234.5, "quoteVolume": 6789.0}

    def fetch_order_book(self, symbol: str, limit: int = 20) -> dict[str, Any]:
        self.orderbook_calls += 1
        if self.symbols_error:
            raise ccxt.BadSymbol(symbol)
        return {
            "bids": [[19999.0, 1.0], [19998.0, 2.0]],
            "asks": [[20001.0, 1.0], [20002.0, 2.0]],
            "timestamp": 1_577_836_800_000,
        }


class _FakeCoinGecko:
    def __init__(self, result: MarketCapResult) -> None:
        self.result = result
        self.calls = 0

    def get_market_cap(self, base_symbol: str) -> MarketCapResult:
        self.calls += 1
        return self.result


@pytest.fixture(autouse=True)
def reset_globals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset module-level clients between tests."""
    monkeypatch.setattr(ta_server, "_binance_client", None)
    monkeypatch.setattr(ta_server, "_coingecko_client", None)


def _install_binance(
    monkeypatch: pytest.MonkeyPatch,
    bucket: TokenBucket | None = None,
) -> _FakeExchange:
    exchange = _FakeExchange()
    client = BinanceClient(
        exchange=exchange,
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )
    monkeypatch.setattr(ta_server, "_binance_client", client)
    return exchange


def _install_coingecko(monkeypatch: pytest.MonkeyPatch, result: MarketCapResult) -> _FakeCoinGecko:
    fake = _FakeCoinGecko(result)
    monkeypatch.setattr(ta_server, "_coingecko_client", fake)
    return fake


def test_get_ohlcv_returns_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    exchange = _install_binance(monkeypatch)
    result = ta_server.get_ohlcv("BTC/USDT", "1d", 5)
    assert result["status"] == "ok"
    data = result["data"]
    assert len(data) == 5
    assert set(data[0].keys()) == {"timestamp_ms", "open", "high", "low", "close", "volume"}
    assert all(isinstance(v, (int, float)) for v in data[0].values())
    assert exchange.ohlcv_calls == 1


def test_get_ohlcv_second_call_hits_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    exchange = _install_binance(monkeypatch)
    ta_server.get_ohlcv("BTC/USDT", "1d", 5)
    ta_server.get_ohlcv("BTC/USDT", "1d", 5)
    assert exchange.ohlcv_calls == 1


def test_get_ohlcv_unknown_timeframe(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    result = ta_server.get_ohlcv("BTC/USDT", "3m", 5)
    assert result == {"status": "error", "reason": "unknown_timeframe"}


def test_get_ohlcv_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    _install_binance(monkeypatch, bucket=drained)
    result = ta_server.get_ohlcv("BTC/USDT", "1d", 5)
    assert result["status"] == "rate_limited"
    assert result["retry_after"] == 1.0


def test_get_ohlcv_bad_symbol(monkeypatch: pytest.MonkeyPatch) -> None:
    exchange = _install_binance(monkeypatch)
    exchange.symbols_error = True
    result = ta_server.get_ohlcv("XYZ/USDT", "1d", 5)
    assert result == {"status": "error", "reason": "BadSymbol"}


def test_get_indicators_envelope_for_each_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    result = ta_server.get_indicators("BTC/USDT", "1d", ["rsi", "ema20"], limit=60)
    assert result["status"] == "ok"
    data = result["data"]
    assert set(data.keys()) == {"rsi", "ema20"}
    for key in ("rsi", "ema20"):
        assert "latest" in data[key]
        assert "series" in data[key]


def test_get_indicators_unknown_indicator(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    result = ta_server.get_indicators("BTC/USDT", "1d", ["made_up"])
    assert result["status"] == "error"
    assert result["reason"].startswith("unknown_indicator")


def test_get_market_summary_with_market_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    _install_coingecko(monkeypatch, MarketCapResult(value=1e12, reason=None))
    result = ta_server.get_market_summary("BTC/USDT")
    assert result["status"] == "ok"
    data = result["data"]
    assert data["symbol"] == "BTC/USDT"
    assert data["last"] == 20000.0
    assert data["market_cap"] == 1e12
    assert data["market_cap_reason"] is None


def test_get_market_summary_degrades_on_coingecko_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    _install_coingecko(monkeypatch, MarketCapResult(value=None, reason="no_coingecko_match"))
    result = ta_server.get_market_summary("XYZ/USDT")
    assert result["status"] == "ok"
    data = result["data"]
    assert data["market_cap"] is None
    assert data["market_cap_reason"] == "no_coingecko_match"
    # Binance-sourced fields still intact.
    assert data["last"] == 20000.0
    assert data["base_volume"] == 1234.5


def test_get_market_summary_degrades_on_coingecko_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_binance(monkeypatch)
    _install_coingecko(monkeypatch, MarketCapResult(value=None, reason="rate_limited"))
    result = ta_server.get_market_summary("BTC/USDT")
    assert result["status"] == "ok"
    data = result["data"]
    assert data["market_cap"] is None
    assert data["market_cap_reason"] == "rate_limited"


def test_get_market_summary_binance_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    _install_binance(monkeypatch, bucket=drained)
    # CoinGecko shouldn't be reached if Binance fails first.
    fake_cg = _install_coingecko(monkeypatch, MarketCapResult(value=1.0, reason=None))
    result = ta_server.get_market_summary("BTC/USDT")
    assert result["status"] == "rate_limited"
    assert fake_cg.calls == 0


def test_get_orderbook_depth(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_binance(monkeypatch)
    result = ta_server.get_orderbook_depth("BTC/USDT", 10)
    assert result["status"] == "ok"
    data = result["data"]
    assert data["bids"] == [[19999.0, 1.0], [19998.0, 2.0]]
    assert data["asks"] == [[20001.0, 1.0], [20002.0, 2.0]]
    assert data["timestamp_ms"] == 1_577_836_800_000
