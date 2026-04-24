"""Unit tests for FearGreedClient + FearGreedProvider (respx-mocked)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.news.cache import TTLCache
from caimts.mcp_servers.news.fear_greed import (
    API_URL,
    FearGreedClient,
    FearGreedHTTPError,
    FearGreedProvider,
    FearGreedRateLimitedError,
)

_FIXTURE_PATH = Path("tests/fixtures/fear_greed_sample.json")


def _load_fixture() -> dict[str, object]:
    return json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))


def _make_client(bucket: TokenBucket | None = None) -> FearGreedClient:
    return FearGreedClient(
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=900),
    )


# ---------- client ----------------------------------------------------------


def test_fetch_latest_success() -> None:
    client = _make_client()
    with respx.mock(assert_all_called=True) as mock:
        mock.get(API_URL).respond(200, json=_load_fixture())
        out = client.fetch_latest()
    assert out == {"value": 62, "classification": "Greed", "timestamp_unix": 1745481600}


def test_fetch_latest_caches_within_ttl() -> None:
    client = _make_client()
    with respx.mock() as mock:
        route = mock.get(API_URL).respond(200, json=_load_fixture())
        client.fetch_latest()
        client.fetch_latest()
        client.fetch_latest()
        assert route.call_count == 1  # cached after first call


def test_fetch_latest_rate_limited_bucket_drain() -> None:
    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=3600)
    bucket.acquire()  # drain
    client = _make_client(bucket=bucket)
    with pytest.raises(FearGreedRateLimitedError):
        client.fetch_latest()


def test_fetch_latest_upstream_429() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).respond(429)
        with pytest.raises(FearGreedRateLimitedError):
            client.fetch_latest()


def test_fetch_latest_http_error_5xx() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).respond(503)
        with pytest.raises(FearGreedHTTPError):
            client.fetch_latest()


def test_fetch_latest_bad_json_body() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).respond(200, json={"data": []})
        with pytest.raises(FearGreedHTTPError, match="empty_data"):
            client.fetch_latest()


def test_fetch_latest_bad_value_string() -> None:
    client = _make_client()
    payload = {
        "data": [
            {"value": "oops", "value_classification": "Fear", "timestamp": "123"}
        ],
        "metadata": {"error": None},
    }
    with respx.mock() as mock:
        mock.get(API_URL).respond(200, json=payload)
        with pytest.raises(FearGreedHTTPError, match="bad_value"):
            client.fetch_latest()


def test_fetch_latest_value_out_of_range() -> None:
    client = _make_client()
    payload = {
        "data": [
            {"value": "150", "value_classification": "Fear", "timestamp": "123"}
        ],
        "metadata": {"error": None},
    }
    with respx.mock() as mock:
        mock.get(API_URL).respond(200, json=payload)
        with pytest.raises(FearGreedHTTPError, match="out_of_range"):
            client.fetch_latest()


def test_fetch_latest_http_transport_error() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).mock(
            side_effect=httpx.ConnectError("boom")
        )
        with pytest.raises(FearGreedHTTPError):
            client.fetch_latest()


# ---------- provider --------------------------------------------------------


def test_provider_get_trending_topics_success() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).respond(200, json=_load_fixture())
        provider = FearGreedProvider(client=client)
        result = provider.get_trending_topics(24)
    assert result.value is not None
    assert result.reason is None
    assert result.provider == "feargreed"
    assert result.value["fear_greed_index"] == 62
    assert result.value["fear_greed_category"] == "Greed"
    assert result.value["fear_greed_reason"] is None
    assert result.value["top_subreddit_topics"] == []


def test_provider_get_trending_topics_http_error() -> None:
    client = _make_client()
    with respx.mock() as mock:
        mock.get(API_URL).respond(500)
        provider = FearGreedProvider(client=client)
        result = provider.get_trending_topics(24)
    assert result.value is None
    assert result.reason == "http_error"


def test_provider_get_trending_topics_rate_limited() -> None:
    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=3600)
    bucket.acquire()
    client = _make_client(bucket=bucket)
    provider = FearGreedProvider(client=client)
    result = provider.get_trending_topics(24)
    assert result.value is None
    assert result.reason == "rate_limited"


def test_provider_other_methods_no_coverage() -> None:
    provider = FearGreedProvider(client=_make_client())
    news = provider.get_recent_news("BTC", 24)
    sent = provider.get_social_sentiment("BTC", 24)
    assert news.reason == "no_coverage"
    assert sent.reason == "no_coverage"
