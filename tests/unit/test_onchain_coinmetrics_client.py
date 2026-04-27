"""Unit tests for CoinMetricsClient (respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.coinmetrics import (
    API_BASE,
    CoinMetricsClient,
    CoinMetricsHTTPError,
    CoinMetricsRateLimitedError,
    CoinMetricsTierUnavailableError,
    CoinMetricsUnknownSlugError,
    _parse_metric_value,
)
from caimts.mcp_servers.ta.cache import TTLCache


def _make_client(bucket: TokenBucket | None = None) -> CoinMetricsClient:
    return CoinMetricsClient(
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


# ---------- _parse_metric_value -------------------------------------------


def test_parse_metric_value_casts_strings_to_float() -> None:
    assert _parse_metric_value("1012345") == 1012345.0
    assert _parse_metric_value("3.14") == pytest.approx(3.14)


def test_parse_metric_value_handles_none() -> None:
    assert _parse_metric_value(None) is None


def test_parse_metric_value_handles_nan_literal() -> None:
    assert _parse_metric_value("NaN") is None
    assert _parse_metric_value("nan") is None


def test_parse_metric_value_handles_bad_strings() -> None:
    assert _parse_metric_value("error") is None
    assert _parse_metric_value("") is None
    assert _parse_metric_value({"not": "scalar"}) is None


# ---------- slug_for_ticker -----------------------------------------------


def test_slug_for_ticker_returns_lowercase_slug() -> None:
    client = _make_client()
    assert client.slug_for_ticker("BTC/USDT") == "btc"
    assert client.slug_for_ticker("eth/usdt") == "eth"
    assert client.slug_for_ticker("  SOL/USDT  ") == "sol"


def test_slug_for_ticker_returns_none_for_unmapped() -> None:
    client = _make_client()
    assert client.slug_for_ticker("FAKECOIN/USDT") is None


def test_slug_for_ticker_accepts_bare_ticker() -> None:
    client = _make_client()
    assert client.slug_for_ticker("ETH") == "eth"


def test_custom_ticker_map_honored() -> None:
    client = CoinMetricsClient(
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
        ticker_to_slug={"FOO": "foo-slug"},
    )
    assert client.slug_for_ticker("FOO/USDT") == "foo-slug"
    assert client.slug_for_ticker("BTC/USDT") is None


# ---------- fetch_asset_metrics ------------------------------------------


@respx.mock
def test_fetch_asset_metrics_parses_rows_and_casts_strings() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200,
        json={
            "data": [
                {
                    "asset": "btc",
                    "time": "2026-04-21T00:00:00.000000000Z",
                    "AdrActCnt": "950000",
                    "TxCnt": "345000",
                },
                {
                    "asset": "btc",
                    "time": "2026-04-22T00:00:00.000000000Z",
                    "AdrActCnt": "1012345",
                    "TxCnt": "350000",
                },
            ],
        },
    )
    client = _make_client()
    rows = client.fetch_asset_metrics("btc", ["AdrActCnt", "TxCnt"], window_days=3)
    assert len(rows) == 2
    assert rows[0]["AdrActCnt"] == 950000.0
    assert rows[1]["AdrActCnt"] == 1012345.0
    assert rows[1]["TxCnt"] == 350000.0
    assert rows[0]["asset"] == "btc"


@respx.mock
def test_fetch_asset_metrics_missing_metric_becomes_none() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200,
        json={
            "data": [
                {
                    "asset": "btc",
                    "time": "2026-04-22T00:00:00.000000000Z",
                    "AdrActCnt": "1000000",
                    # TxCnt intentionally absent
                },
            ],
        },
    )
    client = _make_client()
    rows = client.fetch_asset_metrics("btc", ["AdrActCnt", "TxCnt"], window_days=1)
    assert rows[0]["AdrActCnt"] == 1_000_000.0
    assert rows[0]["TxCnt"] is None


@respx.mock
def test_fetch_asset_metrics_malformed_value_is_none() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200,
        json={
            "data": [
                {
                    "asset": "btc",
                    "time": "2026-04-22T00:00:00.000000000Z",
                    "AdrActCnt": "NaN",
                    "TxCnt": "bogus",
                },
            ],
        },
    )
    client = _make_client()
    rows = client.fetch_asset_metrics("btc", ["AdrActCnt", "TxCnt"], window_days=1)
    assert rows[0]["AdrActCnt"] is None
    assert rows[0]["TxCnt"] is None


@respx.mock
def test_fetch_asset_metrics_empty_data_is_empty_list() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200, json={"data": []}
    )
    client = _make_client()
    assert client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1) == []


@respx.mock
def test_fetch_asset_metrics_missing_data_key_is_empty_list() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(200, json={})
    client = _make_client()
    assert client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1) == []


@respx.mock
def test_fetch_asset_metrics_caches_result() -> None:
    route = respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200,
        json={
            "data": [
                {
                    "asset": "btc",
                    "time": "2026-04-22T00:00:00.000000000Z",
                    "AdrActCnt": "1",
                },
            ],
        },
    )
    client = _make_client()
    client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)
    client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)
    assert route.call_count == 1


@respx.mock
def test_fetch_asset_metrics_rate_limited_bucket() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.get(f"{API_BASE}/v4/timeseries/asset-metrics")
    client = _make_client(bucket=drained)
    with pytest.raises(CoinMetricsRateLimitedError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)
    assert not route.called


@respx.mock
def test_fetch_asset_metrics_429_translates() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(429)
    client = _make_client()
    with pytest.raises(CoinMetricsRateLimitedError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)


@respx.mock
def test_fetch_asset_metrics_400_unknown_slug_translates() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        400, json={"error": {"type": "bad_request", "message": "Asset not found: fake"}}
    )
    client = _make_client()
    with pytest.raises(CoinMetricsUnknownSlugError):
        client.fetch_asset_metrics("fake", ["AdrActCnt"], window_days=1)


@respx.mock
def test_fetch_asset_metrics_403_tier_unavailable_translates() -> None:
    """SOL active-address metrics aren't in the free Community tier; CoinMetrics
    returns HTTP 403 'not available with supplied credentials'. The client must
    distinguish this from a generic http_error so the provider can surface
    `reason: "tier_unavailable"` (a real coverage-gap signal for the analyst,
    not a transport failure).
    """
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        403,
        json={
            "error": {
                "type": "forbidden",
                "message": (
                    "Requested metric 'AdrActCnt' with frequency '1d' for "
                    "asset 'sol' is not available with supplied credentials."
                ),
            }
        },
    )
    client = _make_client()
    with pytest.raises(CoinMetricsTierUnavailableError) as exc_info:
        client.fetch_asset_metrics("sol", ["AdrActCnt"], window_days=1)
    assert "supplied credentials" in str(exc_info.value)


@respx.mock
def test_fetch_asset_metrics_server_error_translates() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(503)
    client = _make_client()
    with pytest.raises(CoinMetricsHTTPError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)


@respx.mock
def test_fetch_asset_metrics_unexpected_shape_raises() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200, json="not a dict"
    )
    client = _make_client()
    with pytest.raises(CoinMetricsHTTPError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)


@respx.mock
def test_fetch_asset_metrics_data_not_list_raises() -> None:
    respx.get(f"{API_BASE}/v4/timeseries/asset-metrics").respond(
        200, json={"data": "not a list"}
    )
    client = _make_client()
    with pytest.raises(CoinMetricsHTTPError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=1)


def test_fetch_asset_metrics_invalid_window_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_asset_metrics("btc", ["AdrActCnt"], window_days=0)


def test_fetch_asset_metrics_empty_metrics_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_asset_metrics("btc", [], window_days=1)
