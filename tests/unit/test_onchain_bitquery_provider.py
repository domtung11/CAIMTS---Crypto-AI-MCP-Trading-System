"""Unit tests for BitqueryProvider + auth-error stub + factory."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain.bitquery import (
    BitqueryAuthError,
    BitqueryAuthErrorProvider,
    BitqueryHTTPError,
    BitqueryProvider,
    BitqueryRateLimitedError,
    build_bitquery_or_stub,
)
from caimts.mcp_servers.onchain.provider import OnChainProvider, OnChainResult


class _FakeClient:
    """In-memory BitqueryClient stand-in."""

    def __init__(self) -> None:
        self._routes: dict[str, tuple[str, str, str]] = {
            "ETH": ("ethereum", "ethereum", "ETH"),
            "SOL": ("solana", "solana", "SOL"),
            "BNB": ("ethereum", "bsc", "BNB"),
        }
        self.flows_response: dict[str, Any] | Exception = {
            "inflow_count": 0,
            "inflow_amount_native": 0.0,
            "inflow_amount_usd": 0.0,
            "outflow_count": 0,
            "outflow_amount_native": 0.0,
            "outflow_amount_usd": 0.0,
            "net_flow_native": 0.0,
            "net_flow_usd": 0.0,
        }
        self.whale_response: dict[str, Any] | Exception = {
            "count": 0,
            "total_amount_native": 0.0,
            "total_amount_usd": 0.0,
        }
        self.last_flows_call: tuple[Any, ...] | None = None
        self.last_whale_call: tuple[Any, ...] | None = None

    def route_for_ticker(self, symbol: str) -> tuple[str, str, str] | None:
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._routes.get(ticker)

    def fetch_exchange_flows(
        self,
        schema: str,
        network: str,
        currency: str,
        window_days: int,
        exchange_addresses: list[str],
    ) -> dict[str, Any]:
        self.last_flows_call = (schema, network, currency, window_days, exchange_addresses)
        if isinstance(self.flows_response, Exception):
            raise self.flows_response
        return self.flows_response

    def fetch_whale_transfers(
        self,
        schema: str,
        network: str,
        currency: str,
        window_days: int,
        min_amount_native: float,
    ) -> dict[str, Any]:
        self.last_whale_call = (schema, network, currency, window_days, min_amount_native)
        if isinstance(self.whale_response, Exception):
            raise self.whale_response
        return self.whale_response


def _provider(
    fake: _FakeClient,
    addresses: dict[str, list[str]] | None = None,
    price: dict[str, float | None] | None = None,
) -> BitqueryProvider:
    address_map = addresses or {"ethereum": ["0xabc"], "bsc": ["0xbsc"], "solana": ["SOL1"]}
    prices = price or {"ETH": 2000.0, "BNB": 500.0, "SOL": 150.0}

    return BitqueryProvider(
        client=fake,  # type: ignore[arg-type]
        address_map_fn=lambda net: list(address_map.get(net, [])),
        price_snapshot=lambda cur: prices.get(cur),
    )


# ---------- Protocol contract ---------------------------------------------


def test_provider_satisfies_protocol() -> None:
    assert isinstance(_provider(_FakeClient()), OnChainProvider)


def test_stub_satisfies_protocol() -> None:
    assert isinstance(BitqueryAuthErrorProvider(), OnChainProvider)


# ---------- get_network_metrics always → no_coverage ---------------------


def test_network_metrics_always_no_coverage() -> None:
    result = _provider(_FakeClient()).get_network_metrics("ETH/USDT", window_days=7)
    assert result == OnChainResult(value=None, reason="no_coverage", provider="bitquery")


# ---------- get_exchange_flows -------------------------------------------


def test_exchange_flows_happy_path_evm() -> None:
    fake = _FakeClient()
    fake.flows_response = {
        "inflow_count": 10,
        "inflow_amount_native": 500.0,
        "inflow_amount_usd": 1_000_000.0,
        "outflow_count": 5,
        "outflow_amount_native": 250.0,
        "outflow_amount_usd": 500_000.0,
        "net_flow_native": -250.0,
        "net_flow_usd": -500_000.0,
    }
    result = _provider(fake).get_exchange_flows("ETH/USDT", window_days=1)
    assert result.reason is None
    assert result.value is not None
    data = result.value
    assert data["inflow_count"] == 10
    assert data["net_flow_usd"] == -500_000.0
    assert data["symbol"] == "ETH/USDT"
    assert data["chain"] == "ethereum"
    assert data["currency"] == "ETH"
    assert data["exchange_address_count"] == 1

    # Verify the client was called with the routed args.
    assert fake.last_flows_call is not None
    schema, network, currency, window_days, addresses = fake.last_flows_call
    assert schema == "ethereum"
    assert network == "ethereum"
    assert currency == "ETH"
    assert window_days == 1
    assert addresses == ["0xabc"]


def test_exchange_flows_chain_not_supported() -> None:
    result = _provider(_FakeClient()).get_exchange_flows("BTC/USDT")
    assert result.value is None
    assert result.reason == "chain_not_supported"
    assert result.provider == "bitquery"


def test_exchange_flows_no_address_coverage() -> None:
    fake = _FakeClient()
    # ETH is routable, but we provide no addresses for the ethereum network.
    provider = _provider(fake, addresses={"ethereum": [], "solana": ["X"]})
    result = provider.get_exchange_flows("ETH/USDT")
    assert result.value is None
    assert result.reason == "no_address_coverage"


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (BitqueryRateLimitedError("x"), "rate_limited"),
        (BitqueryAuthError("x"), "auth_error"),
        (BitqueryHTTPError("x"), "http_error"),
        (ValueError("bad"), "invalid_window"),
    ],
)
def test_exchange_flows_client_exception_translates(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.flows_response = exc
    result = _provider(fake).get_exchange_flows("ETH/USDT")
    assert result.value is None
    assert result.reason == expected_reason


# ---------- get_whale_activity -------------------------------------------


def test_whale_activity_happy_path_converts_threshold() -> None:
    fake = _FakeClient()
    fake.whale_response = {
        "count": 3,
        "total_amount_native": 750.0,
        "total_amount_usd": 1_500_000.0,
    }
    # ETH spot price = 2000; threshold 1M USD → 500 ETH native.
    provider = _provider(fake, price={"ETH": 2000.0})
    result = provider.get_whale_activity(
        "ETH/USDT", threshold_usd=1_000_000, window_days=1
    )
    assert result.reason is None
    assert result.value is not None
    assert result.value["count"] == 3
    assert result.value["threshold_usd"] == 1_000_000
    assert result.value["spot_price_usd"] == 2000.0
    assert result.value["min_amount_native"] == pytest.approx(500.0)
    assert result.value["chain"] == "ethereum"
    # Verify the client received the converted native threshold.
    assert fake.last_whale_call is not None
    assert fake.last_whale_call[4] == pytest.approx(500.0)


def test_whale_activity_chain_not_supported() -> None:
    result = _provider(_FakeClient()).get_whale_activity("BTC/USDT")
    assert result.value is None
    assert result.reason == "chain_not_supported"


def test_whale_activity_price_unavailable() -> None:
    fake = _FakeClient()
    # No price for ETH → price_unavailable
    provider = _provider(fake, price={"ETH": None})
    result = provider.get_whale_activity("ETH/USDT")
    assert result.value is None
    assert result.reason == "price_unavailable"


def test_whale_activity_zero_price_is_price_unavailable() -> None:
    fake = _FakeClient()
    provider = _provider(fake, price={"ETH": 0.0})
    result = provider.get_whale_activity("ETH/USDT")
    assert result.reason == "price_unavailable"


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (BitqueryRateLimitedError("x"), "rate_limited"),
        (BitqueryAuthError("x"), "auth_error"),
        (BitqueryHTTPError("x"), "http_error"),
        (ValueError("bad"), "invalid_window"),
    ],
)
def test_whale_activity_client_exception_translates(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.whale_response = exc
    result = _provider(fake).get_whale_activity("ETH/USDT", threshold_usd=100_000)
    assert result.value is None
    assert result.reason == expected_reason


# ---------- BitqueryAuthErrorProvider stub -------------------------------


def test_stub_returns_auth_error_for_all_methods() -> None:
    stub = BitqueryAuthErrorProvider()
    for result in (
        stub.get_exchange_flows("ETH/USDT"),
        stub.get_whale_activity("ETH/USDT"),
        stub.get_network_metrics("ETH/USDT"),
    ):
        assert result == OnChainResult(value=None, reason="auth_error", provider="bitquery")


# ---------- build_bitquery_or_stub factory --------------------------------


def test_build_bitquery_or_stub_returns_stub_when_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BITQUERY_API_KEY", raising=False)
    provider = build_bitquery_or_stub()
    assert isinstance(provider, BitqueryAuthErrorProvider)


def test_build_bitquery_or_stub_returns_real_when_key_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BITQUERY_API_KEY", "test-key-present")
    provider = build_bitquery_or_stub()
    assert isinstance(provider, BitqueryProvider)
