"""On-chain MCP server (stdio).

Exposes:
- `get_exchange_flows(symbol, window_days)`
- `get_whale_activity(symbol, threshold_usd, window_days)`
- `get_network_metrics(symbol, window_days)`

Envelope on success:  `{"status": "ok", "data": ..., "provider": "santiment"}`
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
from caimts.mcp_servers.onchain.provider import OnChainProvider, OnChainResult
from caimts.mcp_servers.onchain.santiment import SantimentAuthError, SantimentProvider

mcp = FastMCP("caimts-onchain")

_provider: OnChainProvider | None = None


def _get_provider() -> OnChainProvider:
    global _provider
    if _provider is None:
        # Defer auth failure until the first tool call so the server can
        # still start; the tool then returns a structured auth_error miss.
        _provider = SantimentProvider()
    return _provider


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


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
