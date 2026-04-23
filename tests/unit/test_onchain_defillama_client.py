"""Unit tests for DeFiLlamaClient (respx-mocked)."""

from __future__ import annotations

import httpx
import pytest
import respx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.defillama import (
    API_BASE,
    STABLECOINS_BASE,
    DeFiLlamaClient,
    DeFiLlamaHTTPError,
    DeFiLlamaRateLimitedError,
    _slice_recent_days,
    _slice_recent_pairs,
)
from caimts.mcp_servers.ta.cache import TTLCache

_DAY_S = 86_400


def _make_client(bucket: TokenBucket | None = None) -> DeFiLlamaClient:
    return DeFiLlamaClient(
        http=httpx.Client(timeout=5.0),
        bucket=bucket or TokenBucket(capacity=30, refill_rate=30, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
    )


# ---------- slicing helpers ------------------------------------------------


def test_slice_recent_days_keeps_entries_within_window() -> None:
    base = 1_700_000_000
    entries = [
        {"date": base - 10 * _DAY_S, "tvl": 1.0},
        {"date": base - 5 * _DAY_S, "tvl": 2.0},
        {"date": base - 2 * _DAY_S, "tvl": 3.0},
        {"date": base, "tvl": 4.0},
    ]
    sliced = _slice_recent_days(entries, window_days=3)
    assert [e["tvl"] for e in sliced] == [3.0, 4.0]


def test_slice_recent_days_empty_input() -> None:
    assert _slice_recent_days([], window_days=7) == []


def test_slice_recent_days_skips_malformed_dates() -> None:
    entries = [
        {"date": 1_700_000_000, "tvl": 1.0},
        {"date": "not-a-number", "tvl": 2.0},
        {"date": None, "tvl": 3.0},
    ]
    sliced = _slice_recent_days(entries, window_days=1)
    assert [e["tvl"] for e in sliced] == [1.0]


def test_slice_recent_pairs_keeps_entries_within_window() -> None:
    base = 1_700_000_000
    pairs = [
        [base - 10 * _DAY_S, 100.0],
        [base - 3 * _DAY_S, 200.0],
        [base, 300.0],
    ]
    assert _slice_recent_pairs(pairs, window_days=5) == [
        [base - 3 * _DAY_S, 200.0],
        [base, 300.0],
    ]


def test_slice_recent_pairs_empty_input() -> None:
    assert _slice_recent_pairs([], window_days=7) == []


# ---------- chain_for_ticker ----------------------------------------------


def test_chain_for_ticker_handles_trading_pair() -> None:
    client = _make_client()
    assert client.chain_for_ticker("BTC/USDT") == "Bitcoin"
    assert client.chain_for_ticker("eth/usdt") == "Ethereum"
    assert client.chain_for_ticker("  SOL/USDT  ") == "Solana"


def test_chain_for_ticker_returns_none_for_unmapped() -> None:
    client = _make_client()
    assert client.chain_for_ticker("DOGE/USDT") is None
    assert client.chain_for_ticker("FAKECOIN/USDT") is None


def test_chain_for_ticker_accepts_bare_ticker() -> None:
    client = _make_client()
    assert client.chain_for_ticker("ETH") == "Ethereum"


def test_custom_ticker_map_honored() -> None:
    client = DeFiLlamaClient(
        http=httpx.Client(timeout=5.0),
        bucket=TokenBucket(capacity=30, refill_rate=30, refill_interval_seconds=60),
        cache=TTLCache(default_ttl=60),
        ticker_to_chain={"FOO": "SomeChain"},
    )
    assert client.chain_for_ticker("FOO/USDT") == "SomeChain"
    assert client.chain_for_ticker("BTC/USDT") is None


# ---------- fetch_chain_tvl_history --------------------------------------


@respx.mock
def test_fetch_chain_tvl_history_parses_and_slices() -> None:
    base = 1_700_000_000
    full_payload = [
        {"date": base - 30 * _DAY_S, "tvl": 100.0},
        {"date": base - 10 * _DAY_S, "tvl": 200.0},
        {"date": base - 3 * _DAY_S, "tvl": 300.0},
        {"date": base, "tvl": 400.0},
    ]
    respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum").respond(
        200, json=full_payload
    )
    client = _make_client()
    rows = client.fetch_chain_tvl_history("Ethereum", window_days=5)
    assert len(rows) == 2
    assert rows[-1] == {"date": base, "tvl": 400.0}


@respx.mock
def test_fetch_chain_tvl_history_caches_result() -> None:
    route = respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum").respond(
        200, json=[{"date": 1_700_000_000, "tvl": 1.0}]
    )
    client = _make_client()
    client.fetch_chain_tvl_history("Ethereum", window_days=1)
    client.fetch_chain_tvl_history("Ethereum", window_days=1)
    assert route.call_count == 1


@respx.mock
def test_fetch_chain_tvl_history_rate_limited_bucket() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum")
    client = _make_client(bucket=drained)
    with pytest.raises(DeFiLlamaRateLimitedError):
        client.fetch_chain_tvl_history("Ethereum", window_days=1)
    assert not route.called


@respx.mock
def test_fetch_chain_tvl_history_429_translates() -> None:
    respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum").respond(429)
    client = _make_client()
    with pytest.raises(DeFiLlamaRateLimitedError):
        client.fetch_chain_tvl_history("Ethereum", window_days=1)


