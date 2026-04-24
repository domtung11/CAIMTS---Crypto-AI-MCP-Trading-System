"""Pre-screen ranking logic (STORY-008).

Pure deterministic Python — no LLM — that scores every watchlist member
on four components and returns both the full scores dict (for
`Snapshot.prescreen_scores`) and the top-N candidates for deep-mode
LLM attention.

Components per sprint-plan AC:
  1. Price momentum — RSI distance-from-50 averaged across 4h + 1d.
  2. Volume spike — today's daily volume vs 30d mean.
  3. Funding-rate anomaly — z-score of latest funding vs 30d history.
  4. 24h% deviation — |percentage_24h| from ticker.

Composite = sum(weight_i * component_i), bounded [0.0, 1.0] because the
weights themselves sum to 1.0 (validated at config-load time).

The `PrescreenFetcher` Protocol is the only surface `rank()` touches
outside its config — unit tests implement it with fixture data;
production wires in `DefaultPrescreenFetcher` which reuses the existing
`BinanceClient` / `BinanceFuturesClient` from the TA and derivs MCP
servers (no new HTTP code).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean, pstdev
from typing import Protocol

import pandas as pd

from caimts.common.config import (
    AnalystConfig,
    PrescreenConfig,
    load_analyst_config,
)
from caimts.mcp_servers.derivs.client import (
    BadSymbolError as DerivsBadSymbolError,
)
from caimts.mcp_servers.derivs.client import (
    BinanceFuturesClient,
    NotSupportedError,
)
from caimts.mcp_servers.derivs.client import (
    ExchangeError as DerivsExchangeError,
)
from caimts.mcp_servers.derivs.client import (
    RateLimitedError as DerivsRateLimitedError,
)
from caimts.mcp_servers.ta import indicators as indicator_lib
from caimts.mcp_servers.ta.client import (
    BadSymbolError as TABadSymbolError,
)
from caimts.mcp_servers.ta.client import (
    BinanceClient,
)
from caimts.mcp_servers.ta.client import (
    ExchangeError as TAExchangeError,
)
from caimts.mcp_servers.ta.client import (
    RateLimitedError as TARateLimitedError,
)

_VOLUME_MIN_SAMPLES = 20  # minimum past-daily candles before volume component computes
_FUNDING_MIN_SAMPLES = 2  # need at least 2 for stdev


# --- exceptions -------------------------------------------------------------
#
# The fetcher protocol raises these typed errors so `rank()` never imports
# the ccxt-level exception classes directly. `DefaultPrescreenFetcher`
# translates TA/Derivs client exceptions into these on the way out.


class PrescreenFetchError(Exception):
    """Base class for recoverable fetcher errors."""


class PrescreenRateLimitedError(PrescreenFetchError):
    """The underlying client hit a local or upstream rate limit."""

    def __init__(self, source: str) -> None:
        self.source = source
        super().__init__(f"rate_limited:{source}")


class PrescreenBadSymbolError(PrescreenFetchError):
    """The upstream reported the symbol is unknown — short-circuit the asset."""


class PrescreenExchangeError(PrescreenFetchError):
    """Any other ccxt-level failure; carries the original exception class name."""

    def __init__(self, exc_class: str) -> None:
        self.exc_class = exc_class
        super().__init__(f"exchange_error:{exc_class}")


# --- data shapes ------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrescreenCandidate:
    """A single row in the ranked candidates list."""

    symbol: str
    score: float
    reason: str


@dataclass(frozen=True, slots=True)
class PrescreenResult:
    """Output of `rank()`.

    `scores` maps every watchlist member → composite score in [0.0, 1.0].
    `candidates` is the top-N slice, sorted by (-score, symbol).
    """

    scores: dict[str, float] = field(default_factory=dict)
    candidates: list[PrescreenCandidate] = field(default_factory=list)


# --- fetcher ----------------------------------------------------------------


class PrescreenFetcher(Protocol):
    """Pre-screen's only external dependency surface.

    Unit tests implement this with fixture data; production uses
    `DefaultPrescreenFetcher`. Implementations should raise the
    `Prescreen*` typed exceptions for fetch failures — `rank()` maps
    those to per-component degradation with explanatory flags.

    Returning `None` / empty list is reserved for "data legitimately
    unavailable for this asset" (e.g., new listing without futures) —
    it is NOT an error condition.
    """

    def fetch_rsi(self, symbol: str, timeframe: str) -> float | None: ...

    def fetch_daily_volume_history(self, symbol: str, days: int) -> list[float]: ...

    def fetch_ticker_pct_change_24h(self, symbol: str) -> float | None: ...

    def fetch_funding_history(self, symbol: str, samples: int) -> list[float]: ...


class DefaultPrescreenFetcher:
    """Production fetcher — wraps existing Binance spot + futures clients.

    No new HTTP code, no new rate-limit buckets. Callers may pass pre-built
    clients so a single scan can share rate-limit state across all symbols.
    """

    def __init__(
        self,
        *,
        ta_client: BinanceClient | None = None,
        futures_client: BinanceFuturesClient | None = None,
        rsi_ohlcv_limit: int = 100,
    ) -> None:
        self._ta = ta_client if ta_client is not None else BinanceClient()
        self._futures = (
            futures_client if futures_client is not None else BinanceFuturesClient()
        )
        self._rsi_ohlcv_limit = rsi_ohlcv_limit

    def fetch_rsi(self, symbol: str, timeframe: str) -> float | None:
        try:
            rows = self._ta.fetch_ohlcv(symbol, timeframe, limit=self._rsi_ohlcv_limit)
        except TARateLimitedError as exc:
            raise PrescreenRateLimitedError("ta") from exc
        except TABadSymbolError as exc:
            raise PrescreenBadSymbolError(str(exc)) from exc
        except TAExchangeError as exc:
            raise PrescreenExchangeError(type(exc).__name__) from exc

        if not rows:
            return None
        df = pd.DataFrame(rows)
        computed = indicator_lib.compute_many(df, ["rsi"])
        latest = computed.get("rsi", {}).get("latest")
        if isinstance(latest, (int, float)) and not math.isnan(float(latest)):
            return float(latest)
        return None

    def fetch_daily_volume_history(self, symbol: str, days: int) -> list[float]:
        # Need `days + 1` candles so the caller can split "today" from the
        # 30-sample baseline without another round trip.
        try:
            rows = self._ta.fetch_ohlcv(symbol, "1d", limit=days + 1)
        except TARateLimitedError as exc:
            raise PrescreenRateLimitedError("ta") from exc
        except TABadSymbolError as exc:
            raise PrescreenBadSymbolError(str(exc)) from exc
        except TAExchangeError as exc:
            raise PrescreenExchangeError(type(exc).__name__) from exc

        return [float(row["volume"]) for row in rows]

    def fetch_ticker_pct_change_24h(self, symbol: str) -> float | None:
        try:
            ticker = self._ta.fetch_ticker(symbol)
        except TARateLimitedError as exc:
            raise PrescreenRateLimitedError("ta") from exc
        except TABadSymbolError as exc:
            raise PrescreenBadSymbolError(str(exc)) from exc
        except TAExchangeError as exc:
            raise PrescreenExchangeError(type(exc).__name__) from exc

        pct = ticker.get("percentage_24h")
        return float(pct) if pct is not None else None

    def fetch_funding_history(self, symbol: str, samples: int) -> list[float]:
        # A symbol may have spot but no perpetual (new listing, delisted
        # futures, stablecoin pair, etc.). Treat "futures unknown" /
        # "not supported" as "no data" rather than a bad-symbol fatal —
        # other components can still score.
        try:
            rows = self._futures.fetch_funding_rate_history(symbol, samples)
        except DerivsRateLimitedError as exc:
            raise PrescreenRateLimitedError("derivs") from exc
        except (DerivsBadSymbolError, NotSupportedError):
            return []
        except DerivsExchangeError as exc:
            raise PrescreenExchangeError(type(exc).__name__) from exc

        return [
            float(row["funding_rate"])
            for row in rows
            if row.get("funding_rate") is not None
        ]


# --- scoring helpers --------------------------------------------------------


def _clamp_unit(x: float) -> float:
    return max(0.0, min(1.0, x))


def _score_momentum(
    fetcher: PrescreenFetcher,
    symbol: str,
    timeframes: list[str],
    flags: list[str],
) -> float:
    """Avg |rsi - 50| / 50 across timeframes. Any missing → component 0.0."""
    rsi_values: list[float] = []
    for tf in timeframes:
        try:
            rsi = fetcher.fetch_rsi(symbol, tf)
        except PrescreenRateLimitedError as exc:
            flags.append(f"momentum_rate_limited:{exc.source}")
            return 0.0
        except PrescreenExchangeError as exc:
            flags.append(f"momentum_exchange_error:{exc.exc_class}")
            return 0.0

        if rsi is None:
            flags.append(f"momentum_missing:{tf}")
            return 0.0
        rsi_values.append(rsi)

    distances = [abs(v - 50.0) / 50.0 for v in rsi_values]
    return _clamp_unit(sum(distances) / len(distances))


def _score_volume_spike(
    fetcher: PrescreenFetcher,
    symbol: str,
    days: int,
    spike_cap: float,
    flags: list[str],
) -> float:
    """(ratio - 1) / (cap - 1) where ratio = today / mean(past 30d)."""
    try:
        history = fetcher.fetch_daily_volume_history(symbol, days)
    except PrescreenRateLimitedError as exc:
        flags.append(f"volume_spike_rate_limited:{exc.source}")
        return 0.0
    except PrescreenExchangeError as exc:
        flags.append(f"volume_spike_exchange_error:{exc.exc_class}")
        return 0.0

    if not history:
        flags.append("volume_spike_missing")
        return 0.0

    today = history[-1]
    past = history[:-1]
    if len(past) < _VOLUME_MIN_SAMPLES:
        flags.append("volume_spike_insufficient_history")
        return 0.0

    baseline = mean(past)
    if baseline <= 0.0:
        flags.append("volume_spike_zero_baseline")
        return 0.0

    ratio = today / baseline
    raw = (ratio - 1.0) / (spike_cap - 1.0)
    return _clamp_unit(raw)


def _score_funding_anomaly(
    fetcher: PrescreenFetcher,
    symbol: str,
    samples: int,
    zscore_cap: float,
    flags: list[str],
) -> float:
    """|z| / cap where z is latest funding's z-score over 30d history."""
    try:
        history = fetcher.fetch_funding_history(symbol, samples)
    except PrescreenRateLimitedError as exc:
        flags.append(f"funding_rate_limited:{exc.source}")
        return 0.0
    except PrescreenExchangeError as exc:
        flags.append(f"funding_exchange_error:{exc.exc_class}")
        return 0.0

    if not history:
        flags.append("funding_missing:no_perpetual")
        return 0.0

    if len(history) < _FUNDING_MIN_SAMPLES:
        flags.append("funding_insufficient_history")
        return 0.0

    latest = history[-1]
    baseline = history[:-1] if len(history) > 1 else history
    mu = mean(baseline)
    # Population stdev of the baseline — for small n, pstdev is the
    # appropriate choice (we are not estimating a wider population).
    sigma = pstdev(baseline)
    if sigma == 0.0:
        flags.append("funding_insufficient_history")
        return 0.0

    z = (latest - mu) / sigma
    return _clamp_unit(abs(z) / zscore_cap)


