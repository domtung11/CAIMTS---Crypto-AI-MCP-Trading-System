"""Snapshot assembly helpers for skill orchestration.

Converts raw MCP tool response envelopes into the ``Snapshot``-ready dict
shape expected by ``analyst__write_snapshot``.  The SKILL.md files call
these functions instead of manually constructing the snapshot dict, which
was error-prone (field-name drift, rounding mistakes, missing null-with-reason
keys) and required the skill body to remember the full pydantic model shape.

All functions are pure — no I/O, no side effects, no pydantic validation.
Validation happens server-side in ``analyst.server.write_snapshot`` when
the ``Snapshot`` model is constructed from the returned dict.
"""

from __future__ import annotations

import math
from typing import Any

# ---------------------------------------------------------------------------
# Rounding
# ---------------------------------------------------------------------------


def round_ta(value: float | None, sigfigs: int = 3) -> float | None:
    """Round a TA scalar to *sigfigs* significant figures.

    Replaces the former "2 decimal places" policy which destroyed signal for
    small values (e.g. MACD histogram -0.00290973 → -0.00).  With 3 sigfigs:

    - 76435.95  → 76400    (3 sf)
    - 0.01377   → 0.0138   (3 sf)
    - -0.00291  → -0.00291 (3 sf)
    - 34.93     → 34.9     (3 sf)

    ``None`` passes through unchanged (null in the snapshot).
    """
    if value is None:
        return None
    if value == 0:
        return 0.0
    try:
        ndigits = sigfigs - int(math.floor(math.log10(abs(value)))) - 1
    except (ValueError, OverflowError):
        return round(value, sigfigs)
    # Python round() handles negative ndigits correctly (rounds to nearest
    # 10, 100, etc.).  The former max(0, ndigits) guard was a bug — it
    # prevented large-value compaction (e.g. 76435.95 → 76400 for 3 sf).
    return round(value, ndigits)


# ---------------------------------------------------------------------------
# MCP envelope helpers
# ---------------------------------------------------------------------------


def _extract_data(envelope: dict[str, Any]) -> tuple[Any | None, str | None]:
    """Pull ``.data`` and capture error/rate-limit reason from an MCP envelope.

    Returns ``(data, reason)`` — one of them is always ``None`` on success, and
    one is populated on error/rate-limit/null-with-reason.
    """
    if not isinstance(envelope, dict):
        return None, "invalid_envelope"
    if envelope.get("status") not in ("ok", "rate_limited"):
        return None, envelope.get("reason", "unknown_error")
    data = envelope.get("data")
    reason = envelope.get("reason") if data is None else None
    return data, reason


