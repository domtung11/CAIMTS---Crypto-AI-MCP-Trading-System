"""Derivatives MCP server (stdio).

Exposes:
- `get_funding_rate(symbol, history_limit)`
- `get_open_interest(symbol, timeframe, limit)`
- `get_long_short_ratio(symbol, timeframe, limit)`
- `get_liquidations(symbol, window)`

All tools return a JSON envelope:
- success: `{"status": "ok", "data": ...}`
- rate limit: `{"status": "rate_limited", "retry_after": 1.0}`
- error: `{"status": "error", "reason": "<code>"}`
- not supported (liquidations only on Binance free tier):
  `{"status": "ok", "data": null, "reason": "<code>"}` so the analyst
  treats it as a data gap rather than a hard failure.

Accepts spot-style symbols (`BTC/USDT`) — ccxt resolves to the
matching USDT-margined perpetual via `defaultType=future`.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

import caimts.common.env  # noqa: F401 — side effect: load .env into os.environ
from caimts.common.progress import emit
from caimts.mcp_servers.derivs.client import (
    BadSymbolError,
    BinanceFuturesClient,
    ExchangeError,
    NotSupportedError,
    RateLimitedError,
)

mcp = FastMCP("caimts-derivs")

_client: BinanceFuturesClient | None = None


def _get_client() -> BinanceFuturesClient:
    global _client
    if _client is None:
        _client = BinanceFuturesClient()
    return _client


def _ok(data: Any, **extra: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data, **extra}


def _rate_limited(retry_after: float = 1.0) -> dict[str, Any]:
    return {"status": "rate_limited", "retry_after": retry_after}


def _error(reason: str) -> dict[str, Any]:
    return {"status": "error", "reason": reason}


def _handle_value_error(exc: ValueError) -> dict[str, Any]:
    message = str(exc)
    if "unsupported timeframe" in message:
        return _error("unknown_timeframe")
    if "limit must be" in message or "history_limit must be" in message:
        return _error("invalid_limit")
    return _error("invalid_argument")


@mcp.tool()
def get_funding_rate(symbol: str, history_limit: int = 30) -> dict[str, Any]:
    """Return recent funding rate history for `symbol`.

    Each row: {symbol, timestamp_ms, funding_rate, mark_price}.
    `history_limit` defaults to 30, max 500.
    """
    emit("derivs", f"get_funding_rate {symbol} history_limit={history_limit}")
    try:
        rows = _get_client().fetch_funding_rate_history(symbol, history_limit)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError as exc:
        return _handle_value_error(exc)
    except ExchangeError as exc:
        return _error(str(exc))
    return _ok(rows)


@mcp.tool()
def get_open_interest(
    symbol: str, timeframe: str = "1h", limit: int = 30
) -> dict[str, Any]:
    """Return open-interest history for `symbol` at `timeframe`.

    Supported timeframes: 5m, 15m, 30m, 1h, 2h, 4h, 6h, 12h, 1d.
    Each row: {symbol, timestamp_ms, open_interest_amount, open_interest_value}.
    """
    emit("derivs", f"get_open_interest {symbol} {timeframe} limit={limit}")
    try:
        rows = _get_client().fetch_open_interest_history(symbol, timeframe, limit)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError as exc:
        return _handle_value_error(exc)
    except ExchangeError as exc:
        return _error(str(exc))
    return _ok(rows)


@mcp.tool()
def get_long_short_ratio(
    symbol: str, timeframe: str = "1h", limit: int = 30
) -> dict[str, Any]:
    """Return top-trader long/short account-ratio history for `symbol`.

    Values >1 indicate net long skew; values <1 indicate net short.
    Same timeframe set as open interest. Each row:
    {symbol, timestamp_ms, long_short_ratio}.
    """
    emit("derivs", f"get_long_short_ratio {symbol} {timeframe} limit={limit}")
    try:
        rows = _get_client().fetch_long_short_ratio_history(symbol, timeframe, limit)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError as exc:
        return _handle_value_error(exc)
    except ExchangeError as exc:
        return _error(str(exc))
    return _ok(rows)


@mcp.tool()
def get_liquidations(symbol: str, window: str = "1h") -> dict[str, Any]:
    """Return recent liquidation summary for `symbol`.

    Binance's public REST does not expose historical liquidations without
    an authenticated (signed) request. Until STORY-004 is extended with a
    signed client, this tool returns a structured null-with-reason payload
    so the analyst can record an explicit data gap rather than a failure.

    `window` is accepted for forward-compat but currently ignored.
    """
    emit("derivs", f"get_liquidations {symbol} window={window}")
    try:
        _get_client().fetch_liquidations(symbol)
    except NotSupportedError as exc:
        return _ok(None, reason=str(exc))
    # Guard: if a future auth-enabled client succeeds, wrap in _ok.
    return _ok([])


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
