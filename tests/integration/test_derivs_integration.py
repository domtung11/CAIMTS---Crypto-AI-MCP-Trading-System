"""Network-gated end-to-end smoke test for the derivs MCP server.

Run with: `uv run pytest tests/integration/ -m network`.
"""

from __future__ import annotations

import pytest

from caimts.mcp_servers.derivs import server as derivs_server


@pytest.fixture(autouse=True)
def reset_singleton() -> None:
    derivs_server._client = None


@pytest.mark.network
def test_funding_rate_live_binance() -> None:
    result = derivs_server.get_funding_rate("BTC/USDT", history_limit=5)
    assert result["status"] == "ok"
    rows = result["data"]
    assert len(rows) == 5
    assert rows[0]["funding_rate"] is not None
    assert rows[0]["timestamp_ms"] is not None


@pytest.mark.network
def test_open_interest_live_binance() -> None:
    result = derivs_server.get_open_interest("BTC/USDT", timeframe="1h", limit=5)
    assert result["status"] == "ok"
    rows = result["data"]
    assert len(rows) == 5
    assert rows[0]["open_interest_amount"] is not None


@pytest.mark.network
def test_long_short_ratio_live_binance() -> None:
    result = derivs_server.get_long_short_ratio("BTC/USDT", timeframe="1h", limit=5)
    assert result["status"] == "ok"
    rows = result["data"]
    assert len(rows) == 5
    assert rows[0]["long_short_ratio"] is not None


@pytest.mark.network
def test_liquidations_degrades_gracefully() -> None:
    result = derivs_server.get_liquidations("BTC/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    assert "reason" in result
