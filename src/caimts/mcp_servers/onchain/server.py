"""On-chain MCP server (stdio).

Exposes a combined toolset from two data sources:

Santiment (authenticated, STORY-003):
- `get_exchange_flows(symbol, window_days)`
- `get_whale_activity(symbol, threshold_usd, window_days)`
- `get_network_metrics(symbol, window_days)`

DeFiLlama (keyless, STORY-003b):
- `get_chain_tvl(symbol, window_days)`
- `get_dex_volume(symbol, window_days)`
- `get_stablecoin_supply(symbol, window_days)`

Envelope on success:  `{"status": "ok", "data": ..., "provider": "<name>"}`
Envelope on miss:     `{"status": "ok", "data": null, "reason": "<code>", "provider": "<name>"}`
Envelope on bucket:   `{"status": "rate_limited", "retry_after": 1.0}`
Envelope on bad arg:  `{"status": "error", "reason": "<code>"}`

Misses are returned as `status: "ok"` with null data + a reason so the
analyst treats them as an explicit data gap (per FR-002) rather than a
transport failure — coverage holes and plan-tier gates are first-class
information, not errors.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from caimts.common.progress import emit
from caimts.mcp_servers.onchain.defillama import (
    DeFiLlamaClient,
    DeFiLlamaHTTPError,
    DeFiLlamaRateLimitedError,
)
from caimts.mcp_servers.onchain.provider import OnChainProvider, OnChainResult
from caimts.mcp_servers.onchain.santiment import SantimentAuthError, SantimentProvider

mcp = FastMCP("caimts-onchain")

_provider: OnChainProvider | None = None
_defillama_client: DeFiLlamaClient | None = None


# ---------- shared helpers -------------------------------------------------


def _get_provider() -> OnChainProvider:
    global _provider
    if _provider is None:
        # Defer auth failure until the first tool call so the server can
        # still start; the tool then returns a structured auth_error miss.
        _provider = SantimentProvider()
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


def _try_get_provider() -> OnChainProvider | dict[str, Any]:
    try:
        return _get_provider()
    except SantimentAuthError:
        return {
            "status": "ok",
            "data": None,
            "reason": "auth_error",
            "provider": "santiment",
        }


def _pct_change(start: float | None, end: float | None) -> float | None:
    if start is None or end is None or start == 0:
        return None
    return (end - start) / start * 100


# ---------- Santiment-backed tools (STORY-003) -----------------------------


@mcp.tool()
def get_exchange_flows(symbol: str, window_days: int = 1) -> dict[str, Any]:
    """Return exchange inflow/outflow totals for `symbol` over `window_days`.

    Returns null-with-reason on the Santiment free tier (`requires_pro_plan`)
    since historical exchange flows are a gated metric.
    """
    emit("onchain", f"get_exchange_flows {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")
    provider = _try_get_provider()
    if isinstance(provider, dict):
        return provider
    return _envelope(provider.get_exchange_flows(symbol, window_days))


@mcp.tool()
def get_whale_activity(
    symbol: str, threshold_usd: int = 100_000, window_days: int = 1
) -> dict[str, Any]:
    """Return whale transaction count for `symbol` at/above `threshold_usd`.

    Supported thresholds map to Santiment tiers: 100k and 1M. Returns
    null-with-reason on free tier (`requires_pro_plan`).
    """
    emit(
        "onchain",
        f"get_whale_activity {symbol} threshold_usd={threshold_usd} window_days={window_days}",
    )
    if window_days < 1:
        return _invalid("invalid_window")
    if threshold_usd < 100_000:
        return _invalid("threshold_too_low")
    provider = _try_get_provider()
    if isinstance(provider, dict):
        return provider
    return _envelope(
        provider.get_whale_activity(symbol, threshold_usd, window_days)
    )


@mcp.tool()
def get_network_metrics(symbol: str, window_days: int = 1) -> dict[str, Any]:
    """Return network activity metrics (active addresses) for `symbol`.

    Works on the Santiment free tier via `daily_active_addresses`.
    """
    emit("onchain", f"get_network_metrics {symbol} window_days={window_days}")
    if window_days < 1:
        return _invalid("invalid_window")
    provider = _try_get_provider()
    if isinstance(provider, dict):
        return provider
    return _envelope(provider.get_network_metrics(symbol, window_days))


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
