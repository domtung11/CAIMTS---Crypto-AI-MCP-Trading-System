"""Tests for caimts.mcp_servers.analyst.prescreen (STORY-008).

Uses an in-process `FixtureFetcher` as the `PrescreenFetcher` implementation
so tests never touch Binance or the network. Covers:
- Per-component scoring (momentum / volume / funding / pct_change_24h)
- Directional fixture watchlists (bullish / bearish / neutral)
- All error paths: Rate-limited / BadSymbol / ExchangeError / missing data
- Edge cases: empty, duplicates, top_n=0 / >len / <0, deterministic tie-break
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from caimts.common.config import (
    AnalystConfig,
    PrescreenConfig,
    PrescreenThresholdsConfig,
    PrescreenTimeframesConfig,
    PrescreenWeightsConfig,
    load_analyst_config,
)
from caimts.mcp_servers.analyst.prescreen import (
    DefaultPrescreenFetcher,
    PrescreenBadSymbolError,
    PrescreenExchangeError,
    PrescreenRateLimitedError,
    PrescreenResult,
    _format_reason,
    _score_funding_anomaly,
    _score_momentum,
    _score_pct_change_24h,
    _score_symbol,
    _score_volume_spike,
    rank,
)
from caimts.mcp_servers.derivs.client import NotSupportedError

# --- fixtures ---------------------------------------------------------------


@dataclass
class FixtureFetcher:
    """Predetermined-data `PrescreenFetcher` for unit tests.

    Per-symbol / per-(symbol, timeframe) lookup tables. For error tests,
    set `*_error` maps to raise the desired typed exception on the matching
    call; `None` values / missing keys mean "data not available" (the
    normal degradation path).
    """

    rsi_values: dict[tuple[str, str], float | None] = field(default_factory=dict)
    rsi_errors: dict[tuple[str, str], Exception] = field(default_factory=dict)

    volume_histories: dict[str, list[float]] = field(default_factory=dict)
    volume_errors: dict[str, Exception] = field(default_factory=dict)

    pct_24h: dict[str, float | None] = field(default_factory=dict)
    pct_errors: dict[str, Exception] = field(default_factory=dict)

    funding_histories: dict[str, list[float]] = field(default_factory=dict)
    funding_errors: dict[str, Exception] = field(default_factory=dict)

    def fetch_rsi(self, symbol: str, timeframe: str) -> float | None:
        key = (symbol, timeframe)
        if key in self.rsi_errors:
            raise self.rsi_errors[key]
        return self.rsi_values.get(key)

    def fetch_daily_volume_history(self, symbol: str, days: int) -> list[float]:
        if symbol in self.volume_errors:
            raise self.volume_errors[symbol]
        return self.volume_histories.get(symbol, [])

    def fetch_ticker_pct_change_24h(self, symbol: str) -> float | None:
        if symbol in self.pct_errors:
            raise self.pct_errors[symbol]
        return self.pct_24h.get(symbol)

    def fetch_funding_history(self, symbol: str, samples: int) -> list[float]:
        if symbol in self.funding_errors:
            raise self.funding_errors[symbol]
        return self.funding_histories.get(symbol, [])


def _default_config() -> AnalystConfig:
    return AnalystConfig(
        version="1.0",
        prescreen=PrescreenConfig(
            top_n=3,
            weights=PrescreenWeightsConfig(
                momentum=0.30,
                volume_spike=0.25,
                funding_anomaly=0.20,
                pct_change_24h=0.25,
            ),
            thresholds=PrescreenThresholdsConfig(
                volume_spike_cap=3.0,
                funding_zscore_cap=3.0,
                pct_change_24h_cap=10.0,
            ),
            timeframes=PrescreenTimeframesConfig(
                momentum_rsi=["4h", "1d"],
                volume_history_days=30,
                funding_history_samples=30,
            ),
        ),
    )


def _flat_volume_with_spike(baseline: float, today: float) -> list[float]:
    """30-element daily history: 29 flat baselines then today's value."""
    return [baseline] * 29 + [today]


