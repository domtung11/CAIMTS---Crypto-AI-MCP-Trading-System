"""Unit tests for AlchemyProvider + auth-error stub + factory."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain.alchemy import (
    AlchemyAuthError,
    AlchemyAuthErrorProvider,
    AlchemyHTTPError,
    AlchemyProvider,
    AlchemyRateLimitedError,
    AlchemyRoute,
    build_alchemy_or_stub,
)
from caimts.mcp_servers.onchain.provider import OnChainProvider, OnChainResult


class _FakeClient:
    """In-memory AlchemyClient stand-in."""

    def __init__(self) -> None:
        self._routes: dict[str, AlchemyRoute] = {
            "ETH": AlchemyRoute("ethereum", "ETH", "external", "ETH"),
            "BNB": AlchemyRoute("bsc", "BNB", "external", "BNB"),
        }
        # Per (chain, address, direction) → list of transfer rows OR exception
        self.transfers_by_key: dict[tuple[str, str, str], Any] = {}
        self.default_transfers: list[dict[str, Any]] = []
        self.calls: list[tuple[str, str, str, str, str, int]] = []

    def route_for_ticker(self, symbol: str) -> AlchemyRoute | None:
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._routes.get(ticker)

    def set_transfers(
        self,
        chain: str,
        address: str,
        direction: str,
        rows: list[dict[str, Any]] | Exception,
    ) -> None:
        self.transfers_by_key[(chain, address.lower(), direction)] = rows

    def fetch_transfers(
        self,
        chain: str,
        address: str,
        asset: str,
        category: str,
        direction: str,
        window_days: int,
    ) -> list[dict[str, Any]]:
        self.calls.append((chain, address, asset, category, direction, window_days))
        key = (chain, address.lower(), direction)
        value = self.transfers_by_key.get(key, self.default_transfers)
        if isinstance(value, Exception):
            raise value
        return list(value)


def _tx(value: float, from_addr: str = "src", to_addr: str = "dst") -> dict[str, Any]:
    """Shorthand transfer-row builder for test fixtures."""
    return {
        "value": value,
        "asset": "ETH",
        "from": from_addr,
        "to": to_addr,
        "block_num": 1,
        "timestamp": None,
    }


def _provider(
    fake: _FakeClient,
    addresses: dict[str, list[str]] | None = None,
    price: dict[str, float | None] | None = None,
) -> AlchemyProvider:
    address_map = addresses or {"ethereum": ["0xabc"], "bsc": ["0xbsc1"]}
    prices = price or {"ETH": 2000.0, "BNB": 500.0}

    return AlchemyProvider(
        client=fake,  # type: ignore[arg-type]
        address_map_fn=lambda net: list(address_map.get(net, [])),
        price_snapshot=lambda cur: prices.get(cur),
    )


# ---------- Protocol contract ---------------------------------------------


def test_provider_satisfies_protocol() -> None:
    assert isinstance(_provider(_FakeClient()), OnChainProvider)


def test_stub_satisfies_protocol() -> None:
    assert isinstance(AlchemyAuthErrorProvider(), OnChainProvider)


# ---------- get_network_metrics always → no_coverage ---------------------


def test_network_metrics_always_no_coverage() -> None:
    result = _provider(_FakeClient()).get_network_metrics("ETH/USDT")
    assert result == OnChainResult(value=None, reason="no_coverage", provider="alchemy")


# ---------- get_exchange_flows -------------------------------------------


def test_exchange_flows_happy_path_aggregates_across_addresses() -> None:
    fake = _FakeClient()
    # Two addresses, each with to+from transfers
    fake.set_transfers("ethereum", "0xabc", "to", [_tx(100.0), _tx(50.0)])
    fake.set_transfers("ethereum", "0xabc", "from", [_tx(25.0)])
    fake.set_transfers("ethereum", "0xdef", "to", [_tx(200.0)])
    fake.set_transfers("ethereum", "0xdef", "from", [])

    provider = _provider(fake, addresses={"ethereum": ["0xabc", "0xdef"]})
    result = provider.get_exchange_flows("ETH/USDT", window_days=1)
    assert result.reason is None
    assert result.value is not None
    data = result.value

    assert data["inflow_count"] == 3
    assert data["inflow_amount_native"] == 350.0  # 100+50+200
    assert data["outflow_count"] == 1
    assert data["outflow_amount_native"] == 25.0
    assert data["net_flow_native"] == -325.0  # outflow - inflow
    # Spot 2000 → USD: in=700k, out=50k, net=-650k
    assert data["inflow_amount_usd"] == pytest.approx(700_000.0)
    assert data["outflow_amount_usd"] == pytest.approx(50_000.0)
    assert data["net_flow_usd"] == pytest.approx(-650_000.0)
    assert data["chain"] == "ethereum"
    assert data["asset"] == "ETH"
    assert data["exchange_address_count"] == 2
    assert data["spot_price_usd"] == 2000.0


def test_exchange_flows_chain_not_supported() -> None:
    result = _provider(_FakeClient()).get_exchange_flows("BTC/USDT")
    assert result.value is None
    assert result.reason == "chain_not_supported"
    assert result.provider == "alchemy"


def test_exchange_flows_no_address_coverage() -> None:
    fake = _FakeClient()
    provider = _provider(fake, addresses={"ethereum": [], "bsc": ["0xbsc1"]})
    result = provider.get_exchange_flows("ETH/USDT")
    assert result.value is None
    assert result.reason == "no_address_coverage"


def test_exchange_flows_usd_nulls_when_price_unavailable() -> None:
    fake = _FakeClient()
    fake.set_transfers("ethereum", "0xabc", "to", [_tx(1.0)])
    fake.set_transfers("ethereum", "0xabc", "from", [])
    provider = _provider(fake, price={"ETH": None})
    result = provider.get_exchange_flows("ETH/USDT")
    # Flows still OK; USD fields become None
    assert result.value is not None
    assert result.value["inflow_amount_native"] == 1.0
    assert result.value["inflow_amount_usd"] is None
    assert result.value["net_flow_usd"] is None
    assert result.value["spot_price_usd"] is None


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (AlchemyRateLimitedError("x"), "rate_limited"),
        (AlchemyAuthError("x"), "auth_error"),
        (AlchemyHTTPError("x"), "http_error"),
        (ValueError("bad"), "invalid_window"),
    ],
)
def test_exchange_flows_client_exception_translates(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.set_transfers("ethereum", "0xabc", "to", exc)
    provider = _provider(fake)
    result = provider.get_exchange_flows("ETH/USDT")
    assert result.value is None
    assert result.reason == expected_reason


# ---------- get_whale_activity -------------------------------------------


def test_whale_activity_happy_path_filters_by_threshold() -> None:
    fake = _FakeClient()
    # ETH spot = 2000; threshold_usd=1M → 500 ETH native.
    # 600 and 700 clear the bar; 400 does not.
    fake.set_transfers("ethereum", "0xabc", "to", [_tx(600.0), _tx(400.0)])
    fake.set_transfers("ethereum", "0xabc", "from", [_tx(700.0)])
    provider = _provider(fake, price={"ETH": 2000.0})
    result = provider.get_whale_activity(
        "ETH/USDT", threshold_usd=1_000_000, window_days=1
    )
    assert result.reason is None
    assert result.value is not None
    data = result.value

    assert data["count"] == 2  # 600 and 700, not 400
    assert data["total_amount_native"] == pytest.approx(1300.0)
    assert data["total_amount_usd"] == pytest.approx(2_600_000.0)
    assert data["threshold_usd"] == 1_000_000
    assert data["spot_price_usd"] == 2000.0
    assert data["min_amount_native"] == pytest.approx(500.0)


def test_whale_activity_chain_not_supported() -> None:
    result = _provider(_FakeClient()).get_whale_activity("BTC/USDT")
    assert result.reason == "chain_not_supported"


def test_whale_activity_no_address_coverage() -> None:
    fake = _FakeClient()
    provider = _provider(fake, addresses={"ethereum": []})
    result = provider.get_whale_activity("ETH/USDT")
    assert result.reason == "no_address_coverage"


def test_whale_activity_price_unavailable() -> None:
    fake = _FakeClient()
    provider = _provider(fake, price={"ETH": None})
    result = provider.get_whale_activity("ETH/USDT")
    assert result.reason == "price_unavailable"


def test_whale_activity_zero_price_is_price_unavailable() -> None:
    fake = _FakeClient()
    provider = _provider(fake, price={"ETH": 0.0})
    result = provider.get_whale_activity("ETH/USDT")
    assert result.reason == "price_unavailable"


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (AlchemyRateLimitedError("x"), "rate_limited"),
        (AlchemyAuthError("x"), "auth_error"),
        (AlchemyHTTPError("x"), "http_error"),
        (ValueError("bad"), "invalid_window"),
    ],
)
def test_whale_activity_client_exception_translates(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.set_transfers("ethereum", "0xabc", "to", exc)
    provider = _provider(fake)
    result = provider.get_whale_activity("ETH/USDT", threshold_usd=100_000)
    assert result.reason == expected_reason


# ---------- AlchemyAuthErrorProvider stub --------------------------------


def test_stub_returns_auth_error_for_all_methods() -> None:
    stub = AlchemyAuthErrorProvider()
    for result in (
        stub.get_exchange_flows("ETH/USDT"),
        stub.get_whale_activity("ETH/USDT"),
        stub.get_network_metrics("ETH/USDT"),
    ):
        assert result == OnChainResult(value=None, reason="auth_error", provider="alchemy")


# ---------- build_alchemy_or_stub factory --------------------------------


def test_build_alchemy_or_stub_returns_stub_when_key_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ALCHEMY_API_KEY", raising=False)
    provider = build_alchemy_or_stub()
    assert isinstance(provider, AlchemyAuthErrorProvider)


def test_build_alchemy_or_stub_returns_real_when_key_present(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ALCHEMY_API_KEY", "test-key-present")
    provider = build_alchemy_or_stub()
    assert isinstance(provider, AlchemyProvider)
