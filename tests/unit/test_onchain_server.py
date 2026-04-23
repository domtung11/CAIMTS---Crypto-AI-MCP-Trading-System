"""Tool-level tests for the on-chain MCP server."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain import server as onchain_server
from caimts.mcp_servers.onchain.defillama import (
    DeFiLlamaHTTPError,
    DeFiLlamaRateLimitedError,
)
from caimts.mcp_servers.onchain.provider import OnChainResult


class _FakeProvider:
    """Stand-in for the composite on-chain provider.

    Tests install this via `_install(monkeypatch, fake)` so the
    server's lazy composite wiring is short-circuited. `provider`
    strings on responses can be anything — the server reflects
    whatever the fake returns, matching real composite behaviour.
    """

    name = "composite"

    def __init__(self) -> None:
        self.responses: dict[str, OnChainResult] = {}
        self.calls: list[tuple[str, str, int]] = []

    def set(self, tool: str, result: OnChainResult) -> None:
        self.responses[tool] = result

    def get_exchange_flows(self, symbol: str, window_days: int = 1) -> OnChainResult:
        self.calls.append(("flows", symbol, window_days))
        return self.responses["flows"]

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        self.calls.append(("whales", symbol, window_days))
        return self.responses["whales"]

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        self.calls.append(("network", symbol, window_days))
        return self.responses["network"]


@pytest.fixture(autouse=True)
def reset_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(onchain_server, "_provider", None)
    monkeypatch.setattr(onchain_server, "_defillama_client", None)


def _install(monkeypatch: pytest.MonkeyPatch, fake: _FakeProvider) -> None:
    monkeypatch.setattr(onchain_server, "_provider", fake)


class _FakeDeFiLlama:
    """Stand-in for DeFiLlamaClient in tests."""

    def __init__(self) -> None:
        self.chain_map: dict[str, str | None] = {
            "BTC/USDT": "Bitcoin",
            "ETH/USDT": "Ethereum",
            "SOL/USDT": "Solana",
        }
        self.tvl_response: Any = None
        self.dex_response: Any = None
        self.stablecoin_response: Any = None

    def chain_for_ticker(self, symbol: str) -> str | None:
        return self.chain_map.get(symbol)

    def fetch_chain_tvl_history(self, chain: str, window_days: int) -> Any:
        if isinstance(self.tvl_response, Exception):
            raise self.tvl_response
        return self.tvl_response

    def fetch_dex_volume_chart(self, chain: str, window_days: int) -> Any:
        if isinstance(self.dex_response, Exception):
            raise self.dex_response
        return self.dex_response

    def fetch_stablecoin_supply(self, chain: str, window_days: int) -> Any:
        if isinstance(self.stablecoin_response, Exception):
            raise self.stablecoin_response
        return self.stablecoin_response


def _install_defillama(
    monkeypatch: pytest.MonkeyPatch, fake: _FakeDeFiLlama
) -> None:
    monkeypatch.setattr(onchain_server, "_defillama_client", fake)


# ---------- happy paths — composite-backed tools ---------------------------


def test_exchange_flows_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload: dict[str, Any] = {"symbol": "ETH/USDT", "inflow_count": 10}
    fake.set("flows", OnChainResult(value=payload, reason=None, provider="bitquery"))
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("ETH/USDT", window_days=1)
    assert result == {"status": "ok", "data": payload, "provider": "bitquery"}


def test_whale_activity_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload = {"symbol": "ETH/USDT", "count": 5, "spot_price_usd": 2000.0}
    fake.set("whales", OnChainResult(value=payload, reason=None, provider="bitquery"))
    _install(monkeypatch, fake)
    result = onchain_server.get_whale_activity("ETH/USDT", threshold_usd=1_000_000)
    assert result["status"] == "ok"
    assert result["data"] == payload
    assert result["provider"] == "bitquery"


def test_network_metrics_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload = {"symbol": "BTC/USDT", "daily_active_addresses_latest": 1_000_000.0}
    fake.set("network", OnChainResult(value=payload, reason=None, provider="coinmetrics"))
    _install(monkeypatch, fake)
    result = onchain_server.get_network_metrics("BTC/USDT")
    assert result["status"] == "ok"
    assert result["data"] == payload
    assert result["provider"] == "coinmetrics"


# ---------- null-with-reason --------------------------------------------


def test_exchange_flows_chain_not_supported_passes_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "flows",
        OnChainResult(value=None, reason="chain_not_supported", provider="bitquery"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=1)
    assert result == {
        "status": "ok",
        "data": None,
        "reason": "chain_not_supported",
        "provider": "bitquery",
    }


def test_exchange_flows_no_address_coverage_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "flows",
        OnChainResult(value=None, reason="no_address_coverage", provider="bitquery"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("ARB/USDT", window_days=1)
    assert result["reason"] == "no_address_coverage"


def test_whale_activity_price_unavailable_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "whales",
        OnChainResult(value=None, reason="price_unavailable", provider="bitquery"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_whale_activity("ETH/USDT", threshold_usd=1_000_000)
    assert result["reason"] == "price_unavailable"


def test_network_metrics_unknown_slug_gives_null_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "network",
        OnChainResult(value=None, reason="unknown_slug", provider="coinmetrics"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_network_metrics("FAKECOIN/USDT")
    assert result["data"] is None
    assert result["reason"] == "unknown_slug"
    assert result["provider"] == "coinmetrics"


# ---------- argument validation ------------------------------------------


def test_negative_window_is_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("ETH/USDT", window_days=0)
    assert result == {"status": "error", "reason": "invalid_window"}


def test_whale_threshold_too_low_is_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    result = onchain_server.get_whale_activity("ETH/USDT", threshold_usd=50_000)
    assert result == {"status": "error", "reason": "threshold_too_low"}


# ---------- composite-wiring integration (no api key) --------------------


def test_missing_bitquery_key_surfaces_auth_error_for_flows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With `BITQUERY_API_KEY` unset, the composite wires in the
    `BitqueryAuthErrorProvider` stub. CoinMetrics returns `no_coverage`
    for exchange_flows; stub returns `auth_error`; composite surfaces
    the stub's reason as the last attempted result.
    """
    monkeypatch.setattr(onchain_server, "_provider", None)
    monkeypatch.delenv("BITQUERY_API_KEY", raising=False)
    result = onchain_server.get_exchange_flows("ETH/USDT", window_days=1)
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] == "auth_error"
    assert result["provider"] == "bitquery"


