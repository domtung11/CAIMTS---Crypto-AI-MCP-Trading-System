"""Unit tests for SantimentClient (respx-mocked GraphQL)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.santiment import (
    SANTIMENT_BASE_URL,
    SantimentAuthError,
    SantimentClient,
    SantimentHTTPError,
    SantimentRateLimitedError,
    SantimentRestrictedError,
    SantimentUnknownSlugError,
    _window_to_graphql,
)
from caimts.mcp_servers.ta.cache import TTLCache


def _make_client(bucket: TokenBucket | None = None) -> SantimentClient:
    return SantimentClient(
        api_key="test-key",
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=10, refill_rate=10, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


# ---------- constructor / auth -----------------------------------------------


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SANTIMENT_API_KEY", raising=False)
    with pytest.raises(SantimentAuthError):
        SantimentClient()


def test_env_api_key_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SANTIMENT_API_KEY", "env-key")
    client = SantimentClient()
    assert client._api_key == "env-key"


# ---------- _window_to_graphql ----------------------------------------------


def test_window_to_graphql_small_window_uses_hourly_interval() -> None:
    assert _window_to_graphql(1) == ("utc_now-1d", "utc_now", "1h")
    assert _window_to_graphql(2) == ("utc_now-2d", "utc_now", "1h")


def test_window_to_graphql_large_window_uses_daily_interval() -> None:
    assert _window_to_graphql(7) == ("utc_now-7d", "utc_now", "1d")


def test_window_to_graphql_rejects_non_positive() -> None:
    with pytest.raises(ValueError):
        _window_to_graphql(0)
    with pytest.raises(ValueError):
        _window_to_graphql(-5)


# ---------- resolve_slug ----------------------------------------------------


@respx.mock
def test_resolve_slug_returns_true_when_project_found() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200, json={"data": {"projectBySlug": {"slug": "bitcoin", "ticker": "BTC"}}}
    )
    client = _make_client()
    assert client.resolve_slug("bitcoin") is True


@respx.mock
def test_resolve_slug_returns_false_when_not_found() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200, json={"errors": [{"message": "Project with slug 'nope' not found."}]}
    )
    client = _make_client()
    assert client.resolve_slug("nope") is False


@respx.mock
def test_resolve_slug_caches_result() -> None:
    route = respx.post(SANTIMENT_BASE_URL).respond(
        200, json={"data": {"projectBySlug": {"slug": "bitcoin", "ticker": "BTC"}}}
    )
    client = _make_client()
    client.resolve_slug("bitcoin")
    client.resolve_slug("bitcoin")
    assert route.call_count == 1


# ---------- fetch_timeseries ------------------------------------------------


@respx.mock
def test_fetch_timeseries_parses_data_rows() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200,
        json={
            "data": {
                "getMetric": {
                    "timeseriesData": [
                        {"datetime": "2026-04-20T00:00:00Z", "value": 500_000.0},
                        {"datetime": "2026-04-21T00:00:00Z", "value": 650_000.0},
                    ]
                }
            }
        },
    )
    client = _make_client()
    rows = client.fetch_timeseries("daily_active_addresses", "bitcoin", 2)
    assert rows == [
        {"datetime": "2026-04-20T00:00:00Z", "value": 500_000.0},
        {"datetime": "2026-04-21T00:00:00Z", "value": 650_000.0},
    ]


@respx.mock
def test_fetch_timeseries_handles_null_values() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200,
        json={
            "data": {
                "getMetric": {
                    "timeseriesData": [
                        {"datetime": "2026-04-20T00:00:00Z", "value": None},
                        {"datetime": "2026-04-21T00:00:00Z", "value": 100.0},
                    ]
                }
            }
        },
    )
    client = _make_client()
    rows = client.fetch_timeseries("daily_active_addresses", "bitcoin", 2)
    assert rows[0]["value"] is None
    assert rows[1]["value"] == 100.0


@respx.mock
def test_fetch_timeseries_caches_successful_result() -> None:
    route = respx.post(SANTIMENT_BASE_URL).respond(
        200,
        json={
            "data": {"getMetric": {"timeseriesData": [{"datetime": "x", "value": 1.0}]}}
        },
    )
    client = _make_client()
    client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)
    client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)
    assert route.call_count == 1


@respx.mock
def test_fetch_timeseries_restricted_metric_raises() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200,
        json={
            "errors": [
                {
                    "message": (
                        "Both `from` and `to` parameters are outside the allowed "
                        "interval you can query exchange_inflow with your current "
                        "subscription SANAPI FREE. Upgrade to a higher tier."
                    )
                }
            ]
        },
    )
    client = _make_client()
    with pytest.raises(SantimentRestrictedError):
        client.fetch_timeseries("exchange_inflow", "bitcoin", 1)


@respx.mock
def test_fetch_timeseries_unknown_slug_raises() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(
        200, json={"errors": [{"message": "Project with slug 'nope' not found."}]}
    )
    client = _make_client()
    with pytest.raises(SantimentUnknownSlugError):
        client.fetch_timeseries("daily_active_addresses", "nope", 1)


@respx.mock
def test_fetch_timeseries_rate_limited_bucket() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.post(SANTIMENT_BASE_URL)
    client = _make_client(bucket=drained)
    with pytest.raises(SantimentRateLimitedError):
        client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)
    assert not route.called


@respx.mock
def test_fetch_timeseries_429_translates_to_rate_limited() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(429)
    client = _make_client()
    with pytest.raises(SantimentRateLimitedError):
        client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)


@respx.mock
def test_fetch_timeseries_auth_error_translates() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(401)
    client = _make_client()
    with pytest.raises(SantimentAuthError):
        client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)


@respx.mock
def test_fetch_timeseries_server_error_translates() -> None:
    respx.post(SANTIMENT_BASE_URL).respond(503)
    client = _make_client()
    with pytest.raises(SantimentHTTPError):
        client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)


@respx.mock
def test_fetch_timeseries_network_error_translates() -> None:
    respx.post(SANTIMENT_BASE_URL).mock(
        side_effect=httpx.ConnectError("boom")
    )
    client = _make_client()
    with pytest.raises(SantimentHTTPError):
        client.fetch_timeseries("daily_active_addresses", "bitcoin", 1)