def _latest_one(series: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Return the last entry from a derivs response array (30-row histories)."""
    if series and isinstance(series, list) and len(series) > 0:
        return series[-1]
    return None


# ---------------------------------------------------------------------------
# TA assembly
# ---------------------------------------------------------------------------

_MACD_KEYS = ("macd", "signal", "hist")
_BBANDS_KEYS = ("lower", "middle", "upper")


def _build_macd(indicators: dict[str, Any] | None) -> dict[str, float | None] | None:
    if indicators is None:
        return None
    macd_val = indicators.get("macd")
    signal_val = indicators.get("signal")
    hist_val = indicators.get("hist")
    return {
        "macd": round_ta(macd_val),
        "signal": round_ta(signal_val),
        "histogram": round_ta(hist_val),  # "hist" server-side → "histogram" in snapshot
    }


def _build_bbands(indicators: dict[str, Any] | None) -> dict[str, float | None] | None:
    if indicators is None:
        return None
    return {
        "lower": round_ta(indicators.get("lower")),
        "middle": round_ta(indicators.get("middle")),
        "upper": round_ta(indicators.get("upper")),
    }


def assemble_ta(
    market_summary_envelope: dict[str, Any] | None,
    indicators_4h_envelope: dict[str, Any] | None,
    indicators_1d_envelope: dict[str, Any] | None,
    indicators_1w_envelope: dict[str, Any] | None,
) -> dict[str, object]:
    """Build the ``ta`` dict for one candidate from the 4 TA MCP responses.

    Returns a dict with 26+ populated keys (market-summary fields + 8 indicators
    × 3 timeframes).  Missing data produces ``None`` values — the null-with-reason
    pattern is used per-tool, not per-field.
    """
    ms_data, ms_reason = _extract_data(market_summary_envelope or {})
    ind4_data, _ = _extract_data(indicators_4h_envelope or {})
    ind1_data, _ = _extract_data(indicators_1d_envelope or {})
    indw_data, _ = _extract_data(indicators_1w_envelope or {})

    # Market-summary fields
    if ms_data and isinstance(ms_data, dict):
        last = ms_data.get("last")
        pct_24h = ms_data.get("percentage_24h")
        qvol = ms_data.get("quote_volume")
    else:
        last = None
        pct_24h = None
        qvol = None

    ta: dict[str, object] = {
        "last": round_ta(last),
        "percentage_24h": round_ta(pct_24h),
        "quote_volume": round_ta(qvol),
        # RSI
        "rsi_4h_latest": round_ta(ind4_data.get("rsi") if ind4_data else None),
        "rsi_1d_latest": round_ta(ind1_data.get("rsi") if ind1_data else None),
        "rsi_1w_latest": round_ta(indw_data.get("rsi") if indw_data else None),
        # MACD (compound — server sends flat "macd"/"signal"/"hist")
        "macd_4h_latest": _build_macd(ind4_data),
        "macd_1d_latest": _build_macd(ind1_data),
        "macd_1w_latest": _build_macd(indw_data),
        # EMA
        "ema20_4h_latest": round_ta(ind4_data.get("ema20") if ind4_data else None),
        "ema50_4h_latest": round_ta(ind4_data.get("ema50") if ind4_data else None),
        "ema20_1d_latest": round_ta(ind1_data.get("ema20") if ind1_data else None),
        "ema50_1d_latest": round_ta(ind1_data.get("ema50") if ind1_data else None),
        "ema20_1w_latest": round_ta(indw_data.get("ema20") if indw_data else None),
        "ema50_1w_latest": round_ta(indw_data.get("ema50") if indw_data else None),
        # SMA
        "sma50_4h_latest": round_ta(ind4_data.get("sma50") if ind4_data else None),
        "sma200_4h_latest": round_ta(ind4_data.get("sma200") if ind4_data else None),
        "sma50_1d_latest": round_ta(ind1_data.get("sma50") if ind1_data else None),
        "sma200_1d_latest": round_ta(ind1_data.get("sma200") if ind1_data else None),
        "sma50_1w_latest": round_ta(indw_data.get("sma50") if indw_data else None),
        "sma200_1w_latest": round_ta(indw_data.get("sma200") if indw_data else None),
        # BBands (compound — server sends flat "lower"/"middle"/"upper")
        "bbands_4h_latest": _build_bbands(ind4_data),
        "bbands_1d_latest": _build_bbands(ind1_data),
        "bbands_1w_latest": _build_bbands(indw_data),
        # ATR
        "atr_4h_latest": round_ta(ind4_data.get("atr") if ind4_data else None),
        "atr_1d_latest": round_ta(ind1_data.get("atr") if ind1_data else None),
        "atr_1w_latest": round_ta(indw_data.get("atr") if indw_data else None),
    }

    if ms_reason:
        ta["error"] = ms_reason

    return ta


# ---------------------------------------------------------------------------
# On-chain assembly
# ---------------------------------------------------------------------------


def assemble_onchain(
    network_metrics_envelope: dict[str, Any] | None,
    chain_tvl_envelope: dict[str, Any] | None,
    dex_volume_envelope: dict[str, Any] | None,
    stablecoin_supply_envelope: dict[str, Any] | None,
) -> dict[str, object]:
    """Build the tool-keyed ``onchain`` merge from 4 on-chain MCP responses.

    All eight sub-keys are always present — four data keys + four paired
    ``_reason`` keys.  Even when data is ``None``, the reason documents why.
    """
    nm_data, nm_reason = _extract_data(network_metrics_envelope or {})
    tvl_data, tvl_reason = _extract_data(chain_tvl_envelope or {})
    dex_data, dex_reason = _extract_data(dex_volume_envelope or {})
    stable_data, stable_reason = _extract_data(stablecoin_supply_envelope or {})

    return {
        "network_metrics": nm_data,
        "network_metrics_reason": nm_reason,
        "chain_tvl": tvl_data,
        "chain_tvl_reason": tvl_reason,
        "dex_volume": dex_data,
        "dex_volume_reason": dex_reason,
        "stablecoin_supply": stable_data,
        "stablecoin_supply_reason": stable_reason,
    }


# ---------------------------------------------------------------------------
# Derivatives assembly
# ---------------------------------------------------------------------------


def assemble_derivatives(
    funding_rate_envelope: dict[str, Any] | None,
    open_interest_envelope: dict[str, Any] | None,
    long_short_ratio_envelope: dict[str, Any] | None,
) -> dict[str, object]:
    """Build the ``derivatives`` dict from 3 derivs MCP responses.

    Only the **latest entry** is stored from each 30-row series (to keep
    snapshot size manageable).  ``liquidations`` is always ``null`` with
    reason ``"binance_historical_liquidations_require_auth"``.
    """
    fr_data, fr_reason = _extract_data(funding_rate_envelope or {})
    oi_data, oi_reason = _extract_data(open_interest_envelope or {})
    lsr_data, lsr_reason = _extract_data(long_short_ratio_envelope or {})

    return {
        "funding_rate": _latest_one(fr_data)
        if isinstance(fr_data, list)
        else (fr_data if fr_data else None),
        "funding_rate_reason": fr_reason,
        "open_interest": _latest_one(oi_data)
        if isinstance(oi_data, list)
        else (oi_data if oi_data else None),
        "open_interest_reason": oi_reason,
        "long_short_ratio": _latest_one(lsr_data)
        if isinstance(lsr_data, list)
        else (lsr_data if lsr_data else None),
        "long_short_ratio_reason": lsr_reason,
        "liquidations": None,
        "liquidations_reason": "binance_historical_liquidations_require_auth",
    }


# ---------------------------------------------------------------------------
# News / sentiment assembly
# ---------------------------------------------------------------------------


def assemble_news_sentiment(
    recent_news_envelope: dict[str, Any] | None,
    social_sentiment_envelope: dict[str, Any] | None,
) -> dict[str, object]:
    """Build the ``news_sentiment`` dict from 2 news MCP responses."""
    rn_data, rn_reason = _extract_data(recent_news_envelope or {})
    ss_data, ss_reason = _extract_data(social_sentiment_envelope or {})

    return {
        "recent_news": rn_data,
        "recent_news_reason": rn_reason,
        "social_sentiment": ss_data,
        "social_sentiment_reason": ss_reason,
    }


# ---------------------------------------------------------------------------
# Per-asset orchestrator
# ---------------------------------------------------------------------------


def assemble_per_asset_responses(
    symbol: str,
    responses: dict[str, dict[str, Any] | None],
) -> tuple[str, dict[str, object]]:
    """Orchestrate the full ``per_asset[symbol]`` dict from 14 MCP responses.

    ``responses`` is a dict keyed by tool nickname:

    .. code-block:: python

        responses = {
            "market_summary":     {...},   # ta__get_market_summary envelope
            "indicators_4h":      {...},   # ta__get_indicators("4h") envelope
            "indicators_1d":      {...},   # ta__get_indicators("1d") envelope
            "indicators_1w":      {...},   # ta__get_indicators("1w") envelope
            "network_metrics":    {...},   # onchain__get_network_metrics envelope
            "chain_tvl":          {...},   # onchain__get_chain_tvl envelope
            "dex_volume":         {...},   # onchain__get_dex_volume envelope
            "stablecoin_supply":  {...},   # onchain__get_stablecoin_supply envelope
            "funding_rate":       {...},   # derivs__get_funding_rate envelope
            "open_interest":      {...},   # derivs__get_open_interest envelope
            "long_short_ratio":   {...},   # derivs__get_long_short_ratio envelope
            "recent_news":        {...},   # news__get_recent_news envelope
            "social_sentiment":   {...},   # news__get_social_sentiment envelope
        }

    Returns ``(symbol, per_asset_dict)`` ready for ``Snapshot.per_asset``.
    """
    ta = assemble_ta(
        responses.get("market_summary"),
        responses.get("indicators_4h"),
        responses.get("indicators_1d"),
        responses.get("indicators_1w"),
    )
    onchain = assemble_onchain(
        responses.get("network_metrics"),
        responses.get("chain_tvl"),
        responses.get("dex_volume"),
        responses.get("stablecoin_supply"),
    )
    derivatives = assemble_derivatives(
        responses.get("funding_rate"),
        responses.get("open_interest"),
        responses.get("long_short_ratio"),
    )
    news_sentiment = assemble_news_sentiment(
        responses.get("recent_news"),
        responses.get("social_sentiment"),
    )

    return symbol, {
        "ta": ta,
        "onchain": onchain,
        "derivatives": derivatives,
        "news_sentiment": news_sentiment,
    }


# ---------------------------------------------------------------------------
# Top-level snapshot-dict builder
# ---------------------------------------------------------------------------


def assemble_snapshot_dict(
    *,
    scan_id: str,
    mode: str,
    timestamp: str,
    duration_seconds: float,
    watchlist: list[str],
    watchlist_version: str,
    prescreen_scores: dict[str, float],
    candidates: list[str],
    per_asset: dict[str, dict[str, object]],
    market_pulse_summary: str | None,
    signals_generated: list[str] | None = None,
) -> dict[str, object]:
    """Build the top-level ``Snapshot``-ready dict.

    All arguments are required keyword-only — no positional drift.
    ``per_asset`` is ``{symbol: {ta, onchain, derivatives, news_sentiment}}``
    as returned by ``assemble_per_asset_responses()``.

    ``signals_generated`` defaults to ``None`` (which becomes ``[]``) for
    backward-compat with STORY-011a's orchestration-only snapshots.  STORY-011b
    callers pass the list of ``signal_id`` strings returned by
    ``mcp__analyst__write_signal``.
    """
    return {
        "schema_version": "1.0",
        "scan_id": scan_id,
        "mode": mode,
        "timestamp": timestamp,
        "duration_seconds": duration_seconds,
        "watchlist": watchlist,
        "watchlist_version": watchlist_version,
        "prescreen_scores": prescreen_scores,
        "candidates": candidates,
        "per_asset": per_asset,
        "signals_generated": signals_generated if signals_generated is not None else [],
        "run_metadata": {
            "skill_id": "caimts-analyze",
            "skill_version": "1.0",
            "duration_seconds": duration_seconds,
            "token_spend_estimate_pct": None,
            "mcp_versions": {},
        },
        "market_pulse_summary": market_pulse_summary,
    }
