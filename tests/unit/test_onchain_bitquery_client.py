"""Unit tests for BitqueryClient (respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.bitquery import (
    API_BASE,
    BitqueryAuthError,
    BitqueryClient,
    BitqueryHTTPError,
    BitqueryRateLimitedError,
)
from caimts.mcp_servers.ta.cache import TTLCache


def _make_client(
    bucket: TokenBucket | None = None,
    api_key: str = "test-key",
) -> BitqueryClient:
    return BitqueryClient(
        api_key=api_key,
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


# ---------- construction / auth -------------------------------------------


def test_init_without_key_raises_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BITQUERY_API_KEY", raising=False)
    with pytest.raises(BitqueryAuthError):
        BitqueryClient()


def test_init_with_explicit_key_ok() -> None:
    client = BitqueryClient(
        api_key="explicit",
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=10),
    )
    assert client is not None


def test_init_reads_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BITQUERY_API_KEY", "env-key")
    client = BitqueryClient(
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=10),
    )
    assert client is not None


# ---------- route_for_ticker ----------------------------------------------


def test_route_for_ticker_evm_chains() -> None:
    client = _make_client()
    assert client.route_for_ticker("ETH/USDT") == ("ethereum", "ethereum", "ETH")
    assert client.route_for_ticker("BNB/USDT") == ("ethereum", "bsc", "BNB")
    assert client.route_for_ticker("MATIC/USDT") == ("ethereum", "matic", "MATIC")
    assert client.route_for_ticker("ARB/USDT") == ("ethereum", "arbitrum", "ETH")


def test_route_for_ticker_solana() -> None:
    client = _make_client()
    assert client.route_for_ticker("SOL/USDT") == ("solana", "solana", "SOL")


def test_route_for_ticker_unmapped_returns_none() -> None:
    client = _make_client()
    assert client.route_for_ticker("BTC/USDT") is None
    assert client.route_for_ticker("DOGE/USDT") is None
    assert client.route_for_ticker("FAKECOIN/USDT") is None


def test_route_for_ticker_case_insensitive_bare() -> None:
    client = _make_client()
    assert client.route_for_ticker("eth") == ("ethereum", "ethereum", "ETH")
    assert client.route_for_ticker("  ETH  ") == ("ethereum", "ethereum", "ETH")


# ---------- fetch_exchange_flows (EVM) ------------------------------------


@respx.mock
def test_fetch_exchange_flows_evm_parses_aggregates() -> None:
    respx.post(API_BASE).respond(
        200,
        json={
            "data": {
                "ethereum": {
                    "inflows": [
                        {"count": 42, "amount": 1500.0, "amount_usd": 3_000_000.0},
                    ],
                    "outflows": [
                        {"count": 35, "amount": 1200.0, "amount_usd": 2_400_000.0},
                    ],
                }
            }
        },
    )
    client = _make_client()
    result = client.fetch_exchange_flows(
        "ethereum", "ethereum", "ETH", window_days=1,
        exchange_addresses=["0xabc"],
    )
    assert result["inflow_count"] == 42
    assert result["inflow_amount_native"] == 1500.0
    assert result["inflow_amount_usd"] == 3_000_000.0
    assert result["outflow_count"] == 35
    assert result["outflow_amount_native"] == 1200.0
    assert result["outflow_amount_usd"] == 2_400_000.0
    # net_flow = outflow - inflow
    assert result["net_flow_native"] == -300.0
    assert result["net_flow_usd"] == -600_000.0


@respx.mock
def test_fetch_exchange_flows_empty_aggregates_are_zero() -> None:
    respx.post(API_BASE).respond(
        200,
        json={"data": {"ethereum": {"inflows": [], "outflows": []}}},
    )
    client = _make_client()
    result = client.fetch_exchange_flows(
        "ethereum", "ethereum", "ETH", 1, ["0xabc"]
    )
    assert result["inflow_count"] == 0
    assert result["inflow_amount_native"] == 0.0
    assert result["outflow_count"] == 0


@respx.mock
def test_fetch_exchange_flows_caches_result() -> None:
    route = respx.post(API_BASE).respond(
        200,
        json={"data": {"ethereum": {"inflows": [], "outflows": []}}},
    )
    client = _make_client()
    client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])
    client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])
    assert route.call_count == 1


@respx.mock
def test_fetch_exchange_flows_address_order_does_not_bust_cache() -> None:
    route = respx.post(API_BASE).respond(
        200,
        json={"data": {"ethereum": {"inflows": [], "outflows": []}}},
    )
    client = _make_client()
    client.fetch_exchange_flows(
        "ethereum", "ethereum", "ETH", 1, ["0xabc", "0xdef"]
    )
    # Same addresses, different order — should hit cache since we sort internally.
    client.fetch_exchange_flows(
        "ethereum", "ethereum", "ETH", 1, ["0xdef", "0xabc"]
    )
    assert route.call_count == 1


def test_fetch_exchange_flows_empty_addresses_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, [])


@respx.mock
def test_fetch_exchange_flows_solana_uses_solana_schema() -> None:
    respx.post(API_BASE).respond(
        200,
        json={
            "data": {
                "solana": {
                    "inflows": [{"count": 10, "amount": 500.0, "amount_usd": 100_000.0}],
                    "outflows": [{"count": 5, "amount": 250.0, "amount_usd": 50_000.0}],
                }
            }
        },
    )
    client = _make_client()
    result = client.fetch_exchange_flows(
        "solana", "solana", "SOL", 1, ["5tzF..."]
    )
    assert result["inflow_count"] == 10
    assert result["outflow_count"] == 5


def test_fetch_exchange_flows_unsupported_schema_raises() -> None:
    client = _make_client()
    with pytest.raises(BitqueryHTTPError):
        client.fetch_exchange_flows("bitcoin", "bitcoin", "BTC", 1, ["1abc"])


# ---------- fetch_whale_transfers -----------------------------------------


@respx.mock
def test_fetch_whale_transfers_evm_parses_aggregate() -> None:
    respx.post(API_BASE).respond(
        200,
        json={
            "data": {
                "ethereum": {
                    "transfers": [
                        {"count": 7, "amount": 2000.0, "amount_usd": 4_000_000.0},
                    ]
                }
            }
        },
    )
    client = _make_client()
    result = client.fetch_whale_transfers(
        "ethereum", "ethereum", "ETH", 1, min_amount_native=500.0
    )
    assert result["count"] == 7
    assert result["total_amount_native"] == 2000.0
    assert result["total_amount_usd"] == 4_000_000.0


@respx.mock
def test_fetch_whale_transfers_solana_schema() -> None:
    respx.post(API_BASE).respond(
        200,
        json={
            "data": {
                "solana": {
                    "transfers": [
                        {"count": 3, "amount": 1000.0, "amount_usd": 200_000.0},
                    ]
                }
            }
        },
    )
    client = _make_client()
    result = client.fetch_whale_transfers(
        "solana", "solana", "SOL", 1, min_amount_native=100.0
    )
    assert result["count"] == 3


def test_fetch_whale_transfers_nonpositive_threshold_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_whale_transfers("ethereum", "ethereum", "ETH", 1, 0.0)
    with pytest.raises(ValueError):
        client.fetch_whale_transfers("ethereum", "ethereum", "ETH", 1, -1.0)


# ---------- exception translation ------------------------------------------


@respx.mock
def test_upstream_401_translates_to_auth_error() -> None:
    respx.post(API_BASE).respond(401)
    client = _make_client()
    with pytest.raises(BitqueryAuthError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])


@respx.mock
def test_upstream_403_translates_to_auth_error() -> None:
    respx.post(API_BASE).respond(403)
    client = _make_client()
    with pytest.raises(BitqueryAuthError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])


@respx.mock
def test_upstream_429_translates_to_rate_limited() -> None:
    respx.post(API_BASE).respond(429)
    client = _make_client()
    with pytest.raises(BitqueryRateLimitedError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])


@respx.mock
def test_upstream_5xx_translates_to_http_error() -> None:
    respx.post(API_BASE).respond(503)
    client = _make_client()
    with pytest.raises(BitqueryHTTPError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])


@respx.mock
def test_graphql_errors_in_payload_translate_to_http_error() -> None:
    respx.post(API_BASE).respond(
        200,
        json={
            "errors": [{"message": "Field 'foo' does not exist"}],
            "data": None,
        },
    )
    client = _make_client()
    with pytest.raises(BitqueryHTTPError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])


@respx.mock
def test_rate_limit_bucket_drain_skips_http_call() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.post(API_BASE)
    client = _make_client(bucket=drained)
    with pytest.raises(BitqueryRateLimitedError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])
    assert not route.called


@respx.mock
def test_non_json_response_translates_to_http_error() -> None:
    respx.post(API_BASE).respond(200, content=b"not json")
    client = _make_client()
    with pytest.raises(BitqueryHTTPError):
        client.fetch_exchange_flows("ethereum", "ethereum", "ETH", 1, ["0xabc"])