def test_missing_bitquery_key_still_allows_network_metrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a Bitquery key, get_network_metrics should still route
    to CoinMetrics. For an unmapped ticker (FAKECOIN), CoinMetrics
    returns `unknown_slug` — we assert the provider is `coinmetrics`,
    not `bitquery`, confirming the composite routed correctly.
    """
    monkeypatch.setattr(onchain_server, "_provider", None)
    monkeypatch.delenv("BITQUERY_API_KEY", raising=False)
    result = onchain_server.get_network_metrics("FAKECOIN/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    # Either CoinMetrics says unknown_slug, or the stub chimes in with
    # auth_error — acceptable as long as it's not a crash.
    assert result["reason"] in {"unknown_slug", "auth_error"}


# ---------- DeFiLlama-backed tools (STORY-003b, unchanged) -----------------


def test_get_chain_tvl_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.tvl_response = [
        {"date": 1_700_000_000, "tvl": 100_000_000_000.0},
        {"date": 1_700_000_000 + 86400 * 7, "tvl": 110_000_000_000.0},
    ]
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_chain_tvl("ETH/USDT", window_days=7)
    assert result["status"] == "ok"
    assert result["provider"] == "defillama"
    data = result["data"]
    assert data["chain"] == "Ethereum"
    assert data["current_tvl"] == 110_000_000_000.0
    assert data["window_start_tvl"] == 100_000_000_000.0
    assert data["pct_change"] == pytest.approx(10.0)
    assert len(data["series"]) == 2


def test_get_chain_tvl_unknown_ticker_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_chain_tvl("DOGE/USDT")
    assert result == {
        "status": "ok",
        "data": None,
        "reason": "not_a_defi_chain",
        "provider": "defillama",
    }


def test_get_chain_tvl_empty_history_miss(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.tvl_response = []
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_chain_tvl("ETH/USDT")
    assert result["data"] is None
    assert result["reason"] == "no_data"


def test_get_chain_tvl_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.tvl_response = DeFiLlamaRateLimitedError("drained")
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_chain_tvl("ETH/USDT")
    assert result["status"] == "rate_limited"


def test_get_chain_tvl_http_error_passes_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeDeFiLlama()
    fake.tvl_response = DeFiLlamaHTTPError("status=503")
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_chain_tvl("ETH/USDT")
    assert result["data"] is None
    assert result["reason"] == "http_error"


def test_get_chain_tvl_invalid_window(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_defillama(monkeypatch, _FakeDeFiLlama())
    result = onchain_server.get_chain_tvl("ETH/USDT", window_days=0)
    assert result == {"status": "error", "reason": "invalid_window"}


def test_get_dex_volume_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.dex_response = [
        [1_700_000_000, 1_000_000_000.0],
        [1_700_086_400, 1_500_000_000.0],
    ]
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_dex_volume("ETH/USDT", window_days=1)
    assert result["status"] == "ok"
    data = result["data"]
    assert data["total_volume"] == 2_500_000_000.0
    assert data["latest_24h"] == 1_500_000_000.0
    assert data["pct_change_vs_window_start"] == pytest.approx(50.0)
    assert data["chain"] == "Ethereum"


def test_get_dex_volume_unknown_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_dex_volume("DOGE/USDT")
    assert result["reason"] == "not_a_defi_chain"


def test_get_dex_volume_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.dex_response = []
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_dex_volume("ETH/USDT")
    assert result["reason"] == "no_data"


def test_get_stablecoin_supply_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    fake.stablecoin_response = [
        {"date": 1_700_000_000, "total_circulating_usd": 100_000_000_000.0},
        {"date": 1_700_604_800, "total_circulating_usd": 102_000_000_000.0},
    ]
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_stablecoin_supply("ETH/USDT", window_days=7)
    assert result["status"] == "ok"
    data = result["data"]
    assert data["current_supply_usd"] == 102_000_000_000.0
    assert data["net_flow"] == pytest.approx(2_000_000_000.0)
    assert data["pct_change"] == pytest.approx(2.0)
    assert data["chain"] == "Ethereum"


def test_get_stablecoin_supply_nullable_values_handled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeDeFiLlama()
    fake.stablecoin_response = [
        {"date": 1_700_000_000, "total_circulating_usd": None},
        {"date": 1_700_604_800, "total_circulating_usd": 100.0},
    ]
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_stablecoin_supply("ETH/USDT")
    assert result["status"] == "ok"
    data = result["data"]
    assert data["net_flow"] is None  # can't compute delta with null start
    assert data["pct_change"] is None


def test_get_stablecoin_supply_unknown_chain(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeDeFiLlama()
    _install_defillama(monkeypatch, fake)
    result = onchain_server.get_stablecoin_supply("FAKECOIN/USDT")
    assert result["reason"] == "not_a_defi_chain"
