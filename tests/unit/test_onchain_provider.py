"""Unit tests for SantimentProvider + OnChainResult + NullOnChainProvider."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain.provider import (
    NullOnChainProvider,
    OnChainProvider,
    OnChainResult,
)
from caimts.mcp_servers.onchain.santiment import (
    SantimentAuthError,
    SantimentHTTPError,
    SantimentProvider,
    SantimentRateLimitedError,
    SantimentRestrictedError,
    SantimentUnknownSlugError,
)


class _FakeClient:
    """In-memory SantimentClient stand-in.

    Configured per-metric to return rows, or raise a specific exception
    when fetch_timeseries is invoked.
    """

    def __init__(self) -> None:
        self._responses: dict[str, Any] = {}

    def set_rows(self, metric: str, rows: list[dict[str, Any]]) -> None:
        self._responses[metric] = rows

    def set_raise(self, metric: str, exc: Exception) -> None:
        self._responses[metric] = exc

    def fetch_timeseries(
        self, metric: str, slug: str, window_days: int
    ) -> list[dict[str, Any]]:
        response = self._responses.get(metric)
        if isinstance(response, Exception):
            raise response
        if response is None:
            raise KeyError(f"test forgot to configure metric: {metric}")
        return response

    def resolve_slug(self, slug: str) -> bool:  # pragma: no cover - not used here
        return True


def _provider(fake: _FakeClient) -> SantimentProvider:
    return SantimentProvider(
        client=fake,  # type: ignore[arg-type]
        ticker_to_slug={"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"},
    )


# ---------- Protocol contract ----------------------------------------------


def test_santiment_provider_satisfies_protocol() -> None:
    fake = _FakeClient()
    fake.set_rows("daily_active_addresses", [])
    provider = _provider(fake)
    assert isinstance(provider, OnChainProvider)


def test_null_provider_satisfies_protocol() -> None:
    assert isinstance(NullOnChainProvider(), OnChainProvider)


def test_null_provider_returns_no_coverage_reason() -> None:
    n = NullOnChainProvider()
    result = n.get_network_metrics("BTC/USDT")
    assert result == OnChainResult(value=None, reason="no_coverage", provider="null")


# ---------- slug mapping ---------------------------------------------------


def test_unknown_ticker_returns_unknown_slug_miss() -> None:
    fake = _FakeClient()
    provider = _provider(fake)
    result = provider.get_network_metrics("DOGE/USDT")  # not in test map
    assert result.value is None
    assert result.reason == "unknown_slug"
    assert result.provider == "santiment"


def test_symbol_is_case_insensitive_and_strips_quote() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "daily_active_addresses",
        [{"datetime": "2026-04-20", "value": 100.0}],
    )
    provider = _provider(fake)
    for sym in ("BTC/USDT", "btc/usdt", "  BTC/BUSD  ", "BTC"):
        result = provider.get_network_metrics(sym)
        assert result.reason is None, sym
        assert result.value is not None, sym


# ---------- get_network_metrics -------------------------------------------


def test_network_metrics_computes_latest_and_average() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "daily_active_addresses",
        [
            {"datetime": "2026-04-20", "value": 100.0},
            {"datetime": "2026-04-21", "value": 200.0},
            {"datetime": "2026-04-22", "value": 300.0},
        ],
    )
    provider = _provider(fake)
    result = provider.get_network_metrics("BTC/USDT", window_days=3)
    assert result.reason is None
    assert result.value is not None
    assert result.value["daily_active_addresses_latest"] == 300.0
    assert result.value["daily_active_addresses_average"] == pytest.approx(200.0)
    assert result.value["window_days"] == 3
    assert result.value["symbol"] == "BTC/USDT"


def test_network_metrics_handles_empty_series() -> None:
    fake = _FakeClient()
    fake.set_rows("daily_active_addresses", [])
    provider = _provider(fake)
    result = provider.get_network_metrics("BTC/USDT")
    assert result.reason is None
    assert result.value is not None
    assert result.value["daily_active_addresses_latest"] is None
    assert result.value["daily_active_addresses_average"] is None


# ---------- exchange_flows -------------------------------------------------


def test_exchange_flows_sums_inflow_outflow_and_computes_net() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "exchange_inflow",
        [{"datetime": "a", "value": 100.0}, {"datetime": "b", "value": 150.0}],
    )
    fake.set_rows(
        "exchange_outflow",
        [{"datetime": "a", "value": 80.0}, {"datetime": "b", "value": 90.0}],
    )
    provider = _provider(fake)
    result = provider.get_exchange_flows("BTC/USDT", window_days=1)
    assert result.reason is None
    assert result.value is not None
    assert result.value["inflow_total"] == 250.0
    assert result.value["outflow_total"] == 170.0
    assert result.value["net_flow"] == -80.0  # outflow - inflow


def test_exchange_flows_restricted_metric_passes_reason() -> None:
    fake = _FakeClient()
    fake.set_raise("exchange_inflow", SantimentRestrictedError("gated"))
    provider = _provider(fake)
    result = provider.get_exchange_flows("BTC/USDT")
    assert result.value is None
    assert result.reason == "requires_pro_plan"


def test_exchange_flows_outflow_restricted_also_reported() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "exchange_inflow", [{"datetime": "a", "value": 100.0}]
    )
    fake.set_raise("exchange_outflow", SantimentRestrictedError("gated"))
    provider = _provider(fake)
    result = provider.get_exchange_flows("BTC/USDT")
    assert result.value is None
    assert result.reason == "requires_pro_plan"


# ---------- whale_activity ------------------------------------------------


def test_whale_activity_picks_100k_tier_for_default_threshold() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "whale_transaction_count_100k_usd_to_inf",
        [{"datetime": "a", "value": 5.0}, {"datetime": "b", "value": 7.0}],
    )
    provider = _provider(fake)
    result = provider.get_whale_activity("BTC/USDT", threshold_usd=100_000)
    assert result.reason is None
    assert result.value is not None
    assert result.value["whale_tx_count"] == 12.0
    assert result.value["threshold_usd"] == 100_000


def test_whale_activity_picks_1m_tier_for_high_threshold() -> None:
    fake = _FakeClient()
    fake.set_rows(
        "whale_transaction_count_1m_usd_to_inf",
        [{"datetime": "a", "value": 1.0}],
    )
    provider = _provider(fake)
    result = provider.get_whale_activity("BTC/USDT", threshold_usd=5_000_000)
    assert result.value is not None
    assert result.value["threshold_usd"] == 1_000_000


def test_whale_activity_restricted_returns_reason() -> None:
    fake = _FakeClient()
    fake.set_raise(
        "whale_transaction_count_100k_usd_to_inf",
        SantimentRestrictedError("gated"),
    )
    provider = _provider(fake)
    result = provider.get_whale_activity("BTC/USDT")
    assert result.value is None
    assert result.reason == "requires_pro_plan"


# ---------- exception translation ------------------------------------------


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (SantimentRateLimitedError("x"), "rate_limited"),
        (SantimentUnknownSlugError("x"), "unknown_slug"),
        (SantimentAuthError("x"), "auth_error"),
        (SantimentHTTPError("x"), "http_error"),
        (ValueError("bad window"), "invalid_window"),
    ],
)
def test_client_exception_translates_to_reason(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.set_raise("daily_active_addresses", exc)
    provider = _provider(fake)
    result = provider.get_network_metrics("BTC/USDT")
    assert result.value is None
    assert result.reason == expected_reason
