"""Unit tests for AlchemyClient (respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.alchemy import (
    CHAIN_RPC_BASE,
    AlchemyAuthError,
    AlchemyClient,
    AlchemyHTTPError,
    AlchemyRateLimitedError,
)
from caimts.mcp_servers.ta.cache import TTLCache


def _make_client(
    bucket: TokenBucket | None = None,
    api_key: str = "test-key",
) -> AlchemyClient:
    return AlchemyClient(
        api_key=api_key,
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=60, refill_rate=60, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


def _rpc_url(chain: str) -> str:
    return f"{CHAIN_RPC_BASE[chain]}/test-key"


# ---------- construction / auth -------------------------------------------


def test_init_without_key_raises_auth_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALCHEMY_API_KEY", raising=False)
    with pytest.raises(AlchemyAuthError):
        AlchemyClient()


def test_init_with_explicit_key_ok() -> None:
    client = AlchemyClient(
        api_key="explicit",
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=10),
    )
    assert client is not None


def test_init_reads_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALCHEMY_API_KEY", "env-key")
    client = AlchemyClient(
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=10),
    )
    assert client is not None


# ---------- route_for_ticker ----------------------------------------------


def test_route_for_ticker_mapped_evm() -> None:
    client = _make_client()
    eth_route = client.route_for_ticker("ETH/USDT")
    assert eth_route is not None
    assert eth_route.chain == "ethereum"
    assert eth_route.asset == "ETH"
    assert eth_route.category == "external"

    bnb_route = client.route_for_ticker("BNB/USDT")
    assert bnb_route is not None
    assert bnb_route.chain == "bsc"
    assert bnb_route.asset == "BNB"


def test_route_for_ticker_unmapped_returns_none() -> None:
    client = _make_client()
    assert client.route_for_ticker("BTC/USDT") is None
    assert client.route_for_ticker("DOGE/USDT") is None
    assert client.route_for_ticker("SOL/USDT") is None
    assert client.route_for_ticker("FAKECOIN/USDT") is None


def test_route_for_ticker_case_insensitive_bare() -> None:
    client = _make_client()
    route = client.route_for_ticker("  eth  ")
    assert route is not None
    assert route.asset == "ETH"


# ---------- latest_block ---------------------------------------------------


@respx.mock
def test_latest_block_parses_hex() -> None:
    respx.post(_rpc_url("ethereum")).respond(
        200, json={"jsonrpc": "2.0", "id": 1, "result": "0x10"}
    )
    client = _make_client()
    assert client.latest_block("ethereum") == 16


@respx.mock
def test_latest_block_caches() -> None:
    route = respx.post(_rpc_url("ethereum")).respond(
        200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}
    )
    client = _make_client()
    client.latest_block("ethereum")
    client.latest_block("ethereum")
    assert route.call_count == 1


@respx.mock
def test_latest_block_non_hex_raises() -> None:
    respx.post(_rpc_url("ethereum")).respond(
        200, json={"jsonrpc": "2.0", "id": 1, "result": 42}
    )
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client.latest_block("ethereum")


# ---------- fetch_transfers: happy paths ---------------------------------


@respx.mock
def test_fetch_transfers_to_direction_parses_rows() -> None:
    # latest_block first, then getAssetTransfers — both hit the same URL.
    respx.post(_rpc_url("ethereum")).mock(side_effect=[
        httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": "0x100000"}
        ),
        httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "transfers": [
                        {
                            "blockNum": "0xfffff",
                            "hash": "0xabc",
                            "from": "0xSENDER",
                            "to": "0xRECEIVER",
                            "value": 1.5,
                            "asset": "ETH",
                            "category": "external",
                            "metadata": {"blockTimestamp": "2026-04-23T00:00:00Z"},
                        },
                        {
                            "blockNum": "0xffffe",
                            "hash": "0xdef",
                            "from": "0xS2",
                            "to": "0xR2",
                            "value": 0.5,
                            "asset": "ETH",
                            "category": "external",
                            "metadata": {"blockTimestamp": "2026-04-22T12:00:00Z"},
                        },
                    ]
                },
            },
        ),
    ])
    client = _make_client()
    rows = client.fetch_transfers(
        "ethereum", "0xabc", "ETH", "external", "to", 1
    )
    assert len(rows) == 2
    assert rows[0]["value"] == 1.5
    assert rows[0]["asset"] == "ETH"
    assert rows[0]["from"] == "0xsender"  # lowercased
    assert rows[0]["timestamp"] == "2026-04-23T00:00:00Z"


@respx.mock
def test_fetch_transfers_from_direction_uses_from_address_param() -> None:
    requests: list[dict] = []

    def _capture(request: httpx.Request) -> httpx.Response:
        import json as _json
        body = _json.loads(request.content.decode())
        requests.append(body)
        if body["method"] == "eth_blockNumber":
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}
            )
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}},
        )

    respx.post(_rpc_url("ethereum")).mock(side_effect=_capture)
    client = _make_client()
    client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "from", 1)

    # First call is eth_blockNumber; second is alchemy_getAssetTransfers
    assert requests[1]["method"] == "alchemy_getAssetTransfers"
    params = requests[1]["params"][0]
    assert "fromAddress" in params
    assert params["fromAddress"] == "0xabc"
    assert "toAddress" not in params


@respx.mock
def test_fetch_transfers_to_direction_uses_to_address_param() -> None:
    requests: list[dict] = []

    def _capture(request: httpx.Request) -> httpx.Response:
        import json as _json
        body = _json.loads(request.content.decode())
        requests.append(body)
        if body["method"] == "eth_blockNumber":
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}
            )
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}},
        )

    respx.post(_rpc_url("ethereum")).mock(side_effect=_capture)
    client = _make_client()
    client.fetch_transfers("ethereum", "0xdeadbeef", "ETH", "external", "to", 1)

    assert requests[1]["params"][0]["toAddress"] == "0xdeadbeef"
    assert "fromAddress" not in requests[1]["params"][0]


@respx.mock
def test_fetch_transfers_computes_from_block_using_block_time() -> None:
    requests: list[dict] = []

    def _capture(request: httpx.Request) -> httpx.Response:
        import json as _json
        body = _json.loads(request.content.decode())
        requests.append(body)
        if body["method"] == "eth_blockNumber":
            # Latest block = 1000000
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": 1, "result": hex(1_000_000)}
            )
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}}
        )

    respx.post(_rpc_url("ethereum")).mock(side_effect=_capture)
    client = _make_client()
    client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1)

    # Ethereum = 12s/block → 7200 blocks/day; window 1 day → fromBlock = 1000000-7200 = 992800
    from_block = int(requests[1]["params"][0]["fromBlock"], 16)
    assert from_block == 1_000_000 - 7200


@respx.mock
def test_fetch_transfers_skips_rows_with_null_value() -> None:
    respx.post(_rpc_url("ethereum")).mock(side_effect=[
        httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}),
        httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "transfers": [
                        {"value": None, "asset": "ETH", "from": "a", "to": "b"},
                        {"value": 1.0, "asset": "ETH", "from": "a", "to": "b"},
                    ]
                },
            },
        ),
    ])
    client = _make_client()
    rows = client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1)
    assert len(rows) == 1
    assert rows[0]["value"] == 1.0


@respx.mock
def test_fetch_transfers_drops_asset_mismatch() -> None:
    respx.post(_rpc_url("ethereum")).mock(side_effect=[
        httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}),
        httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "transfers": [
                        {"value": 1.0, "asset": "ETH", "from": "a", "to": "b"},
                        {"value": 100.0, "asset": "USDC", "from": "a", "to": "b"},
                    ]
                },
            },
        ),
    ])
    client = _make_client()
    rows = client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1)
    assert len(rows) == 1
    assert rows[0]["asset"] == "ETH"


@respx.mock
def test_fetch_transfers_empty_transfers_is_empty_list() -> None:
    respx.post(_rpc_url("ethereum")).mock(side_effect=[
        httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}),
        httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}}
        ),
    ])
    client = _make_client()
    assert client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1) == []


@respx.mock
def test_fetch_transfers_caches_per_key() -> None:
    # Primed cache so subsequent calls don't hit the mock.
    respx.post(_rpc_url("ethereum")).mock(side_effect=[
        httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": "0x1000"}),
        httpx.Response(
            200, json={"jsonrpc": "2.0", "id": 1, "result": {"transfers": []}}
        ),
    ])
    client = _make_client()
    client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1)
    # Second identical call must hit cache — no additional mock entries needed.
    assert client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 1) == []


# ---------- fetch_transfers: input validation ---------------------------


def test_fetch_transfers_invalid_direction_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "sideways", 1)


def test_fetch_transfers_nonpositive_window_raises() -> None:
    client = _make_client()
    with pytest.raises(ValueError):
        client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", 0)
    with pytest.raises(ValueError):
        client.fetch_transfers("ethereum", "0xabc", "ETH", "external", "to", -1)


def test_unsupported_chain_raises() -> None:
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client._url_for_chain("mars")


# ---------- exception translation ----------------------------------------


@respx.mock
def test_upstream_401_translates_to_auth_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(401)
    client = _make_client()
    with pytest.raises(AlchemyAuthError):
        client.latest_block("ethereum")


@respx.mock
def test_upstream_403_translates_to_auth_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(403)
    client = _make_client()
    with pytest.raises(AlchemyAuthError):
        client.latest_block("ethereum")


@respx.mock
def test_upstream_429_translates_to_rate_limited() -> None:
    respx.post(_rpc_url("ethereum")).respond(429)
    client = _make_client()
    with pytest.raises(AlchemyRateLimitedError):
        client.latest_block("ethereum")


@respx.mock
def test_upstream_5xx_translates_to_http_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(503)
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client.latest_block("ethereum")


@respx.mock
def test_jsonrpc_error_translates_to_http_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(
        200,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "error": {"code": -32602, "message": "Invalid params"},
        },
    )
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client.latest_block("ethereum")


def test_bucket_drain_translates_to_rate_limited() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    client = _make_client(bucket=drained)
    with pytest.raises(AlchemyRateLimitedError):
        client.latest_block("ethereum")


@respx.mock
def test_non_json_response_translates_to_http_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(200, content=b"not json")
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client.latest_block("ethereum")


@respx.mock
def test_non_dict_payload_translates_to_http_error() -> None:
    respx.post(_rpc_url("ethereum")).respond(200, json=["not", "a", "dict"])
    client = _make_client()
    with pytest.raises(AlchemyHTTPError):
        client.latest_block("ethereum")
