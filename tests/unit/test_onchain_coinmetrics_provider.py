"""Unit tests for CoinMetricsProvider + Protocol contract."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain.coinmetrics import (
    CoinMetricsHTTPError,
    CoinMetricsProvider,
    CoinMetricsRateLimitedError,
    CoinMetricsTierUnavailableError,
    CoinMetricsUnknownSlugError,
)
from caimts.mcp_servers.onchain.provider import OnChainProvider, OnChainResult


class _FakeClient:
    """In-memory CoinMetricsClient stand-in for provider unit tests."""

    def __init__(
        self, ticker_to_slug: dict[str, str] | None = None
    ) -> None:
        self._ticker_to_slug = (
            dict(ticker_to_slug) if ticker_to_slug is not None else {"BTC": "btc", "ETH": "eth"}
        )
        self._rows: list[dict[str, Any]] = []
        self._raise: Exception | None = None

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self._raise = None

    def set_raise(self, exc: Exception) -> None:
        self._raise = exc

    def slug_for_ticker(self, symbol: str) -> str | None:
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_slug.get(ticker)

    def fetch_asset_metrics(
        self, slug: str, metrics: list[str], window_days: int
    ) -> list[dict[str, Any]]:
        if self._raise is not None:
            raise self._raise
        return self._rows


def _provider(fake: _FakeClient) -> CoinMetricsProvider:
    return CoinMetricsProvider(client=fake)  # type: ignore[arg-type]


# ---------- Protocol contract ----------------------------------------------


def test_coinmetrics_provider_satisfies_protocol() -> None:
    provider = _provider(_FakeClient())
    assert isinstance(provider, OnChainProvider)


# ---------- get_network_metrics -------------------------------------------


def test_network_metrics_happy_path_computes_latest_and_average() -> None:
    fake = _FakeClient()
    fake.set_rows(
        [
            {"time": "2026-04-20", "asset": "btc", "AdrActCnt": 100.0, "TxCnt": 50.0},
            {"time": "2026-04-21", "asset": "btc", "AdrActCnt": 200.0, "TxCnt": 70.0},
            {"time": "2026-04-22", "asset": "btc", "AdrActCnt": 300.0, "TxCnt": 90.0},
        ]
    )
    result = _provider(fake).get_network_metrics("BTC/USDT", window_days=3)
    assert result.reason is None
    assert result.value is not None
    data = result.value
    assert data["daily_active_addresses_latest"] == 300.0
    assert data["daily_active_addresses_average"] == pytest.approx(200.0)
    assert data["transaction_count_latest"] == 90.0
    assert data["transaction_count_average"] == pytest.approx(70.0)
    assert data["window_days"] == 3
    assert data["symbol"] == "BTC/USDT"
    assert data["asset_slug"] == "btc"


def test_network_metrics_empty_series_returns_none_fields() -> None:
    fake = _FakeClient()
    fake.set_rows([])
    result = _provider(fake).get_network_metrics("BTC/USDT")
    assert result.reason is None
    assert result.value is not None
    assert result.value["daily_active_addresses_latest"] is None
    assert result.value["daily_active_addresses_average"] is None
    assert result.value["transaction_count_latest"] is None


def test_network_metrics_skips_none_metric_values() -> None:
    fake = _FakeClient()
    fake.set_rows(
        [
            {"time": "a", "asset": "btc", "AdrActCnt": None, "TxCnt": 50.0},
            {"time": "b", "asset": "btc", "AdrActCnt": 100.0, "TxCnt": 60.0},
        ]
    )
    result = _provider(fake).get_network_metrics("BTC/USDT")
    assert result.value is not None
    # Only one non-None AdrActCnt → average equals that single value.
    assert result.value["daily_active_addresses_latest"] == 100.0
    assert result.value["daily_active_addresses_average"] == pytest.approx(100.0)


def test_network_metrics_unknown_ticker_returns_unknown_slug_miss() -> None:
    fake = _FakeClient()
    result = _provider(fake).get_network_metrics("FAKECOIN/USDT")
    assert result.value is None
    assert result.reason == "unknown_slug"
    assert result.provider == "coinmetrics"


def test_network_metrics_symbol_normalization() -> None:
    fake = _FakeClient()
    fake.set_rows(
        [{"time": "a", "asset": "btc", "AdrActCnt": 1.0, "TxCnt": 2.0}]
    )
    provider = _provider(fake)
    for sym in ("BTC/USDT", "btc/usdt", "  BTC/BUSD  ", "BTC"):
        result = provider.get_network_metrics(sym)
        assert result.reason is None, sym
        assert result.value is not None, sym


# ---------- exception translation ------------------------------------------


@pytest.mark.parametrize(
    "exc,expected_reason",
    [
        (CoinMetricsRateLimitedError("x"), "rate_limited"),
        (CoinMetricsTierUnavailableError("forbidden"), "tier_unavailable"),
        (CoinMetricsUnknownSlugError("x"), "unknown_slug"),
        (CoinMetricsHTTPError("x"), "http_error"),
        (ValueError("bad window"), "invalid_window"),
    ],
)
def test_client_exception_translates_to_reason(
    exc: Exception, expected_reason: str
) -> None:
    fake = _FakeClient()
    fake.set_raise(exc)
    result = _provider(fake).get_network_metrics("BTC/USDT")
    assert result.value is None
    assert result.reason == expected_reason


# ---------- get_exchange_flows / get_whale_activity → no_coverage ---------


def test_exchange_flows_returns_no_coverage_unconditionally() -> None:
    fake = _FakeClient()
    result = _provider(fake).get_exchange_flows("BTC/USDT", window_days=1)
    assert result == OnChainResult(value=None, reason="no_coverage", provider="coinmetrics")


def test_whale_activity_returns_no_coverage_unconditionally() -> None:
    fake = _FakeClient()
    result = _provider(fake).get_whale_activity("BTC/USDT", threshold_usd=1_000_000)
    assert result == OnChainResult(value=None, reason="no_coverage", provider="coinmetrics")


# ---------- custom metrics selection --------------------------------------


def test_provider_honors_custom_metrics_tuple() -> None:
    fake = _FakeClient()
    fake.set_rows(
        [{"time": "a", "asset": "btc", "HashRate": 500.0, "BlkCnt": 144.0}]
    )
    provider = CoinMetricsProvider(
        client=fake,  # type: ignore[arg-type]
        metrics=("HashRate", "BlkCnt"),
    )
    result = provider.get_network_metrics("BTC/USDT")
    assert result.reason is None
    assert result.value is not None
    # Default DAA/TxCnt fields become None since we didn't request them.
    assert result.value["daily_active_addresses_latest"] is None
    assert result.value["transaction_count_latest"] is None
    # Series still carries the requested metrics.
    assert result.value["series"][0]["HashRate"] == 500.0
