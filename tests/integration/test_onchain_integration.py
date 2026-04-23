"""Network-gated integration tests for the onchain MCP server.

Covers three data sources:
- **CoinMetrics Community (STORY-003c)** — keyless REST; runs whenever
  network is reachable. Validates real `get_network_metrics` returns.
- **Alchemy (STORY-003d)** — authenticated JSON-RPC; skipped unless
  `ALCHEMY_API_KEY` is set in the environment.
- **DeFiLlama (STORY-003b)** — runs whenever network is reachable; no
  key required. Validates the three keyless tools against real chain data.

Run with: `uv run pytest tests/integration/test_onchain_integration.py -m network`.
"""

from __future__ import annotations

import os

import pytest

from caimts.mcp_servers.onchain import server as onchain_server

_HAS_ALCHEMY_KEY = bool(os.environ.get("ALCHEMY_API_KEY"))
_ALCHEMY_SKIP_REASON = "ALCHEMY_API_KEY not set"


@pytest.fixture(autouse=True)
def reset_singleton() -> None:
    onchain_server._provider = None
    onchain_server._defillama_client = None


# ---------- CoinMetrics (keyless, STORY-003c) -----------------------------


@pytest.mark.network
def test_network_metrics_live_bitcoin() -> None:
    result = onchain_server.get_network_metrics("BTC/USDT", window_days=3)
    assert result["status"] == "ok"
    assert result["provider"] == "coinmetrics"
    assert result["data"] is not None
    data = result["data"]
    # BTC consistently records >100k daily active addresses.
    assert data["daily_active_addresses_latest"] is not None
    assert data["daily_active_addresses_latest"] > 10_000
    assert len(data["series"]) >= 1


@pytest.mark.network
def test_network_metrics_live_ethereum() -> None:
    result = onchain_server.get_network_metrics("ETH/USDT", window_days=3)
    assert result["status"] == "ok"
    assert result["provider"] == "coinmetrics"
    assert result["data"] is not None


@pytest.mark.network
def test_unknown_ticker_returns_unknown_slug() -> None:
    result = onchain_server.get_network_metrics("FAKECOIN/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    # CoinMetrics rejects the slug (unknown_slug). Composite then tries
    # Alchemy which returns `no_coverage` for network_metrics (live) or
    # `auth_error` (stub, no key). All three are valid "structured miss"
    # envelopes — the only failure mode we'd flag is a crash or a
    # success with data.
    assert result["reason"] in {"unknown_slug", "no_coverage", "auth_error"}


# ---------- Alchemy (auth-gated, STORY-003d) ------------------------------


@pytest.mark.network
@pytest.mark.skipif(not _HAS_ALCHEMY_KEY, reason=_ALCHEMY_SKIP_REASON)
def test_exchange_flows_live_ethereum() -> None:
    result = onchain_server.get_exchange_flows("ETH/USDT", window_days=1)
    assert result["status"] == "ok"
    assert result["provider"] == "alchemy"
    assert result["data"] is not None
    data = result["data"]
    assert "inflow_count" in data
    assert "outflow_count" in data
    assert "net_flow_usd" in data
    # Counts are non-negative integers.
    assert data["inflow_count"] >= 0
    assert data["outflow_count"] >= 0
    # Ethereum has curated addresses → at least one address queried.
    assert data["exchange_address_count"] > 0


@pytest.mark.network
@pytest.mark.skipif(not _HAS_ALCHEMY_KEY, reason=_ALCHEMY_SKIP_REASON)
def test_whale_activity_live_ethereum_1m_threshold() -> None:
    result = onchain_server.get_whale_activity(
        "ETH/USDT", threshold_usd=1_000_000, window_days=1
    )
    assert result["status"] == "ok"
    assert result["provider"] == "alchemy"
    # May return `price_unavailable` if Binance is throttling — accept
    # either a real response shape or a structured miss.
    if result["data"] is not None:
        data = result["data"]
        assert "count" in data
        assert "spot_price_usd" in data
        assert data["spot_price_usd"] is not None
        assert data["spot_price_usd"] > 0
    else:
        assert result["reason"] in {
            "price_unavailable",
            "rate_limited",
            "http_error",
        }


@pytest.mark.network
def test_exchange_flows_btc_returns_chain_not_supported() -> None:
    """Alchemy's route map excludes BTC (native on Bitcoin, not EVM).
    The composite tries CoinMetrics (no_coverage) then Alchemy which
    returns `chain_not_supported` — that's what surfaces as the
    composite's final reason. With no key, auth_error fires instead.
    """
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=1)
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] in {"chain_not_supported", "auth_error"}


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