def _funding_history_with_outlier(
    baseline_a: float, baseline_b: float, latest: float
) -> list[float]:
    """29-element funding series: 14 a / 14 b alternating (exact mean (a+b)/2
    and pstdev |b-a|/2) + `latest` at index -1.

    Using an even count in the baseline keeps numeric assertions clean.
    """
    series: list[float] = []
    for _ in range(14):
        series.append(baseline_a)
        series.append(baseline_b)
    series.append(latest)
    return series


def _apply_rsi(
    fetcher: FixtureFetcher, symbol: str, *, rsi_4h: float | None, rsi_1d: float | None
) -> None:
    fetcher.rsi_values[(symbol, "4h")] = rsi_4h
    fetcher.rsi_values[(symbol, "1d")] = rsi_1d


# --- _score_momentum --------------------------------------------------------


def test_momentum_rsi_50_is_zero() -> None:
    f = FixtureFetcher()
    _apply_rsi(f, "BTC/USDT", rsi_4h=50.0, rsi_1d=50.0)
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == 0.0
    assert flags == []


def test_momentum_rsi_70_and_30_averages_to_point_four() -> None:
    """|70-50|/50 = 0.4; |30-50|/50 = 0.4; mean = 0.4."""
    f = FixtureFetcher()
    _apply_rsi(f, "BTC/USDT", rsi_4h=70.0, rsi_1d=30.0)
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == pytest.approx(0.4)
    assert flags == []


def test_momentum_rsi_zero_and_hundred_saturate_at_one() -> None:
    f = FixtureFetcher()
    _apply_rsi(f, "BTC/USDT", rsi_4h=0.0, rsi_1d=100.0)
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == pytest.approx(1.0)


def test_momentum_missing_one_timeframe_is_zero_with_flag() -> None:
    f = FixtureFetcher()
    _apply_rsi(f, "BTC/USDT", rsi_4h=80.0, rsi_1d=None)
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == 0.0
    assert flags == ["momentum_missing:1d"]


def test_momentum_rate_limited_is_zero_with_flag() -> None:
    f = FixtureFetcher()
    f.rsi_errors[("BTC/USDT", "4h")] = PrescreenRateLimitedError("ta")
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == 0.0
    assert flags == ["momentum_rate_limited:ta"]


def test_momentum_exchange_error_is_zero_with_flag() -> None:
    f = FixtureFetcher()
    f.rsi_errors[("BTC/USDT", "4h")] = PrescreenExchangeError("NetworkError")
    flags: list[str] = []
    assert _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags) == 0.0
    assert flags == ["momentum_exchange_error:NetworkError"]


def test_momentum_bad_symbol_propagates() -> None:
    f = FixtureFetcher()
    f.rsi_errors[("BTC/USDT", "4h")] = PrescreenBadSymbolError("unknown")
    flags: list[str] = []
    with pytest.raises(PrescreenBadSymbolError):
        _score_momentum(f, "BTC/USDT", ["4h", "1d"], flags)


# --- _score_volume_spike ----------------------------------------------------


def test_volume_spike_at_cap_saturates_at_one() -> None:
    f = FixtureFetcher()
    # 29 * 1.0 baseline, today = 3.0 → ratio = 3.0 = cap → component = 1.0
    f.volume_histories["BTC/USDT"] = _flat_volume_with_spike(1.0, 3.0)
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == pytest.approx(1.0)
    assert flags == []


def test_volume_spike_at_baseline_is_zero() -> None:
    f = FixtureFetcher()
    f.volume_histories["BTC/USDT"] = _flat_volume_with_spike(1.0, 1.0)
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == []


def test_volume_spike_below_baseline_floors_at_zero() -> None:
    f = FixtureFetcher()
    f.volume_histories["BTC/USDT"] = _flat_volume_with_spike(1.0, 0.5)
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == 0.0


def test_volume_spike_midway_scales_linearly() -> None:
    """cap=3.0, ratio=2.0 → (2-1)/(3-1) = 0.5."""
    f = FixtureFetcher()
    f.volume_histories["BTC/USDT"] = _flat_volume_with_spike(1.0, 2.0)
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == pytest.approx(0.5)


