"""Network-gated integration tests for the onchain MCP server.

Covers two data sources:
- **Santiment (STORY-003)** — skipped unless `SANTIMENT_API_KEY` is set.
  Confirms the null-with-reason contract for free-tier-gated metrics.
- **DeFiLlama (STORY-003b)** — runs whenever network is reachable; no key
  required. Validates the three new keyless tools against real chain data.

Run with: `uv run pytest tests/integration/test_onchain_integration.py -m network`.
"""

from __future__ import annotations

import os

import pytest

from caimts.mcp_servers.onchain import server as onchain_server

_HAS_KEY = bool(os.environ.get("SANTIMENT_API_KEY"))
_SKIP_REASON = "SANTIMENT_API_KEY not set"


@pytest.fixture(autouse=True)
def reset_singleton() -> None:
    onchain_server._provider = None
    onchain_server._defillama_client = None


@pytest.mark.network
@pytest.mark.skipif(not _HAS_KEY, reason=_SKIP_REASON)
def test_network_metrics_returns_real_data_for_bitcoin() -> None:
    result = onchain_server.get_network_metrics("BTC/USDT", window_days=3)
    assert result["status"] == "ok"
    assert result["data"] is not None
    data = result["data"]
    assert data["daily_active_addresses_latest"] is not None
    assert isinstance(data["daily_active_addresses_latest"], float)
    assert len(data["series"]) >= 1


@pytest.mark.network
@pytest.mark.skipif(not _HAS_KEY, reason=_SKIP_REASON)
def test_exchange_flows_degrades_gracefully_on_free_tier() -> None:
    """Free tier gates exchange flows for recent windows — expect a
    structured null-with-reason envelope, not a crash."""
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=1)
    assert result["status"] == "ok"
    assert result["data"] is None
    # Accept either requires_pro_plan (current window gated) or a real
    # response shape if the user has upgraded since test-write time.
    assert result["reason"] in {"requires_pro_plan", "rate_limited"}


@pytest.mark.network
@pytest.mark.skipif(not _HAS_KEY, reason=_SKIP_REASON)
def test_whale_activity_degrades_gracefully_on_free_tier() -> None:
    result = onchain_server.get_whale_activity(
        "BTC/USDT", threshold_usd=100_000, window_days=1
    )
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] in {"requires_pro_plan", "rate_limited"}


@pytest.mark.network
@pytest.mark.skipif(not _HAS_KEY, reason=_SKIP_REASON)
def test_unknown_ticker_returns_unknown_slug() -> None:
    result = onchain_server.get_network_metrics("FAKECOIN/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] == "unknown_slug"


# ---------- DeFiLlama integration (keyless, STORY-003b) -------------------


@pytest.mark.network
def test_chain_tvl_live_ethereum() -> None:
    result = onchain_server.get_chain_tvl("ETH/USDT", window_days=7)
    assert result["status"] == "ok"
    assert result["provider"] == "defillama"
    data = result["data"]
    assert data is not None
    assert data["chain"] == "Ethereum"
    assert data["current_tvl"] is not None
    assert data["current_tvl"] > 0
    assert len(data["series"]) >= 1


@pytest.mark.network
def test_dex_volume_live_ethereum() -> None:
    result = onchain_server.get_dex_volume("ETH/USDT", window_days=1)
    assert result["status"] == "ok"
    assert result["provider"] == "defillama"
    data = result["data"]
    assert data is not None
    assert data["chain"] == "Ethereum"
    assert data["total_volume"] is not None


@pytest.mark.network
def test_stablecoin_supply_live_ethereum() -> None:
    result = onchain_server.get_stablecoin_supply("ETH/USDT", window_days=7)
    assert result["status"] == "ok"
    assert result["provider"] == "defillama"
    data = result["data"]
    assert data is not None
    assert data["chain"] == "Ethereum"
    # Ethereum stablecoin supply should be in the tens of billions of USD.
    assert data["current_supply_usd"] is not None
    assert data["current_supply_usd"] > 10_000_000_000


@pytest.mark.network
def test_unknown_ticker_returns_not_a_defi_chain_for_defillama_tools() -> None:
    result = onchain_server.get_chain_tvl("FAKECOIN/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] == "not_a_defi_chain"
