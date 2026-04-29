"""End-to-end integration test for the deep-mode scan pipeline.

Verifies that real MCP server tool calls can be collected, assembled through
the snapshot assembler, validated via the pydantic ``Snapshot`` model, and
written to disk — all without AI mediation.

Network-gated (``@pytest.mark.network``) — skipped by default. Run with::

    uv run pytest -m network tests/integration/test_deep_scan_integration.py

Tests a single symbol (``ETH/USDT``) which has the richest data coverage
across all four data sources (TA, onchain/DeFiLlama, derivatives, news).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from caimts.common.models import Snapshot
from caimts.mcp_servers.derivs import server as derivs_server
from caimts.mcp_servers.news import server as news_server
from caimts.mcp_servers.onchain import server as onchain_server
from caimts.mcp_servers.ta import server as ta_server
from caimts.snapshots.assembler import assemble_per_asset_responses, assemble_snapshot_dict
from caimts.snapshots.writer import write as write_snapshot

pytestmark = pytest.mark.network

# ── Helpers ───────────────────────────────────────────────────────────


def _reasons(panel: dict[str, object], *keys: str) -> list[str | None]:
    """Extract reason values from a panel dict for skipped-data assertions."""
    return [panel.get(k) for k in keys]  # type: ignore[misc]


# ══════════════════════════════════════════════════════════════════════
# Per-source round-trip
# ══════════════════════════════════════════════════════════════════════


def test_ta_tools_return_valid_envelopes() -> None:
    """TA tools return ok envelopes with expected fields."""
    result = ta_server.get_market_summary("ETH/USDT")
    assert result["status"] == "ok", result
    data = result["data"]
    assert data["last"] > 0
    assert data["symbol"] == "ETH/USDT"

    for tf in ("4h", "1d", "1w"):
        result = ta_server.get_indicators(
            "ETH/USDT", tf, ["rsi", "macd", "ema20", "atr"], latest_only=True
        )
        assert result["status"] == "ok", f"{tf} indicators: {result}"
        assert result["data"] is not None, f"{tf} indicators data is None"
        assert "rsi" in result["data"], f"rsi missing for {tf}"


def test_onchain_tools_return_valid_envelopes() -> None:
    """OnChain tools return structured results (ok + data or ok + reason)."""
    # network_metrics — should succeed for ETH
    result = onchain_server.get_network_metrics("ETH/USDT", window_days=7)
    assert result["status"] == "ok", result
    data = result["data"]
    assert data is not None, "ETH should have CoinMetrics coverage"
    assert data["daily_active_addresses_latest"] is not None

    # chain_tvl — DeFiLlama should return data for Ethereum
    result = onchain_server.get_chain_tvl("ETH/USDT", window_days=7)
    assert result["status"] == "ok", result
    assert result["data"] is not None, "ETH should have DeFiLlama TVL"
    assert result["data"]["chain"] == "Ethereum"

    # dex_volume
    result = onchain_server.get_dex_volume("ETH/USDT", window_days=7)
    assert result["status"] == "ok", result
    assert result["data"] is not None, "ETH should have DEX volume data"

    # stablecoin_supply
    result = onchain_server.get_stablecoin_supply("ETH/USDT", window_days=7)
    assert result["status"] == "ok", result
    assert result["data"] is not None, "ETH should have stablecoin supply data"


def test_derivs_tools_return_valid_envelopes() -> None:
    """Derivs tools return ok envelopes with series data."""
    # funding_rate
    result = derivs_server.get_funding_rate("ETH/USDT")
    assert result["status"] == "ok", result
    assert isinstance(result["data"], list)
    assert len(result["data"]) > 0
    assert "funding_rate" in result["data"][0]

    # open_interest
    result = derivs_server.get_open_interest("ETH/USDT")
    assert result["status"] == "ok", result
    assert isinstance(result["data"], list)
    assert len(result["data"]) > 0
    assert "open_interest_amount" in result["data"][0]

    # long_short_ratio
    result = derivs_server.get_long_short_ratio("ETH/USDT")
    assert result["status"] == "ok", result
    assert isinstance(result["data"], list)
    assert len(result["data"]) > 0
    assert "long_short_ratio" in result["data"][0]


def test_news_tools_return_valid_envelopes() -> None:
    """News tools return ok envelopes (data may be empty/null)."""
    # recent_news — returns RSS items (may be empty)
    result = news_server.get_recent_news("ETH/USDT", hours=24)
    assert result["status"] == "ok", result

    # social_sentiment — may be null (reddit_auth_missing)
    result = news_server.get_social_sentiment("ETH/USDT", window_hours=24)
    assert result["status"] == "ok", result

    # trending_topics — market-wide, should always return ok
    result = news_server.get_trending_topics()
    assert result["status"] == "ok", result
    data = result["data"]
    assert "fear_greed_index" in data


# ══════════════════════════════════════════════════════════════════════
# Full pipeline: fan-out → assemble → validate → write
# ══════════════════════════════════════════════════════════════════════


def test_full_pipeline_assemble_and_validate() -> None:
    """End-to-end: collect real MCP envelopes, assemble, validate via pydantic."""
    symbol = "ETH/USDT"
    indicator_names = ["rsi", "macd", "ema20", "ema50", "sma50", "sma200", "bbands", "atr"]

    # ── Collect all 13 envelopes ──────────────────────────────────
    responses = {
        "market_summary": ta_server.get_market_summary(symbol),
        "indicators_4h": ta_server.get_indicators(symbol, "4h", indicator_names, latest_only=True),
        "indicators_1d": ta_server.get_indicators(symbol, "1d", indicator_names, latest_only=True),
        "indicators_1w": ta_server.get_indicators(symbol, "1w", indicator_names, latest_only=True),
        "network_metrics": onchain_server.get_network_metrics(symbol, window_days=7),
        "chain_tvl": onchain_server.get_chain_tvl(symbol, window_days=7),
        "dex_volume": onchain_server.get_dex_volume(symbol, window_days=7),
        "stablecoin_supply": onchain_server.get_stablecoin_supply(symbol, window_days=7),
        "funding_rate": derivs_server.get_funding_rate(symbol),
        "open_interest": derivs_server.get_open_interest(symbol),
        "long_short_ratio": derivs_server.get_long_short_ratio(symbol),
        "recent_news": news_server.get_recent_news(symbol, hours=24),
        "social_sentiment": news_server.get_social_sentiment(symbol, window_hours=24),
    }

    # ── Assemble per-asset ────────────────────────────────────────
    result_symbol, asset = assemble_per_asset_responses(symbol, responses)
    assert result_symbol == symbol
    assert "ta" in asset
    assert "onchain" in asset
    assert "derivatives" in asset
    assert "news_sentiment" in asset

    # ── Smoke-check assembled panels ──────────────────────────────
    ta = asset["ta"]  # type: ignore[index]
    assert ta["last"] > 0  # type: ignore[index]
    assert ta["rsi_4h_latest"] is not None  # type: ignore[index]
    assert ta["rsi_1d_latest"] is not None  # type: ignore[index]
    assert ta["rsi_1w_latest"] is not None  # type: ignore[index]

    # onchain: all 8 sub-keys present (4 data + 4 reasons)
    onchain = asset["onchain"]  # type: ignore[index]
    assert "network_metrics" in onchain
    assert "network_metrics_reason" in onchain
    assert "chain_tvl" in onchain
    assert "chain_tvl_reason" in onchain
    assert "dex_volume" in onchain
    assert "dex_volume_reason" in onchain
    assert "stablecoin_supply" in onchain
    assert "stablecoin_supply_reason" in onchain
    # ETH should have data for all four onchain tools
    assert onchain["network_metrics"] is not None
    assert onchain["chain_tvl"] is not None
    assert onchain["dex_volume"] is not None
    assert onchain["stablecoin_supply"] is not None

    # derivatives: all 8 sub-keys present
    derivatives = asset["derivatives"]  # type: ignore[index]
    assert "funding_rate" in derivatives
    assert "funding_rate_reason" in derivatives
    assert "open_interest" in derivatives
    assert "open_interest_reason" in derivatives
    assert "long_short_ratio" in derivatives
    assert "long_short_ratio_reason" in derivatives
    assert "liquidations" in derivatives
    assert "liquidations_reason" in derivatives
    # liquidations always null-with-reason per spec
    assert derivatives["liquidations"] is None
    assert derivatives["liquidations_reason"] == "binance_historical_liquidations_require_auth"

    # news_sentiment: all 4 sub-keys present
    ns = asset["news_sentiment"]  # type: ignore[index]
    assert "recent_news" in ns
    assert "recent_news_reason" in ns
    assert "social_sentiment" in ns
    assert "social_sentiment_reason" in ns

    # ── Assemble top-level snapshot dict ──────────────────────────
    scan_id = str(uuid.uuid4())
    timestamp = datetime.now(UTC).isoformat()

    snapshot_dict = assemble_snapshot_dict(
        scan_id=scan_id,
        mode="deep",
        timestamp=timestamp,
        duration_seconds=1.23,
        watchlist=["ETH/USDT"],
        watchlist_version="test",
        prescreen_scores={"ETH/USDT": 0.5},
        candidates=["ETH/USDT"],
        per_asset={"ETH/USDT": asset},
        market_pulse_summary="Test pulse",
    )

    # ── Validate via pydantic ─────────────────────────────────────
    snapshot = Snapshot.model_validate(snapshot_dict)
    assert snapshot.schema_version == "1.0"
    assert snapshot.mode == "deep"
    assert snapshot.candidates == ["ETH/USDT"]
    assert snapshot.signals_generated == []
    assert snapshot.market_pulse_summary == "Test pulse"

    # ── Write to disk (smoke test — file is created, then cleaned) ─
    path = write_snapshot(snapshot)
    assert path.exists()
    assert path.name.endswith(".json")


def test_full_pipeline_unmapped_asset_null_with_reason() -> None:
    """Verify that unmapped assets (e.g. DOGE — not a DeFi chain) produce
    null-with-reason onchain entries rather than crashes."""
    symbol = "DOGE/USDT"
    indicator_names = ["rsi", "macd", "ema20", "ema50"]

    responses = {
        "market_summary": ta_server.get_market_summary(symbol),
        "indicators_4h": ta_server.get_indicators(symbol, "4h", indicator_names, latest_only=True),
        "indicators_1d": ta_server.get_indicators(symbol, "1d", indicator_names, latest_only=True),
        "indicators_1w": ta_server.get_indicators(symbol, "1w", indicator_names, latest_only=True),
        "network_metrics": onchain_server.get_network_metrics(symbol, window_days=7),
        "chain_tvl": onchain_server.get_chain_tvl(symbol, window_days=7),
        "dex_volume": onchain_server.get_dex_volume(symbol, window_days=7),
        "stablecoin_supply": onchain_server.get_stablecoin_supply(symbol, window_days=7),
        "funding_rate": derivs_server.get_funding_rate(symbol),
        "open_interest": derivs_server.get_open_interest(symbol),
        "long_short_ratio": derivs_server.get_long_short_ratio(symbol),
        "recent_news": news_server.get_recent_news(symbol, hours=24),
        "social_sentiment": news_server.get_social_sentiment(symbol, window_hours=24),
    }

    _, asset = assemble_per_asset_responses(symbol, responses)

    onchain = asset["onchain"]  # type: ignore[index]
    # DOGE is not a DeFi chain — all three DeFiLlama tools should be null-with-reason
    assert onchain["chain_tvl"] is None
    assert onchain["chain_tvl_reason"] == "not_a_defi_chain"
    assert onchain["dex_volume"] is None
    assert onchain["dex_volume_reason"] == "not_a_defi_chain"
    assert onchain["stablecoin_supply"] is None
    assert onchain["stablecoin_supply_reason"] == "not_a_defi_chain"

    # Verify the full snapshot round-trips through pydantic
    scan_id = str(uuid.uuid4())
    snapshot_dict = assemble_snapshot_dict(
        scan_id=scan_id,
        mode="deep",
        timestamp=datetime.now(UTC).isoformat(),
        duration_seconds=0.5,
        watchlist=["DOGE/USDT"],
        watchlist_version="test",
        prescreen_scores={"DOGE/USDT": 0.5},
        candidates=["DOGE/USDT"],
        per_asset={"DOGE/USDT": asset},
        market_pulse_summary=None,
    )
    snapshot = Snapshot.model_validate(snapshot_dict)
    assert snapshot.schema_version == "1.0"