def _score_pct_change_24h(
    fetcher: PrescreenFetcher,
    symbol: str,
    pct_cap: float,
    flags: list[str],
) -> float:
    """min(1.0, |pct_change_24h| / cap)."""
    try:
        pct = fetcher.fetch_ticker_pct_change_24h(symbol)
    except PrescreenRateLimitedError as exc:
        flags.append(f"pct_change_24h_rate_limited:{exc.source}")
        return 0.0
    except PrescreenExchangeError as exc:
        flags.append(f"pct_change_24h_exchange_error:{exc.exc_class}")
        return 0.0

    if pct is None:
        flags.append("pct_change_24h_missing")
        return 0.0

    return _clamp_unit(abs(pct) / pct_cap)


def _format_reason(
    momentum: float,
    volume: float,
    funding: float,
    pct_24h: float,
    flags: list[str],
) -> str:
    base = (
        f"mom={momentum:.2f} vol={volume:.2f} fund={funding:.2f} d24={pct_24h:.2f}"
    )
    if flags:
        return f"{base} [{' '.join(flags)}]"
    return base


def _score_symbol(
    symbol: str,
    fetcher: PrescreenFetcher,
    prescreen: PrescreenConfig,
) -> tuple[float, str]:
    """Compute composite score + reason for one symbol.

    Short-circuits to `(0.0, "... [bad_symbol]")` if any fetcher call
    raises `PrescreenBadSymbolError`. Otherwise every component degrades
    independently — no exception escapes.
    """
    flags: list[str] = []

    try:
        momentum = _score_momentum(
            fetcher, symbol, prescreen.timeframes.momentum_rsi, flags
        )
    except PrescreenBadSymbolError:
        return 0.0, _format_reason(0.0, 0.0, 0.0, 0.0, ["bad_symbol"])

    try:
        volume = _score_volume_spike(
            fetcher,
            symbol,
            prescreen.timeframes.volume_history_days,
            prescreen.thresholds.volume_spike_cap,
            flags,
        )
    except PrescreenBadSymbolError:
        return 0.0, _format_reason(0.0, 0.0, 0.0, 0.0, ["bad_symbol"])

    try:
        pct_24h = _score_pct_change_24h(
            fetcher, symbol, prescreen.thresholds.pct_change_24h_cap, flags
        )
    except PrescreenBadSymbolError:
        return 0.0, _format_reason(0.0, 0.0, 0.0, 0.0, ["bad_symbol"])

    # Funding fetcher internally swallows BadSymbol/NotSupported for the
    # no-perpetual case, so we only guard rate_limit / exchange errors here.
    funding = _score_funding_anomaly(
        fetcher,
        symbol,
        prescreen.timeframes.funding_history_samples,
        prescreen.thresholds.funding_zscore_cap,
        flags,
    )

    weights = prescreen.weights
    composite = (
        weights.momentum * momentum
        + weights.volume_spike * volume
        + weights.funding_anomaly * funding
        + weights.pct_change_24h * pct_24h
    )
    composite = round(_clamp_unit(composite), 4)

    return composite, _format_reason(momentum, volume, funding, pct_24h, flags)


