"""Config loaders.

STORY-001: minimal watchlist loader returning symbols + version hash.
STORY-006: adds `top: N` preset, `include`/`exclude` filters, CoinGecko
top-N resolution with a 24h disk cache fallback, and a Binance spot-market
filter so the resolved list only contains tradable pairs.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from caimts.common.watchlist_cache import WatchlistTopNCache
from caimts.mcp_servers.ta.coingecko import CoinGeckoClient

logger = logging.getLogger(__name__)

DEFAULT_WATCHLIST_PATH = Path("config/watchlist.yaml")
DEFAULT_QUOTE = "USDT"


class WatchlistFile(BaseModel):
    """Raw file-level schema — the shape users author in YAML."""

    model_config = ConfigDict(extra="forbid")

    version: str | None = None
    symbols: list[str] | None = None
    top: int | None = None
    include: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_shape(self) -> WatchlistFile:
        if self.symbols is None and self.top is None:
            raise ValueError("watchlist must define either `symbols` or `top`")
        if self.symbols is not None and self.top is not None:
            raise ValueError("watchlist cannot define both `symbols` and `top`")
        if self.symbols is not None and (self.include or self.exclude):
            raise ValueError(
                "`include`/`exclude` are only valid alongside `top`, not `symbols`"
            )
        if self.symbols is not None and len(self.symbols) == 0:
            raise ValueError("`symbols` cannot be an empty list")
        if self.top is not None and not (1 <= self.top <= 250):
            raise ValueError(f"`top` must be in 1..250 (got {self.top})")
        return self


class WatchlistConfig(BaseModel):
    """Resolved, ready-to-use watchlist."""

    model_config = ConfigDict(extra="forbid")

    symbols: list[str]
    version: str


def _hash_symbols(symbols: list[str]) -> str:
    normalized = "|".join(sorted(symbols))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _normalize_pair(s: str) -> str:
    return s.strip().upper()


def _filter_to_binance_markets(
    base_symbols: Iterable[str],
    exchange: Any,
    quote: str = DEFAULT_QUOTE,
) -> list[str]:
    """Keep base symbols that have an active Binance spot market vs `quote`.

    Returns trading-pair strings (`BASE/QUOTE`); preserves input order.
    """
    quote_upper = quote.upper()
    markets: dict[str, Any] = exchange.load_markets()
    supported: set[str] = set()
    for _, market in markets.items():
        if not isinstance(market, dict):
            continue
        if (
            market.get("quote") == quote_upper
            and market.get("active", True)
            and market.get("spot") is True
        ):
            base = market.get("base")
            if isinstance(base, str):
                supported.add(base.upper())

    pairs: list[str] = []
    for sym in base_symbols:
        upper = sym.strip().upper()
        if upper in supported:
            pairs.append(f"{upper}/{quote_upper}")
    return pairs


def _resolve_top_n_symbols(
    n: int,
    quote: str,
    coingecko: CoinGeckoClient,
    cache: WatchlistTopNCache,
    exchange: Any,
) -> list[str]:
    """Resolve top-N trading pairs with CoinGecko + cache fallback.

    Strategy: fresh CoinGecko call → filter to Binance markets → cache refresh.
    On CoinGecko failure, fall back to cache (fresh, then stale as last resort).
    Raises if neither fresh nor cached data is available.
    """
    fresh_bases = coingecko.list_top_n_by_market_cap(n)
    if fresh_bases is not None:
        resolved = _filter_to_binance_markets(fresh_bases, exchange, quote)
        if resolved:
            cache.put(n, quote, resolved)
            return resolved
        logger.warning(
            "coingecko returned top-%s but zero Binance %s markets matched; "
            "attempting cache fallback",
            n,
            quote,
        )

    cached = cache.get(n, quote)
    if cached is not None:
        logger.info(
            "using cached top-%s %s watchlist (fresh lookup unavailable)", n, quote
        )
        return cached

    stale = cache.get(n, quote, allow_stale=True)
    if stale is not None:
        logger.warning(
            "using STALE cached top-%s %s watchlist (fresh + fresh-cache unavailable)",
            n,
            quote,
        )
        return stale

    raise RuntimeError(
        f"unable to resolve top-{n} {quote} watchlist: "
        "coingecko unavailable and no cache present"
    )


def _default_exchange() -> Any:
    """Lazy ccxt.binance() instance for the watchlist market filter."""
    import ccxt

    return ccxt.binance({"enableRateLimit": False})


def load_watchlist(
    path: Path | str = DEFAULT_WATCHLIST_PATH,
    *,
    coingecko: CoinGeckoClient | None = None,
    cache: WatchlistTopNCache | None = None,
    exchange: Any | None = None,
    quote: str = DEFAULT_QUOTE,
) -> WatchlistConfig:
    """Load a watchlist YAML file.

    Backwards-compatible: Sprint 1's simple `symbols: [...]` form still loads.
    STORY-006 additionally supports `top: N` with optional `include` / `exclude`
    lists. `top` is resolved via CoinGecko top-by-marketcap, filtered to
    Binance active spot pairs for the configured quote (default USDT), and
    cached to `.cache/watchlist-top-n.json` with a 24h TTL for resilience.

    Returns a `WatchlistConfig` with a content-addressable `version` hash
    derived from the sorted resolved symbol list (per FR-005 — snapshot
    metadata can record which watchlist produced which scan).
    """
    p = Path(path)
    with p.open(encoding="utf-8") as f:
        raw: Any = yaml.safe_load(f)

    if not isinstance(raw, dict):
        raise ValueError(f"watchlist file {p} must be a YAML mapping")

    parsed = WatchlistFile.model_validate(raw)

    resolved: list[str]
    if parsed.symbols is not None:
        resolved = [_normalize_pair(s) for s in parsed.symbols if s.strip()]
    else:
        assert parsed.top is not None  # enforced by WatchlistFile validator
        cg = coingecko if coingecko is not None else CoinGeckoClient()
        cache_ = cache if cache is not None else WatchlistTopNCache()
        exch = exchange if exchange is not None else _default_exchange()

        base = _resolve_top_n_symbols(parsed.top, quote, cg, cache_, exch)
        include = [_normalize_pair(s) for s in parsed.include if s.strip()]
        exclude = {_normalize_pair(s) for s in parsed.exclude if s.strip()}

        seen: set[str] = set()
        combined: list[str] = []
        for sym in list(base) + include:
            if sym in exclude or sym in seen:
                continue
            seen.add(sym)
            combined.append(sym)
        resolved = combined

    if not resolved:
        raise ValueError(f"watchlist at {p} resolved to an empty symbol list")

    return WatchlistConfig(symbols=resolved, version=_hash_symbols(resolved))
