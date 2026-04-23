"""On-chain MCP server (stdio).

Exposes a combined toolset from three data sources composed into one
tool surface:

CoinMetrics (keyless, STORY-003c) — network metrics via Community tier:
- `get_network_metrics(symbol, window_days)`

Alchemy (auth, STORY-003d) — exchange-flow + whale aggregates for EVM
chains via `alchemy_getAssetTransfers`:
- `get_exchange_flows(symbol, window_days)`
- `get_whale_activity(symbol, threshold_usd, window_days)`

DeFiLlama (keyless, STORY-003b) — chain-level DeFi metrics:
- `get_chain_tvl(symbol, window_days)`
- `get_dex_volume(symbol, window_days)`
- `get_stablecoin_supply(symbol, window_days)`

Envelope on success:  `{"status": "ok", "data": ..., "provider": "<name>"}`
Envelope on miss:     `{"status": "ok", "data": null, "reason": "<code>", "provider": "<name>"}`
Envelope on bucket:   `{"status": "rate_limited", "retry_after": 1.0}`
Envelope on bad arg:  `{"status": "error", "reason": "<code>"}`

Misses are returned as `status: "ok"` with null data + a reason so the
analyst treats them as an explicit data gap (per FR-002) rather than a
transport failure — coverage holes, missing API keys, and unsupported
chains are first-class information, not errors.

The three `OnChainProvider` methods (get_network_metrics, get_exchange_flows,
get_whale_activity) are routed through a `CompositeOnChainProvider` wiring
`[CoinMetricsProvider, AlchemyProvider]` — CoinMetrics answers network
metrics, Alchemy answers flow/whale, and each returns `no_coverage` for
methods it doesn't own so the composite falls through cleanly.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

import caimts.common.env  # noqa: F401 — side effect: load .env into os.environ
from caimts.common.progress import emit
from caimts.mcp_servers.onchain.alchemy import build_alchemy_or_stub
from caimts.mcp_servers.onchain.coinmetrics import CoinMetricsProvider
from caimts.mcp_servers.onchain.defillama import (
    DeFiLlamaClient,
    DeFiLlamaHTTPError,
    DeFiLlamaRateLimitedError,
)
from caimts.mcp_servers.onchain.provider import (
    CompositeOnChainProvider,
    OnChainProvider,
    OnChainResult,
)

mcp = FastMCP("caimts-onchain")

_provider: OnChainProvider | None = None
_defillama_client: DeFiLlamaClient | None = None


# ---------- shared helpers -------------------------------------------------


def _get_provider() -> OnChainProvider:
    """Return the lazily-constructed composite provider.

    Built on first access so import-time cost stays low and Alchemy
    auth-status (based on `ALCHEMY_API_KEY`) is evaluated at runtime
    rather than module load.
    """
    global _provider
    if _provider is None:
        _provider = CompositeOnChainProvider(
            [CoinMetricsProvider(), build_alchemy_or_stub()]
        )
    return _provider


def _get_defillama() -> DeFiLlamaClient:
    global _defillama_client
    if _defillama_client is None:
        _defillama_client = DeFiLlamaClient()
    return _defillama_client


def _envelope(result: OnChainResult) -> dict[str, Any]:
    if result.value is None:
        return {
            "status": "ok",
            "data": None,
            "reason": result.reason,
            "provider": result.provider,
        }
    return {"status": "ok", "data": result.value, "provider": result.provider}


def _invalid(reason: str) -> dict[str, Any]:
    return {"status": "error", "reason": reason}


def _rate_limited(retry_after: float = 1.0) -> dict[str, Any]:
    return {"status": "rate_limited", "retry_after": retry_after}


def _defillama_miss(reason: str) -> dict[str, Any]:
    return {
        "status": "ok",
        "data": None,
        "reason": reason,
        "provider": "defillama",
    }


def _defillama_ok(data: dict[str, Any]) -> dict[str, Any]:
    return {"status": "ok", "data": data, "provider": "defillama"}


def _pct_change(start: float | None, end: float | None) -> float | None:
    if start is None or end is None or start == 0:
        return None
    return (end - start) / start * 100


# ---------- Composite-backed tools (CoinMetrics + Alchemy, STORY-003c/d) ---


@mcp.tool()
def get_exchange_flows(symbol: str, window_days: int = 1) -> dict[str, Any]:
    """Return aggregate CEX inflow/outflow for `symbol` over `window_days`.

    Routed through Alchemy for native-currency EVM transfers on
    Ethereum, BSC, Polygon (MATIC/POL), and Avalanche. Returns
    null-with-reason for non-supported chains (BTC, DOGE, LTC, SOL —
    ``chain_not_supported``), unconfigured API keys (``auth_error``),
    or chains with no curated exchange-address coverage
    (``no_address_coverage``).
    """
    emit("onchain", f"get_exchange_flows {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")
    return _envelope(_get_provider().get_exchange_flows(symbol, window_days))


@mcp.tool()
def get_whale_activity(
    symbol: str, threshold_usd: int = 100_000, window_days: int = 1
) -> dict[str, Any]:
    """Return whale-transfer count + volume for `symbol` at/above `threshold_usd`.

    Alchemy converts the USD threshold to native units via a current
    Binance spot-price snapshot (surfaced as ``spot_price_usd`` in the
    response so the caller can audit the reference price), then filters
    transfers involving the curated CEX addresses. Semantic note: this
    measures whale movements *near exchanges*, not chain-wide — arguably
    a cleaner signal for swing-trading since DeFi swaps and bridges are
    excluded. Returns null-with-reason if no route, no spot price, or
    auth isn't configured.
    """
    emit(
        "onchain",
        f"get_whale_activity {symbol} threshold_usd={threshold_usd} window_days={window_days}",
    )
    if window_days < 1:
        return _invalid("invalid_window")
    if threshold_usd < 100_000:
        return _invalid("threshold_too_low")
    return _envelope(
        _get_provider().get_whale_activity(symbol, threshold_usd, window_days)
    )


@mcp.tool()
def get_network_metrics(symbol: str, window_days: int = 1) -> dict[str, Any]:
    """Return network activity metrics (active addresses, tx count) for `symbol`.

    Served by CoinMetrics Community — keyless, real-time. Returns
    null-with-reason ``unknown_slug`` for tickers not in the starter map.
    """
    emit("onchain", f"get_network_metrics {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")
    return _envelope(_get_provider().get_network_metrics(symbol, window_days))


# ---------- DeFiLlama-backed tools (STORY-003b) ----------------------------


@mcp.tool()
def get_chain_tvl(symbol: str, window_days: int = 7) -> dict[str, Any]:
    """Return chain-level TVL history + % change for the chain tied to `symbol`.

    Uses DeFiLlama (keyless, real-time). Returns null-with-reason
    `not_a_defi_chain` for assets not mapped to a DeFiLlama chain
    (e.g., DOGE/USDT, XRP/USDT, LINK/USDT).
    """
    emit("onchain", f"get_chain_tvl {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")

    client = _get_defillama()
    chain = client.chain_for_ticker(symbol)
    if chain is None:
        return _defillama_miss("not_a_defi_chain")

    try:
        history = client.fetch_chain_tvl_history(chain, window_days)
    except DeFiLlamaRateLimitedError:
        return _rate_limited()
    except DeFiLlamaHTTPError:
        return _defillama_miss("http_error")

    if not history:
        return _defillama_miss("no_data")

    current_tvl = history[-1].get("tvl")
    start_tvl = history[0].get("tvl")
    data: dict[str, Any] = {
        "symbol": symbol,
        "chain": chain,
        "window_days": window_days,
        "current_tvl": current_tvl,
        "window_start_tvl": start_tvl,
        "pct_change": _pct_change(start_tvl, current_tvl),
        "series": history,
    }
    return _defillama_ok(data)


@mcp.tool()
def get_dex_volume(symbol: str, window_days: int = 7) -> dict[str, Any]:
    """Return DEX trading volume on the chain tied to `symbol` over `window_days`.

    Uses DeFiLlama. Sums daily volumes in the window and reports the
    latest 24h plus a window total. Returns null-with-reason when the
    ticker isn't mapped to a chain.
    """
    emit("onchain", f"get_dex_volume {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")

    client = _get_defillama()
    chain = client.chain_for_ticker(symbol)
    if chain is None:
        return _defillama_miss("not_a_defi_chain")

    try:
        chart = client.fetch_dex_volume_chart(chain, window_days)
    except DeFiLlamaRateLimitedError:
        return _rate_limited()
    except DeFiLlamaHTTPError:
        return _defillama_miss("http_error")

    if not chart:
        return _defillama_miss("no_data")

    total_volume = sum(p[1] for p in chart if len(p) > 1 and p[1] is not None)
    latest_24h = chart[-1][1] if chart and len(chart[-1]) > 1 else None
    window_start_24h = chart[0][1] if chart and len(chart[0]) > 1 else None

    data: dict[str, Any] = {
        "symbol": symbol,
        "chain": chain,
        "window_days": window_days,
        "total_volume": total_volume,
        "latest_24h": latest_24h,
        "window_start_24h": window_start_24h,
        "pct_change_vs_window_start": _pct_change(window_start_24h, latest_24h),
        "series": chart,
    }
    return _defillama_ok(data)


@mcp.tool()
def get_stablecoin_supply(symbol: str, window_days: int = 7) -> dict[str, Any]:
    """Return stablecoin circulating supply on the chain + net flow delta.

    `net_flow` is end-of-window supply minus start-of-window supply in USD
    (positive = stablecoins minted/bridged in; negative = redeemed/bridged out).
    Serves as a proxy for capital flow into the chain's DeFi ecosystem.
    Returns null-with-reason for unmapped tickers.
    """
    emit("onchain", f"get_stablecoin_supply {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")

    client = _get_defillama()
    chain = client.chain_for_ticker(symbol)
    if chain is None:
        return _defillama_miss("not_a_defi_chain")

    try:
        series = client.fetch_stablecoin_supply(chain, window_days)
    except DeFiLlamaRateLimitedError:
        return _rate_limited()
    except DeFiLlamaHTTPError:
        return _defillama_miss("http_error")

    if not series:
        return _defillama_miss("no_data")

    start = series[0].get("total_circulating_usd")
    end = series[-1].get("total_circulating_usd")
    net_flow: float | None = None
    if isinstance(start, (int, float)) and isinstance(end, (int, float)):
        net_flow = float(end) - float(start)

    data: dict[str, Any] = {
        "symbol": symbol,
        "chain": chain,
        "window_days": window_days,
        "current_supply_usd": end,
        "window_start_supply_usd": start,
        "net_flow": net_flow,
        "pct_change": _pct_change(start, end),
        "series": series,
    }
    return _defillama_ok(data)


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