# --- public entry point -----------------------------------------------------


def rank(
    watchlist: list[str],
    top_n: int | None = None,
    *,
    fetcher: PrescreenFetcher | None = None,
    config: AnalystConfig | None = None,
) -> PrescreenResult:
    """Score every watchlist member and return the top-N candidates.

    Args:
        watchlist: List of trading-pair strings (e.g., ``["BTC/USDT", ...]``).
            Duplicates are deduped preserving first-seen order before any
            fetcher calls are made.
        top_n: How many candidates to return. ``None`` → use
            ``config.prescreen.top_n``. ``0`` → empty candidates list
            (scores still populated). Values larger than the deduped
            watchlist size return the full ranked list with no padding.
        fetcher: Data-fetch implementation. ``None`` → constructs a
            ``DefaultPrescreenFetcher``. Tests should pass fixture fetchers.
        config: Analyst config. ``None`` → loads ``config/analyst.yaml``.

    Returns:
        PrescreenResult with ``scores`` populated for every deduped
        watchlist member and ``candidates`` holding the top-N, sorted
        ``(-score, symbol)`` for deterministic ordering.

    Raises:
        ValueError: if ``top_n`` is negative.
    """
    if top_n is not None and top_n < 0:
        raise ValueError(f"top_n must be >= 0, got {top_n}")

    if fetcher is None:
        fetcher = DefaultPrescreenFetcher()
    if config is None:
        config = load_analyst_config()

    # Dedupe preserving order.
    seen: set[str] = set()
    deduped: list[str] = []
    for sym in watchlist:
        if sym not in seen:
            seen.add(sym)
            deduped.append(sym)

    effective_top_n = top_n if top_n is not None else config.prescreen.top_n

    scores: dict[str, float] = {}
    rows: list[PrescreenCandidate] = []
    for symbol in deduped:
        score, reason = _score_symbol(symbol, fetcher, config.prescreen)
        scores[symbol] = score
        rows.append(PrescreenCandidate(symbol=symbol, score=score, reason=reason))

    ordered = sorted(rows, key=lambda r: (-r.score, r.symbol))
    candidates = ordered[:effective_top_n]

    return PrescreenResult(scores=scores, candidates=candidates)
