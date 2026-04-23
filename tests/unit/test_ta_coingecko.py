"""Tests for CoinGeckoClient (respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.ta.cache import TTLCache
from caimts.mcp_servers.ta.coingecko import CoinGeckoClient

_BASE = "https://api.coingecko.com/api/v3"


def _make_client(bucket: TokenBucket | None = None) -> CoinGeckoClient:
    transport = httpx.HTTPTransport()  # real transport — respx intercepts anyway
    http = httpx.Client(base_url=_BASE, transport=transport, timeout=5.0)
    return CoinGeckoClient(
        client=http,
        bucket=bucket or TokenBucket(capacity=30, refill_rate=30, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


@respx.mock
def test_successful_market_cap_lookup() -> None:
    respx.get(f"{_BASE}/coins/list").respond(
        200, json=[{"id": "bitcoin", "symbol": "btc", "name": "Bitcoin"}]
    )
    respx.get(f"{_BASE}/coins/markets").respond(
        200, json=[{"id": "bitcoin", "market_cap": 1_234_000_000_000.0}]
    )

    client = _make_client()
    result = client.get_market_cap("BTC")
    assert result.value == pytest.approx(1_234_000_000_000.0)
    assert result.reason is None


@respx.mock
def test_no_match_returns_structured_reason() -> None:
    respx.get(f"{_BASE}/coins/list").respond(
        200, json=[{"id": "bitcoin", "symbol": "btc", "name": "Bitcoin"}]
    )
    client = _make_client()
    result = client.get_market_cap("DOESNOTEXIST")
    assert result.value is None
    assert result.reason == "no_coingecko_match"


@respx.mock
def test_ambiguous_symbol_returns_structured_reason() -> None:
    respx.get(f"{_BASE}/coins/list").respond(
        200,
        json=[
            {"id": "bittorrent", "symbol": "btt", "name": "BitTorrent"},
            {"id": "blocktrade-token", "symbol": "btt", "name": "BlocktradeToken"},
        ],
    )
    client = _make_client()
    result = client.get_market_cap("BTT")
    assert result.value is None
    assert result.reason == "ambiguous_coingecko_match"


@respx.mock
def test_rate_limit_on_list_returns_reason() -> None:
    # Drain the bucket before any lookup — /coins/list should not be hit.
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.get(f"{_BASE}/coins/list")

    client = _make_client(bucket=drained)
    result = client.get_market_cap("BTC")
    assert result.value is None
    assert result.reason == "rate_limited"
    assert not route.called


@respx.mock
def test_cache_hit_avoids_second_http_call() -> None:
    list_route = respx.get(f"{_BASE}/coins/list").respond(
        200, json=[{"id": "bitcoin", "symbol": "btc", "name": "Bitcoin"}]
    )
    markets_route = respx.get(f"{_BASE}/coins/markets").respond(
        200, json=[{"id": "bitcoin", "market_cap": 99.0}]
    )

    client = _make_client()
    first = client.get_market_cap("BTC")
    second = client.get_market_cap("BTC")

    assert first == second
    assert list_route.call_count == 1
    assert markets_route.call_count == 1  # second call served from TTL cache


@respx.mock
def test_rate_limit_on_markets_endpoint_returns_reason() -> None:
    respx.get(f"{_BASE}/coins/list").respond(
        200, json=[{"id": "bitcoin", "symbol": "btc", "name": "Bitcoin"}]
    )
    # Bucket sized to allow exactly one acquire (the /coins/list load).
    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    client = _make_client(bucket=bucket)

    result = client.get_market_cap("BTC")
    assert result.value is None
    assert result.reason == "rate_limited"


@respx.mock
def test_list_top_n_returns_uppercased_symbols_in_order() -> None:
    respx.get(f"{_BASE}/coins/markets").respond(
        200,
        json=[
            {"id": "bitcoin", "symbol": "btc", "market_cap": 1_000},
            {"id": "ethereum", "symbol": "eth", "market_cap": 500},
            {"id": "solana", "symbol": "sol", "market_cap": 200},
        ],
    )
    client = _make_client()
    result = client.list_top_n_by_market_cap(3)
    assert result == ["BTC", "ETH", "SOL"]


@respx.mock
def test_list_top_n_skips_entries_without_symbol() -> None:
    respx.get(f"{_BASE}/coins/markets").respond(
        200,
        json=[
            {"id": "bitcoin", "symbol": "btc"},
            {"id": "orphan", "symbol": ""},
            {"id": "ethereum", "symbol": "eth"},
        ],
    )
    client = _make_client()
    result = client.list_top_n_by_market_cap(3)
    assert result == ["BTC", "ETH"]


def test_list_top_n_rejects_out_of_range() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.list_top_n_by_market_cap(0)
    with pytest.raises(ValueError):
        client.list_top_n_by_market_cap(251)


@respx.mock
def test_list_top_n_returns_none_when_rate_limited() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.get(f"{_BASE}/coins/markets")

    client = _make_client(bucket=drained)
    result = client.list_top_n_by_market_cap(10)
    assert result is None
    assert not route.called


@respx.mock
def test_list_top_n_returns_none_on_http_error() -> None:
    respx.get(f"{_BASE}/coins/markets").respond(503)
    client = _make_client()
    result = client.list_top_n_by_market_cap(5)
    assert result is None