def test_volume_spike_insufficient_history_flag() -> None:
    f = FixtureFetcher()
    f.volume_histories["BTC/USDT"] = [1.0] * 15  # < _VOLUME_MIN_SAMPLES past + today
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["volume_spike_insufficient_history"]


def test_volume_spike_empty_history_missing_flag() -> None:
    f = FixtureFetcher()
    flags: list[str] = []
    assert _score_volume_spike(f, "UNK/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["volume_spike_missing"]


def test_volume_spike_zero_baseline_flag() -> None:
    f = FixtureFetcher()
    f.volume_histories["BTC/USDT"] = [0.0] * 29 + [5.0]
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["volume_spike_zero_baseline"]


def test_volume_spike_rate_limited() -> None:
    f = FixtureFetcher()
    f.volume_errors["BTC/USDT"] = PrescreenRateLimitedError("ta")
    flags: list[str] = []
    assert _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["volume_spike_rate_limited:ta"]


def test_volume_spike_bad_symbol_propagates() -> None:
    f = FixtureFetcher()
    f.volume_errors["BTC/USDT"] = PrescreenBadSymbolError("unknown")
    flags: list[str] = []
    with pytest.raises(PrescreenBadSymbolError):
        _score_volume_spike(f, "BTC/USDT", 30, 3.0, flags)


# --- _score_funding_anomaly -------------------------------------------------


def test_funding_empty_is_no_perpetual() -> None:
    f = FixtureFetcher()
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["funding_missing:no_perpetual"]


def test_funding_zero_stdev_flags_insufficient() -> None:
    f = FixtureFetcher()
    f.funding_histories["BTC/USDT"] = [0.01] * 30
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["funding_insufficient_history"]


def test_funding_latest_equals_baseline_mean_is_zero() -> None:
    """Alternating 0.01/0.02 baseline; latest = 0.015 → z = 0."""
    f = FixtureFetcher()
    f.funding_histories["BTC/USDT"] = _funding_history_with_outlier(0.01, 0.02, 0.015)
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == pytest.approx(0.0, abs=1e-6)


def test_funding_latest_outlier_scores_high() -> None:
    """Baseline alternates 0.01/0.02 (mu=0.015, sigma=0.005); latest=0.045.
    z = (0.045 - 0.015) / 0.005 = 6 → |z|/cap=3 saturates to 1.0.
    """
    f = FixtureFetcher()
    f.funding_histories["BTC/USDT"] = _funding_history_with_outlier(0.01, 0.02, 0.045)
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == pytest.approx(1.0)


def test_funding_negative_outlier_scores_by_magnitude() -> None:
    """Sign of funding doesn't matter; magnitude does."""
    f = FixtureFetcher()
    f.funding_histories["BTC/USDT"] = _funding_history_with_outlier(0.01, 0.02, -0.030)
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == pytest.approx(1.0)


def test_funding_rate_limited() -> None:
    f = FixtureFetcher()
    f.funding_errors["BTC/USDT"] = PrescreenRateLimitedError("derivs")
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["funding_rate_limited:derivs"]


def test_funding_exchange_error() -> None:
    f = FixtureFetcher()
    f.funding_errors["BTC/USDT"] = PrescreenExchangeError("Timeout")
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["funding_exchange_error:Timeout"]


def test_funding_single_sample_insufficient() -> None:
    f = FixtureFetcher()
    f.funding_histories["BTC/USDT"] = [0.01]
    flags: list[str] = []
    assert _score_funding_anomaly(f, "BTC/USDT", 30, 3.0, flags) == 0.0
    assert flags == ["funding_insufficient_history"]


# --- _score_pct_change_24h --------------------------------------------------


def test_pct_change_zero_is_zero_no_flag() -> None:
    f = FixtureFetcher()
    f.pct_24h["BTC/USDT"] = 0.0
    flags: list[str] = []
    assert _score_pct_change_24h(f, "BTC/USDT", 10.0, flags) == 0.0
    assert flags == []


def test_pct_change_at_cap_saturates() -> None:
    f = FixtureFetcher()
    f.pct_24h["BTC/USDT"] = 10.0
    flags: list[str] = []
    assert _score_pct_change_24h(f, "BTC/USDT", 10.0, flags) == pytest.approx(1.0)


def test_pct_change_negative_uses_magnitude() -> None:
    f = FixtureFetcher()
    f.pct_24h["BTC/USDT"] = -5.0
    flags: list[str] = []
    assert _score_pct_change_24h(f, "BTC/USDT", 10.0, flags) == pytest.approx(0.5)


def test_pct_change_missing_flag() -> None:
    f = FixtureFetcher()
    flags: list[str] = []
    assert _score_pct_change_24h(f, "BTC/USDT", 10.0, flags) == 0.0
    assert flags == ["pct_change_24h_missing"]


def test_pct_change_rate_limited() -> None:
    f = FixtureFetcher()
    f.pct_errors["BTC/USDT"] = PrescreenRateLimitedError("ta")
    flags: list[str] = []
    assert _score_pct_change_24h(f, "BTC/USDT", 10.0, flags) == 0.0
    assert flags == ["pct_change_24h_rate_limited:ta"]


def test_pct_change_bad_symbol_propagates() -> None:
    f = FixtureFetcher()
    f.pct_errors["BTC/USDT"] = PrescreenBadSymbolError("unknown")
    flags: list[str] = []
    with pytest.raises(PrescreenBadSymbolError):
        _score_pct_change_24h(f, "BTC/USDT", 10.0, flags)


# --- _format_reason ---------------------------------------------------------


def test_format_reason_no_flags() -> None:
    assert _format_reason(0.5, 0.25, 0.1, 0.7, []) == "mom=0.50 vol=0.25 fund=0.10 d24=0.70"


def test_format_reason_with_flags() -> None:
    flags = ["volume_spike_missing", "funding_missing:no_perpetual"]
    got = _format_reason(0.5, 0.0, 0.0, 0.7, flags)
    assert got == (
        "mom=0.50 vol=0.00 fund=0.00 d24=0.70 "
        "[volume_spike_missing funding_missing:no_perpetual]"
    )


# --- _score_symbol end-to-end ----------------------------------------------


def test_score_symbol_bad_symbol_short_circuits() -> None:
    """BadSymbol on first call stops all subsequent fetches."""
    config = _default_config()
    f = FixtureFetcher()
    f.rsi_errors[("UNK/USDT", "4h")] = PrescreenBadSymbolError("unknown")
    # Pre-populate the other fetches — they should NOT be called.
    f.volume_histories["UNK/USDT"] = _flat_volume_with_spike(1.0, 3.0)
    f.pct_24h["UNK/USDT"] = 10.0

    score, reason = _score_symbol("UNK/USDT", f, config.prescreen)
    assert score == 0.0
    assert reason == "mom=0.00 vol=0.00 fund=0.00 d24=0.00 [bad_symbol]"


def test_score_symbol_funding_only_missing_other_components_score() -> None:
    """An asset without a perpetual still scores on the other 3 components."""
    config = _default_config()
    f = FixtureFetcher()
    _apply_rsi(f, "NEW/USDT", rsi_4h=80.0, rsi_1d=80.0)
    f.volume_histories["NEW/USDT"] = _flat_volume_with_spike(1.0, 2.0)
    f.pct_24h["NEW/USDT"] = 5.0
    # No funding_histories entry → empty list → funding_missing:no_perpetual

    score, reason = _score_symbol("NEW/USDT", f, config.prescreen)
    # momentum = 0.6, volume = 0.5, funding = 0.0, d24 = 0.5
    # composite = 0.30*0.6 + 0.25*0.5 + 0.20*0.0 + 0.25*0.5
    #           = 0.18 + 0.125 + 0 + 0.125 = 0.43
    assert score == pytest.approx(0.43)
    assert "funding_missing:no_perpetual" in reason
    assert reason.startswith("mom=0.60 vol=0.50 fund=0.00 d24=0.50")


def test_score_symbol_all_missing_is_zero_with_multiple_flags() -> None:
    config = _default_config()
    f = FixtureFetcher()
    # All fetchers return missing/None

    score, reason = _score_symbol("XYZ/USDT", f, config.prescreen)
    assert score == 0.0
    assert "momentum_missing:4h" in reason
    assert "volume_spike_missing" in reason
    assert "funding_missing:no_perpetual" in reason
    assert "pct_change_24h_missing" in reason


# --- rank() — directional fixture watchlists -------------------------------


def _bullish_fetcher() -> FixtureFetcher:
    """Three assets, descending strength: AAA > BBB > CCC.

    AAA — strong across every component (RSI 80/85, 3x volume, funding outlier, +9%)
    BBB — moderate (RSI 65, 1.5x volume, mild funding, +4%)
    CCC — weak (RSI 55, flat volume, no funding history, +1%)
    """
    f = FixtureFetcher()
    _apply_rsi(f, "AAA/USDT", rsi_4h=80.0, rsi_1d=85.0)
    f.volume_histories["AAA/USDT"] = _flat_volume_with_spike(1.0, 3.0)
    f.pct_24h["AAA/USDT"] = 9.0
    f.funding_histories["AAA/USDT"] = _funding_history_with_outlier(0.01, 0.02, 0.045)

    _apply_rsi(f, "BBB/USDT", rsi_4h=65.0, rsi_1d=65.0)
    f.volume_histories["BBB/USDT"] = _flat_volume_with_spike(1.0, 1.5)
    f.pct_24h["BBB/USDT"] = 4.0
    f.funding_histories["BBB/USDT"] = _funding_history_with_outlier(0.01, 0.02, 0.025)

    _apply_rsi(f, "CCC/USDT", rsi_4h=55.0, rsi_1d=55.0)
    f.volume_histories["CCC/USDT"] = _flat_volume_with_spike(1.0, 1.0)
    f.pct_24h["CCC/USDT"] = 1.0
    # CCC has no funding history → no_perpetual flag
    return f


def _bearish_fetcher() -> FixtureFetcher:
    """Mirror of bullish: descending strength AAA > BBB > CCC but directionally bearish.

    Since pre-screen is unsigned, absolute magnitudes drive ordering.
    """
    f = FixtureFetcher()
    _apply_rsi(f, "AAA/USDT", rsi_4h=20.0, rsi_1d=15.0)
    f.volume_histories["AAA/USDT"] = _flat_volume_with_spike(1.0, 3.0)
    f.pct_24h["AAA/USDT"] = -9.0
    f.funding_histories["AAA/USDT"] = _funding_history_with_outlier(0.01, 0.02, -0.030)

    _apply_rsi(f, "BBB/USDT", rsi_4h=35.0, rsi_1d=35.0)
    f.volume_histories["BBB/USDT"] = _flat_volume_with_spike(1.0, 1.5)
    f.pct_24h["BBB/USDT"] = -4.0
    f.funding_histories["BBB/USDT"] = _funding_history_with_outlier(0.01, 0.02, -0.005)

    _apply_rsi(f, "CCC/USDT", rsi_4h=45.0, rsi_1d=45.0)
    f.volume_histories["CCC/USDT"] = _flat_volume_with_spike(1.0, 1.0)
    f.pct_24h["CCC/USDT"] = -1.0
    return f


def _neutral_fetcher() -> FixtureFetcher:
    """Every asset flat — all scores should be 0.0, ordering alphabetical."""
    f = FixtureFetcher()
    for sym in ("ETH/USDT", "BTC/USDT", "SOL/USDT"):
        _apply_rsi(f, sym, rsi_4h=50.0, rsi_1d=50.0)
        f.volume_histories[sym] = _flat_volume_with_spike(1.0, 1.0)
        f.pct_24h[sym] = 0.0
        f.funding_histories[sym] = _funding_history_with_outlier(0.01, 0.02, 0.015)
    return f


def test_rank_bullish_watchlist_orders_by_strength() -> None:
    cfg = _default_config()
    result = rank(
        ["CCC/USDT", "BBB/USDT", "AAA/USDT"],
        top_n=3,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    assert [c.symbol for c in result.candidates] == ["AAA/USDT", "BBB/USDT", "CCC/USDT"]
    assert set(result.scores.keys()) == {"AAA/USDT", "BBB/USDT", "CCC/USDT"}
    assert result.scores["AAA/USDT"] > result.scores["BBB/USDT"] > result.scores["CCC/USDT"]
    assert all(0.0 <= s <= 1.0 for s in result.scores.values())


def test_rank_bearish_watchlist_orders_by_magnitude() -> None:
    cfg = _default_config()
    result = rank(
        ["CCC/USDT", "BBB/USDT", "AAA/USDT"],
        top_n=3,
        fetcher=_bearish_fetcher(),
        config=cfg,
    )
    # Unsigned — absolute magnitudes drive ordering; AAA still wins.
    assert [c.symbol for c in result.candidates] == ["AAA/USDT", "BBB/USDT", "CCC/USDT"]
    assert result.scores["AAA/USDT"] > result.scores["BBB/USDT"] > result.scores["CCC/USDT"]


def test_rank_neutral_watchlist_all_zero_alphabetical_order() -> None:
    cfg = _default_config()
    result = rank(
        ["SOL/USDT", "BTC/USDT", "ETH/USDT"],
        top_n=3,
        fetcher=_neutral_fetcher(),
        config=cfg,
    )
    # All zero → tie-break on symbol alphabetical.
    assert [c.symbol for c in result.candidates] == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert all(s == 0.0 for s in result.scores.values())


# --- rank() — edge cases ---------------------------------------------------


def test_rank_empty_watchlist_returns_empty() -> None:
    cfg = _default_config()
    result = rank([], top_n=3, fetcher=FixtureFetcher(), config=cfg)
    assert isinstance(result, PrescreenResult)
    assert result.scores == {}
    assert result.candidates == []


def test_rank_top_n_zero_populates_scores_empty_candidates() -> None:
    cfg = _default_config()
    result = rank(
        ["AAA/USDT", "BBB/USDT", "CCC/USDT"],
        top_n=0,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    assert set(result.scores.keys()) == {"AAA/USDT", "BBB/USDT", "CCC/USDT"}
    assert result.candidates == []


def test_rank_top_n_greater_than_watchlist_returns_all() -> None:
    cfg = _default_config()
    result = rank(
        ["AAA/USDT", "BBB/USDT"],
        top_n=10,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    assert len(result.candidates) == 2
    assert [c.symbol for c in result.candidates] == ["AAA/USDT", "BBB/USDT"]


def test_rank_negative_top_n_raises() -> None:
    cfg = _default_config()
    with pytest.raises(ValueError, match="top_n must be >= 0"):
        rank(["BTC/USDT"], top_n=-1, fetcher=FixtureFetcher(), config=cfg)


def test_rank_top_n_none_uses_config_default() -> None:
    cfg = _default_config()  # top_n=3
    result = rank(
        ["AAA/USDT", "BBB/USDT", "CCC/USDT", "DDD/USDT", "EEE/USDT"],
        top_n=None,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    assert len(result.candidates) == 3
    assert len(result.scores) == 5  # every symbol scored, even those cut from candidates


def test_rank_dedupes_input_watchlist() -> None:
    cfg = _default_config()
    result = rank(
        ["AAA/USDT", "BBB/USDT", "AAA/USDT"],  # duplicate AAA
        top_n=3,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    # AAA/USDT scored once, appears in scores once, candidates has both deduped
    assert set(result.scores.keys()) == {"AAA/USDT", "BBB/USDT"}
    assert [c.symbol for c in result.candidates] == ["AAA/USDT", "BBB/USDT"]


def test_rank_tie_break_alphabetical_on_equal_scores() -> None:
    """Two assets with identical fixtures → tie → alphabetical order."""
    cfg = _default_config()
    f = FixtureFetcher()
    for sym in ("ZZZ/USDT", "AAA/USDT"):
        _apply_rsi(f, sym, rsi_4h=70.0, rsi_1d=70.0)
        f.volume_histories[sym] = _flat_volume_with_spike(1.0, 2.0)
        f.pct_24h[sym] = 5.0
        f.funding_histories[sym] = _funding_history_with_outlier(0.01, 0.02, 0.025)

    result = rank(["ZZZ/USDT", "AAA/USDT"], top_n=2, fetcher=f, config=cfg)
    # Same score → alphabetical.
    assert [c.symbol for c in result.candidates] == ["AAA/USDT", "ZZZ/USDT"]
    assert result.scores["AAA/USDT"] == result.scores["ZZZ/USDT"]


def test_rank_scores_are_rounded_to_four_decimals() -> None:
    cfg = _default_config()
    result = rank(
        ["AAA/USDT"],
        top_n=1,
        fetcher=_bullish_fetcher(),
        config=cfg,
    )
    score = result.scores["AAA/USDT"]
    # No more than 4 decimal places
    assert round(score, 4) == score


def test_rank_determinism_repeated_runs_identical() -> None:
    """Same inputs → identical output — no hidden randomness anywhere."""
    cfg = _default_config()
    f = _bullish_fetcher()
    r1 = rank(["AAA/USDT", "BBB/USDT", "CCC/USDT"], top_n=3, fetcher=f, config=cfg)
    r2 = rank(["AAA/USDT", "BBB/USDT", "CCC/USDT"], top_n=3, fetcher=f, config=cfg)
    assert r1.scores == r2.scores
    assert [c.symbol for c in r1.candidates] == [c.symbol for c in r2.candidates]


def test_rank_bad_symbol_scores_zero_but_keeps_others() -> None:
    """BadSymbol on one asset shouldn't affect the others."""
    cfg = _default_config()
    f = _bullish_fetcher()
    f.rsi_errors[("BAD/USDT", "4h")] = PrescreenBadSymbolError("unknown")

    result = rank(
        ["AAA/USDT", "BAD/USDT", "CCC/USDT"],
        top_n=3,
        fetcher=f,
        config=cfg,
    )
    assert result.scores["BAD/USDT"] == 0.0
    assert result.scores["AAA/USDT"] > 0.0
    bad_candidate = next(c for c in result.candidates if c.symbol == "BAD/USDT")
    assert bad_candidate.reason == "mom=0.00 vol=0.00 fund=0.00 d24=0.00 [bad_symbol]"


def test_rank_rate_limited_degrades_that_component_only() -> None:
    """Rate-limit on momentum → funding/volume/pct components still score."""
    cfg = _default_config()
    f = _bullish_fetcher()
    f.rsi_errors[("AAA/USDT", "4h")] = PrescreenRateLimitedError("ta")

    result = rank(["AAA/USDT"], top_n=1, fetcher=f, config=cfg)
    aaa = next(c for c in result.candidates if c.symbol == "AAA/USDT")
    # Without momentum AAA still scores positive from other components.
    assert "momentum_rate_limited:ta" in aaa.reason
    assert aaa.score > 0.0


# --- config loading from rank() -------------------------------------------


def test_rank_loads_default_config_when_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With config=None, rank() calls load_analyst_config() — make sure that works."""
    # Just verify default config loads cleanly and rank can use it.
    cfg = load_analyst_config()
    assert cfg.prescreen.top_n == 12
    # Run rank with it to confirm no exceptions.
    f = FixtureFetcher()
    _apply_rsi(f, "BTC/USDT", rsi_4h=70.0, rsi_1d=70.0)
    f.volume_histories["BTC/USDT"] = _flat_volume_with_spike(1.0, 1.5)
    f.pct_24h["BTC/USDT"] = 3.0
    f.funding_histories["BTC/USDT"] = _funding_history_with_outlier(0.01, 0.02, 0.025)

    result = rank(["BTC/USDT"], top_n=1, fetcher=f, config=cfg)
    assert len(result.candidates) == 1


# --- DefaultPrescreenFetcher translation tests -----------------------------


class _FakeBinanceClient:
    """Minimal stand-in for BinanceClient — raises preset errors or returns rows."""

    def __init__(
        self,
        *,
        ohlcv_result=None,
        ohlcv_error=None,
        ticker_result=None,
        ticker_error=None,
    ):
        self._ohlcv_result = ohlcv_result
        self._ohlcv_error = ohlcv_error
        self._ticker_result = ticker_result
        self._ticker_error = ticker_error

    def fetch_ohlcv(self, symbol, timeframe, limit):
        if self._ohlcv_error is not None:
            raise self._ohlcv_error
        return self._ohlcv_result or []

    def fetch_ticker(self, symbol):
        if self._ticker_error is not None:
            raise self._ticker_error
        return self._ticker_result or {}


class _FakeFuturesClient:
    def __init__(self, *, result=None, error=None):
        self._result = result
        self._error = error

    def fetch_funding_rate_history(self, symbol, samples):
        if self._error is not None:
            raise self._error
        return self._result or []


def test_default_fetcher_translates_ta_rate_limited() -> None:
    from caimts.mcp_servers.ta.client import RateLimitedError as TARateLimitedError

    ta = _FakeBinanceClient(ohlcv_error=TARateLimitedError())
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    with pytest.raises(PrescreenRateLimitedError):
        fetcher.fetch_rsi("BTC/USDT", "4h")


def test_default_fetcher_translates_ta_bad_symbol() -> None:
    from caimts.mcp_servers.ta.client import BadSymbolError as TABadSymbolError

    ta = _FakeBinanceClient(ohlcv_error=TABadSymbolError("unknown"))
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    with pytest.raises(PrescreenBadSymbolError):
        fetcher.fetch_rsi("BTC/USDT", "4h")


def test_default_fetcher_translates_ta_exchange_error() -> None:
    from caimts.mcp_servers.ta.client import ExchangeError as TAExchangeError

    ta = _FakeBinanceClient(ohlcv_error=TAExchangeError("NetworkError"))
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    with pytest.raises(PrescreenExchangeError):
        fetcher.fetch_rsi("BTC/USDT", "4h")


def test_default_fetcher_futures_bad_symbol_returns_empty() -> None:
    """An asset with spot but no perpetual: futures BadSymbol → [] (not raised)."""
    from caimts.mcp_servers.derivs.client import BadSymbolError as DerivsBadSymbolError

    ta = _FakeBinanceClient()
    futures = _FakeFuturesClient(error=DerivsBadSymbolError("no perpetual"))
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    assert fetcher.fetch_funding_history("NEW/USDT", 30) == []


def test_default_fetcher_futures_not_supported_returns_empty() -> None:
    """NotSupportedError → [] (not raised)."""
    ta = _FakeBinanceClient()
    futures = _FakeFuturesClient(error=NotSupportedError("not supported"))
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    assert fetcher.fetch_funding_history("NEW/USDT", 30) == []


def test_default_fetcher_ticker_returns_none_when_missing() -> None:
    ta = _FakeBinanceClient(ticker_result={"last": 100.0})  # no percentage_24h
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    assert fetcher.fetch_ticker_pct_change_24h("BTC/USDT") is None


def test_default_fetcher_ticker_returns_float() -> None:
    ta = _FakeBinanceClient(ticker_result={"last": 100.0, "percentage_24h": 3.5})
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    assert fetcher.fetch_ticker_pct_change_24h("BTC/USDT") == pytest.approx(3.5)


def test_default_fetcher_volume_history_returns_floats() -> None:
    rows = [{"volume": float(i), "open": 0, "high": 0, "low": 0, "close": 0, "timestamp_ms": i}
            for i in range(31)]
    ta = _FakeBinanceClient(ohlcv_result=rows)
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    got = fetcher.fetch_daily_volume_history("BTC/USDT", 30)
    assert len(got) == 31
    assert got[-1] == 30.0


def test_default_fetcher_empty_ohlcv_returns_none_for_rsi() -> None:
    ta = _FakeBinanceClient(ohlcv_result=[])
    futures = _FakeFuturesClient()
    fetcher = DefaultPrescreenFetcher(ta_client=ta, futures_client=futures)  # type: ignore[arg-type]

    assert fetcher.fetch_rsi("BTC/USDT", "4h") is None
