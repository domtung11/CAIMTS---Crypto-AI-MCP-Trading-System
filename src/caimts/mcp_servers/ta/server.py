"""TA/Price MCP server (stdio).

Exposes:
- `get_ohlcv(symbol, timeframe, limit)`
- `get_indicators(symbol, timeframe, indicators, limit)`
- `get_market_summary(symbol)`
- `get_orderbook_depth(symbol, depth)`

All tools return a JSON envelope:
- success: `{"status": "ok", "data": ...}`
- rate limit: `{"status": "rate_limited", "retry_after": 1.0}`
- error: `{"status": "error", "reason": "<code>"}`

`get_market_summary` is special: CoinGecko rate-limits/misses set
`market_cap: null` with `market_cap_reason` but never fail the tool —
Binance-sourced fields are the authoritative portion.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from mcp.server.fastmcp import FastMCP

import caimts.common.env  # noqa: F401 — side effect: load .env into os.environ
from caimts.common.progress import emit
from caimts.mcp_servers.ta import indicators as indicator_lib
from caimts.mcp_servers.ta.client import (
    BadSymbolError,
    BinanceClient,
    ExchangeError,
    RateLimitedError,
)
from caimts.mcp_servers.ta.coingecko import CoinGeckoClient

mcp = FastMCP("caimts-ta")

_binance_client: BinanceClient | None = None
_coingecko_client: CoinGeckoClient | None = None


def _get_binance() -> BinanceClient:
    global _binance_client
    if _binance_client is None:
        _binance_client = BinanceClient()
    return _binance_client


def _get_coingecko() -> CoinGeckoClient:
    global _coingecko_client
    if _coingecko_client is None:
        _coingecko_client = CoinGeckoClient()
    return _coingecko_client


def _ok(data: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data}


def _rate_limited(retry_after: float = 1.0) -> dict[str, Any]:
    return {"status": "rate_limited", "retry_after": retry_after}


def _error(reason: str) -> dict[str, Any]:
    return {"status": "error", "reason": reason}


@mcp.tool()
def get_ohlcv(symbol: str, timeframe: str, limit: int = 200) -> dict[str, Any]:
    """Fetch OHLCV candles for `symbol` at `timeframe`.

    Returns rows keyed as `{timestamp_ms, open, high, low, close, volume}`.
    Supported timeframes: 4h, 1d, 1w. Limit 1..1000.
    """
    emit("ta", f"get_ohlcv {symbol} {timeframe} limit={limit}")
    try:
        rows = _get_binance().fetch_ohlcv(symbol, timeframe, limit)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError as exc:
        message = str(exc)
        if "unsupported timeframe" in message:
            return _error("unknown_timeframe")
        if "limit must be" in message:
            return _error("invalid_limit")
        return _error("invalid_argument")
    except ExchangeError as exc:
        return _error(str(exc))
    return _ok(rows)


@mcp.tool()
def get_indicators(
    symbol: str,
    timeframe: str,
    indicators: list[str],
    limit: int = 200,
) -> dict[str, Any]:
    """Compute pandas-ta indicators on OHLCV for `symbol`.

    Supported indicator names: rsi, macd, ema20, ema50, sma50, sma200,
    bbands, atr. Each returns `{latest, series}`; macd/bbands expand
    into their components (macd/signal/hist, lower/middle/upper).
    """
    unknown = [n for n in indicators if n not in indicator_lib.SUPPORTED_INDICATORS]
    if unknown:
        return _error(f"unknown_indicator:{unknown[0]}")

    emit("ta", f"get_indicators {symbol} {timeframe} {indicators}")
    try:
        rows = _get_binance().fetch_ohlcv(symbol, timeframe, limit)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError as exc:
        message = str(exc)
        if "unsupported timeframe" in message:
            return _error("unknown_timeframe")
        if "limit must be" in message:
            return _error("invalid_limit")
        return _error("invalid_argument")
    except ExchangeError as exc:
        return _error(str(exc))

    df = pd.DataFrame(rows)
    computed = indicator_lib.compute_many(df, indicators)
    return _ok(computed)


@mcp.tool()
def get_market_summary(symbol: str) -> dict[str, Any]:
    """Return spot price, 24h change, volumes, and market cap for `symbol`.

    Market cap is looked up via CoinGecko; if unavailable (unknown symbol,
    ambiguous match, rate-limited), `market_cap` is null with a non-null
    `market_cap_reason`. Binance-sourced fields always populate on success.
    """
    emit("ta", f"get_market_summary {symbol}")
    try:
        ticker = _get_binance().fetch_ticker(symbol)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ExchangeError as exc:
        return _error(str(exc))

    base_symbol = symbol.split("/")[0] if "/" in symbol else symbol
    cap_result = _get_coingecko().get_market_cap(base_symbol)

    summary = {
        "symbol": symbol,
        **ticker,
        "market_cap": cap_result.value,
        "market_cap_reason": cap_result.reason,
    }
    return _ok(summary)


@mcp.tool()
def get_orderbook_depth(symbol: str, depth: int = 20) -> dict[str, Any]:
    """Return the current top-of-book snapshot for `symbol`."""
    emit("ta", f"get_orderbook_depth {symbol} depth={depth}")
    try:
        snapshot = _get_binance().fetch_order_book(symbol, depth)
    except RateLimitedError:
        return _rate_limited()
    except BadSymbolError:
        return _error("BadSymbol")
    except ValueError:
        return _error("invalid_depth")
    except ExchangeError as exc:
        return _error(str(exc))
    return _ok(snapshot)


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
