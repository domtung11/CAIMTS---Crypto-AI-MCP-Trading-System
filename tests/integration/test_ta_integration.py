"""Network-gated integration test for the TA MCP server.

Marked `@pytest.mark.network` — skipped by default. Run with:
    uv run pytest -m network tests/integration/test_ta_integration.py

These hit real Binance + CoinGecko endpoints; keep requests minimal.
"""

from __future__ import annotations

import pytest

from caimts.mcp_servers.ta import server as ta_server


@pytest.fixture(autouse=True)
def reset_globals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ta_server, "_binance_client", None)
    monkeypatch.setattr(ta_server, "_coingecko_client", None)


@pytest.mark.network
def test_live_ohlcv_btc_1d() -> None:
    result = ta_server.get_ohlcv("BTC/USDT", "1d", 5)
    assert result["status"] == "ok", result
    data = result["data"]
    assert len(data) == 5
    last = data[-1]
    assert last["close"] > 0
    assert last["volume"] >= 0


@pytest.mark.network
def test_live_market_summary_btc() -> None:
    result = ta_server.get_market_summary("BTC/USDT")
    assert result["status"] == "ok", result
    data = result["data"]
    assert data["last"] > 0
    # CoinGecko free tier sometimes rate-limits in busy windows; tolerate
    # a populated reason but assert that when cap IS returned, it's > 0.
    if data["market_cap_reason"] is None:
        assert data["market_cap"] is not None
        assert data["market_cap"] > 0


@pytest.mark.network
def test_live_indicators_btc() -> None:
    result = ta_server.get_indicators("BTC/USDT", "1d", ["rsi", "ema50"], limit=200)
    assert result["status"] == "ok", result
    data = result["data"]
    assert "rsi" in data
    assert "ema50" in data
    assert data["rsi"]["latest"] is not None
    assert 0 <= data["rsi"]["latest"] <= 100


@pytest.mark.network
def test_live_orderbook_btc() -> None:
    result = ta_server.get_orderbook_depth("BTC/USDT", 5)
    assert result["status"] == "ok", result
    data = result["data"]
    assert len(data["bids"]) > 0
    assert len(data["asks"]) > 0
    # Book invariant: best bid < best ask.
    assert data["bids"][0][0] < data["asks"][0][0]
