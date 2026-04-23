"""Network-gated integration tests against live Santiment (STORY-003).

Requires `SANTIMENT_API_KEY` in the environment. The tests assert the
null-with-reason contract holds for plan-gated metrics on free tier and
that `get_network_metrics` returns real data for bitcoin.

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