@respx.mock
def test_fetch_chain_tvl_history_server_error_translates() -> None:
    respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum").respond(503)
    client = _make_client()
    with pytest.raises(DeFiLlamaHTTPError):
        client.fetch_chain_tvl_history("Ethereum", window_days=1)


@respx.mock
def test_fetch_chain_tvl_history_handles_url_encoding_for_spaces() -> None:
    respx.get(f"{API_BASE}/v2/historicalChainTvl/OP%20Mainnet").respond(
        200, json=[{"date": 1_700_000_000, "tvl": 42.0}]
    )
    client = _make_client()
    rows = client.fetch_chain_tvl_history("OP Mainnet", window_days=1)
    assert rows == [{"date": 1_700_000_000, "tvl": 42.0}]


@respx.mock
def test_fetch_chain_tvl_history_unexpected_shape_raises() -> None:
    respx.get(f"{API_BASE}/v2/historicalChainTvl/Ethereum").respond(
        200, json={"not": "a list"}
    )
    client = _make_client()
    with pytest.raises(DeFiLlamaHTTPError):
        client.fetch_chain_tvl_history("Ethereum", window_days=1)


# ---------- fetch_dex_volume_chart ---------------------------------------


@respx.mock
def test_fetch_dex_volume_chart_parses_pairs_and_slices() -> None:
    base = 1_700_000_000
    respx.get(f"{API_BASE}/overview/dexs/Ethereum").respond(
        200,
        json={
            "totalDataChart": [
                [base - 30 * _DAY_S, 1000.0],
                [base - 5 * _DAY_S, 2000.0],
                [base, 3000.0],
            ],
            "totalDataChartBreakdown": [],
        },
    )
    client = _make_client()
    chart = client.fetch_dex_volume_chart("Ethereum", window_days=7)
    assert len(chart) == 2
    assert chart[-1] == [base, 3000.0]


@respx.mock
def test_fetch_dex_volume_chart_empty_chart_returns_empty() -> None:
    respx.get(f"{API_BASE}/overview/dexs/Tron").respond(
        200, json={"totalDataChart": [], "totalDataChartBreakdown": []}
    )
    client = _make_client()
    assert client.fetch_dex_volume_chart("Tron", window_days=1) == []


@respx.mock
def test_fetch_dex_volume_chart_skips_null_and_malformed_entries() -> None:
    respx.get(f"{API_BASE}/overview/dexs/Ethereum").respond(
        200,
        json={
            "totalDataChart": [
                [1_700_000_000, None],
                [1_700_000_000, 100.0],
                ["bad", "pair"],
                [1_700_000_000],
            ],
            "totalDataChartBreakdown": [],
        },
    )
    client = _make_client()
    chart = client.fetch_dex_volume_chart("Ethereum", window_days=1)
    assert len(chart) == 1
    assert chart[0][1] == 100.0


@respx.mock
def test_fetch_dex_volume_chart_caches_result() -> None:
    route = respx.get(f"{API_BASE}/overview/dexs/Ethereum").respond(
        200,
        json={"totalDataChart": [[1_700_000_000, 1.0]], "totalDataChartBreakdown": []},
    )
    client = _make_client()
    client.fetch_dex_volume_chart("Ethereum", window_days=1)
    client.fetch_dex_volume_chart("Ethereum", window_days=1)
    assert route.call_count == 1


# ---------- fetch_stablecoin_supply --------------------------------------


@respx.mock
def test_fetch_stablecoin_supply_parses_circulating_usd() -> None:
    base = 1_700_000_000
    respx.get(f"{STABLECOINS_BASE}/stablecoincharts/Ethereum").respond(
        200,
        json=[
            {
                "date": str(base - 3 * _DAY_S),
                "totalCirculatingUSD": {"peggedUSD": 100_000_000_000.0},
            },
            {
                "date": str(base),
                "totalCirculatingUSD": {"peggedUSD": 105_000_000_000.0},
            },
        ],
    )
    client = _make_client()
    rows = client.fetch_stablecoin_supply("Ethereum", window_days=7)
    assert len(rows) == 2
    assert rows[0]["total_circulating_usd"] == 100_000_000_000.0
    assert rows[1]["total_circulating_usd"] == 105_000_000_000.0


@respx.mock
def test_fetch_stablecoin_supply_handles_missing_circulating_key() -> None:
    respx.get(f"{STABLECOINS_BASE}/stablecoincharts/Ethereum").respond(
        200, json=[{"date": 1_700_000_000}]
    )
    client = _make_client()
    rows = client.fetch_stablecoin_supply("Ethereum", window_days=1)
    assert rows == [{"date": 1_700_000_000, "total_circulating_usd": None}]


@respx.mock
def test_fetch_stablecoin_supply_rate_limited_bucket_skips_call() -> None:
    drained = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=60)
    assert drained.acquire()
    route = respx.get(f"{STABLECOINS_BASE}/stablecoincharts/Ethereum")
    client = _make_client(bucket=drained)
    with pytest.raises(DeFiLlamaRateLimitedError):
        client.fetch_stablecoin_supply("Ethereum", window_days=1)
    assert not route.called
