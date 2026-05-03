"""Deep-mode market-scan orchestrator — one-shot end-to-end pipeline (v2).

Imports MCP server tool functions directly (sync, no async needed) and runs
the full Phase-1-through-Phase-8 workflow from :file:`.claude/skills/caimts-analyze/SKILL.md`
without AI mediation for data gathering (Phases 1-5).  Signal emission (Phases 6-8)
is handled via the ``--signals-file`` mode — the AI reasons across the per-candidate
summary, constructs signal dicts, and feeds them back for validation + journaling
+ final snapshot rewrite.

Usage::

    # Phase 1-5: gather all data, write v1 snapshot, dump compact summary for AI
    uv run python scripts/run_deep_scan.py --output-summary _deep_summary.json

    # Phase 6-8: AI reasons → writes signal dicts to file → orchestrator finalises
    uv run python scripts/run_deep_scan.py --signals-file _signals.json

Token budget: ≤ 40 % of one Claude Max 5x session (NFR-005).  The
``--output-summary`` file is ~200 bytes per candidate (compact key metrics)
vs. ~3 KB of raw per-asset JSON — roughly a 15x context-window saving during
the AI reasoning phase.

Design rationale
----------------
The SKILL.md's Phase-4 fan-out requires the AI to manually transcribe 156 MCP
response envelopes into a Python dict for the assembler — ~20 min of
error-prone manual data entry.  By importing the MCP server functions directly
(all are synchronous ``def`` functions with no import-time side effects beyond
idempotent ``load_dotenv()``), this script eliminates the AI-mediated handoff.
A full deep scan completes in one process with one ``uv run`` invocation.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from caimts.common.models import Snapshot, SnapshotMode
from caimts.common.progress import emit
from caimts.mcp_servers.analyst.server import (
    get_watchlist,
    prescreen_rank,
    validate_signal,
    write_signal,
)
from caimts.mcp_servers.derivs.server import (
    get_funding_rate,
    get_long_short_ratio,
    get_open_interest,
)
from caimts.mcp_servers.news.server import (
    get_recent_news,
    get_social_sentiment,
    get_trending_topics,
)
from caimts.mcp_servers.onchain.server import (
    get_chain_tvl,
    get_dex_volume,
    get_network_metrics,
    get_stablecoin_supply,
)
from caimts.mcp_servers.ta.server import get_indicators, get_market_summary
from caimts.snapshots.assembler import assemble_per_asset_responses, assemble_snapshot_dict
from caimts.snapshots.reader import load_latest
from caimts.snapshots.writer import write as write_snapshot

# ── Constants ─────────────────────────────────────────────────────────
INDICATOR_NAMES: list[str] = [
    "rsi",
    "macd",
    "ema20",
    "ema50",
    "sma50",
    "sma200",
    "bbands",
    "atr",
]
TIMEFRAMES: tuple[str, str, str] = ("4h", "1d", "1w")
ONCHAIN_WINDOW_DAYS: int = 7
TOP_N: int = 12
DEFAULT_SUMMARY_PATH: str = "_deep_scan_summary.json"

# ── Helpers ───────────────────────────────────────────────────────────


def _is_ok(envelope: dict[str, Any]) -> bool:
    """Return True if the MCP envelope status is 'ok'."""
    return envelope.get("status") == "ok"


def _abort(reason: str) -> None:
    """Surface a fatal error and exit."""
    print(f"[CAIMTS caimts-analyze:error] {reason}", file=sys.stderr, flush=True)
    sys.exit(1)


def _fmt_market_pulse(trending: dict[str, Any]) -> str:
    """Build a compact ``market_pulse_summary`` string from trending data."""
    parts: list[str] = []
    fg = trending.get("data", {})
    if isinstance(fg, dict):
        idx = fg.get("fear_greed_index")
        cat = fg.get("fear_greed_category")
        if idx is not None:
            parts.append(f"F&G={idx}")
        if cat:
            parts.append(cat)
    if trending.get("status") != "ok":
        reason = trending.get("reason", "unknown")
        parts.append(f"trending_topics_unavailable: {reason}")
    return "; ".join(parts) if parts else "trending data unavailable"


# ── Compact summary builder ───────────────────────────────────────────


def _ema_alignment(ta: dict[str, object], timeframe: str) -> str:
    """Return 'bullish', 'bearish', or 'flat' based on EMA20 vs EMA50."""
    e20 = ta.get(f"ema20_{timeframe}_latest")
    e50 = ta.get(f"ema50_{timeframe}_latest")
    if e20 is None or e50 is None:
        return "unknown"
    if isinstance(e20, (int, float)) and isinstance(e50, (int, float)):
        if e20 > e50:
            return "bullish"
        if e20 < e50:
            return "bearish"
        return "flat"
    return "unknown"


def _bb_position(ta: dict[str, object], timeframe: str) -> str:
    """Return where price sits relative to BB bands: upper/middle/lower/unknown."""
    last = ta.get("last")
    bb = ta.get(f"bbands_{timeframe}_latest")
    if last is None or not isinstance(bb, dict):
        return "unknown"
    middle = bb.get("middle")
    upper = bb.get("upper")
    lower = bb.get("lower")
    if None in (last, middle, upper, lower):
        return "unknown"
    if (
        isinstance(last, (int, float))
        and isinstance(upper, (int, float))
        and isinstance(lower, (int, float))
    ):
        if last >= upper * 0.99:
            return "upper"
        if last <= lower * 1.01:
            return "lower"
        return "middle"
    return "unknown"


def _atr_pct(ta: dict[str, object], timeframe: str) -> float | None:
    """ATR as percentage of price."""
    atr = ta.get(f"atr_{timeframe}_latest")
    last = ta.get("last")
    if isinstance(atr, (int, float)) and isinstance(last, (int, float)) and last != 0:
        return round(atr / last * 100, 2)
    return None


def _nm_summary(nm: dict[str, object] | None) -> str | None:
    """One-line CoinMetrics summary: trend + latest active addresses."""
    if not isinstance(nm, dict):
        return None
    latest = nm.get("daily_active_addresses_latest")
    avg = nm.get("daily_active_addresses_average")
    if not isinstance(latest, (int, float)) or not isinstance(avg, (int, float)) or avg == 0:
        return str(latest) if latest else None
    pct = round((latest - avg) / avg * 100, 1)
    direction = "rising" if pct > 1 else "declining" if pct < -1 else "flat"
    return f"{direction} ({pct:+.1f}%, {latest:.0f} addrs)"


def _defl_summary(
    tvl: dict[str, object] | None,
    dex: dict[str, object] | None,
    sc: dict[str, object] | None,
) -> dict[str, object]:
    """Build compact DeFiLlama section with pct-change-only summaries."""
    result: dict[str, object] = {}
    if isinstance(tvl, dict):
        pct = tvl.get("pct_change")
        result["chain_tvl_pct"] = round(pct, 1) if isinstance(pct, (int, float)) else None
    else:
        result["chain_tvl_pct"] = None
    if isinstance(dex, dict):
        pct = dex.get("pct_change_vs_window_start")
        result["dex_volume_pct"] = round(pct, 1) if isinstance(pct, (int, float)) else None
    else:
        result["dex_volume_pct"] = None
    if isinstance(sc, dict):
        flow = sc.get("net_flow")
        result["stablecoin_flow_m"] = (
            round(flow / 1e6, 1) if isinstance(flow, (int, float)) else None
        )
    else:
        result["stablecoin_flow_m"] = None
    return result


def _build_compact_summary(
    per_asset: dict[str, dict[str, object]],
    onchain_envelopes: dict[str, dict[str, Any]],
) -> list[dict[str, object]]:
    """Build a compact per-candidate summary for AI reasoning (Phase 6).

    Returns a list of dicts, one per candidate, with only the key metrics the AI
    needs — ~200 bytes per candidate vs. ~3 KB of raw per-asset dict.
    """
    result: list[dict[str, object]] = []
    for symbol, asset in per_asset.items():
        ta = asset.get("ta", {})
        derivs = asset.get("derivatives", {})
        ns = asset.get("news_sentiment", {})

        # TA compact
        ta_summary: dict[str, object] = {
            "price": ta.get("last"),
            "pct_24h": ta.get("percentage_24h"),
            "rsi_4h": ta.get("rsi_4h_latest"),
            "rsi_1d": ta.get("rsi_1d_latest"),
            "rsi_1w": ta.get("rsi_1w_latest"),
            "macd_4h_hist": ta.get("macd_4h_latest", {}).get("histogram")
            if isinstance(ta.get("macd_4h_latest"), dict)
            else None,
            "macd_1d_hist": ta.get("macd_1d_latest", {}).get("histogram")
            if isinstance(ta.get("macd_1d_latest"), dict)
            else None,
            "macd_1w_hist": ta.get("macd_1w_latest", {}).get("histogram")
            if isinstance(ta.get("macd_1w_latest"), dict)
            else None,
            "ema_4h": _ema_alignment(ta, "4h"),
            "ema_1d": _ema_alignment(ta, "1d"),
            "bb_4h": _bb_position(ta, "4h"),
            "atr_1d_pct": _atr_pct(ta, "1d"),
        }

        # On-chain compact — metrics + null-with-reason tracking
        oc = asset.get("onchain", {})
        if isinstance(oc, dict):
            nm = oc.get("network_metrics")
            tvl = oc.get("chain_tvl")
            dex = oc.get("dex_volume")
            sc = oc.get("stablecoin_supply")
            defl = _defl_summary(tvl, dex, sc)  # type: ignore[arg-type]
        else:
            nm, tvl, dex, sc = None, None, None, None
            defl = {"chain_tvl_pct": None, "dex_volume_pct": None, "stablecoin_flow_m": None}

        oc_reason = oc if isinstance(oc, dict) else {}
        onchain_summary: dict[str, object] = {
            "network_metrics": _nm_summary(nm),  # type: ignore[arg-type]
            "network_metrics_reason": oc_reason.get("network_metrics_reason") if not nm else None,
            "chain_tvl_pct": defl.get("chain_tvl_pct"),
            "chain_tvl_reason": oc_reason.get("chain_tvl_reason") if not tvl else None,
            "dex_volume_pct": defl.get("dex_volume_pct"),
            "dex_volume_reason": oc_reason.get("dex_volume_reason") if not dex else None,
            "stablecoin_flow_m": defl.get("stablecoin_flow_m"),
            "stablecoin_supply_reason": oc_reason.get("stablecoin_supply_reason")
            if not sc
            else None,
        }

        # Derivs compact
        fr = derivs.get("funding_rate") if isinstance(derivs, dict) else None
        ls = derivs.get("long_short_ratio") if isinstance(derivs, dict) else None
        oi = derivs.get("open_interest") if isinstance(derivs, dict) else None
        derivs_summary: dict[str, object] = {
            "funding_rate_pct": round(fr.get("funding_rate", 0) * 100, 4)
            if isinstance(fr, dict)
            else None,
            "funding_rate_reason": derivs.get("funding_rate_reason")
            if isinstance(derivs, dict) and not fr
            else None,
            "long_short_ratio": ls.get("long_short_ratio") if isinstance(ls, dict) else None,
            "long_short_ratio_reason": derivs.get("long_short_ratio_reason")
            if isinstance(derivs, dict) and not ls
            else None,
            "open_interest": "data" if isinstance(oi, dict) else None,
            "open_interest_reason": derivs.get("open_interest_reason")
            if isinstance(derivs, dict) and not oi
            else None,
        }

        # News compact
        rn = ns.get("recent_news") if isinstance(ns, dict) else None
        ss = ns.get("social_sentiment") if isinstance(ns, dict) else None
        news_summary: dict[str, object] = {
            "recent_news": "data" if rn else None,
            "recent_news_reason": ns.get("recent_news_reason")
            if isinstance(ns, dict) and not rn
            else None,
            "social_sentiment_score": ss.get("score") if isinstance(ss, dict) else None,
            "social_sentiment_samples": ss.get("sample_count") if isinstance(ss, dict) else None,
            "social_sentiment_reason": ns.get("social_sentiment_reason")
            if isinstance(ns, dict) and not ss
            else None,
        }

        result.append(
            {
                "symbol": symbol,
                "ta": ta_summary,
                "onchain": onchain_summary,
                "derivatives": derivs_summary,
                "news_sentiment": news_summary,
            }
        )
    return result


# ── Phase 1-5: Data gathering + snapshot write ────────────────────────


def run(output_summary: str | None = None) -> None:
    """Execute Phases 1-5: data gathering + snapshot write.

    If ``output_summary`` is provided, writes a compact per-candidate JSON
    file for the AI to reason against in Phase 6.
    """

    # ═══ Phase 1 — Watchlist + scan_id ═══════════════════════════════
    emit("caimts-analyze:start", "loading watchlist + generating scan_id")

    wl_result = get_watchlist()
    if not _is_ok(wl_result):
        _abort(f"watchlist load failed: {wl_result.get('reason', 'unknown')}")

    wl_data: dict[str, Any] = wl_result["data"]
    watchlist_symbols: list[str] = wl_data["symbols"]
    watchlist_version: str = wl_data["version"]

    scan_id = str(uuid.uuid4())
    scan_short = scan_id[:8]
    start_ts = datetime.now(UTC).isoformat()

    emit(
        "caimts-analyze:start",
        f"watchlist={len(watchlist_symbols)} symbols, scan_id={scan_short}",
    )
    t_start = time.monotonic()

    # ═══ Phase 2 — Prescreen top-12 ══════════════════════════════════
    emit("caimts-analyze:prescreen", f"ranking {len(watchlist_symbols)} symbols...")

    ps_result = prescreen_rank(watchlist=watchlist_symbols, top_n=TOP_N)
    if not _is_ok(ps_result):
        _abort(f"prescreen failed: {ps_result.get('reason', 'unknown')}")

    ps_data: dict[str, Any] = ps_result["data"]
    candidates: list[dict[str, Any]] = ps_data["candidates"]
    scores: dict[str, float] = ps_data["scores"]
    cand_symbols: list[str] = [c["symbol"] for c in candidates]

    n_cand = len(candidates)
    n_sym = len(watchlist_symbols)
    emit(
        "caimts-analyze:prescreen",
        f"top-{n_cand} from {n_sym} symbols (got {n_cand} candidates)",
    )

    # ═══ Phase 3 — Market-wide trending pulse ═══════════════════════
    emit("caimts-analyze:trending", "fetching trending topics...")

    trending_result = get_trending_topics()
    market_pulse_summary = _fmt_market_pulse(trending_result)

    if _is_ok(trending_result):
        emit(
            "caimts-analyze:trending",
            f"market-wide trending topics fetched ({market_pulse_summary})",
        )
    else:
        emit(
            "caimts-analyze:trending",
            f"trending topics unavailable: {trending_result.get('reason')}",
        )

    # ═══ Phase 4 — Per-candidate fan-out ════════════════════════════
    emit(
        "caimts-analyze:fan-out:all",
        f"fan-out across {len(candidates)} candidates (13 tools each)",
    )

    per_asset: dict[str, dict[str, object]] = {}

    for i, candidate in enumerate(candidates):
        symbol = candidate["symbol"]
        emit(
            "caimts-analyze:fan-out:all",
            f"{symbol} ({i + 1}/{len(candidates)})",
        )

        # 4a — TA
        market_env = get_market_summary(symbol)
        ind_4h = get_indicators(symbol, "4h", INDICATOR_NAMES, latest_only=True)
        ind_1d = get_indicators(symbol, "1d", INDICATOR_NAMES, latest_only=True)
        ind_1w = get_indicators(symbol, "1w", INDICATOR_NAMES, latest_only=True)

        # 4b — Onchain
        net_env = get_network_metrics(symbol, window_days=ONCHAIN_WINDOW_DAYS)
        tvl_env = get_chain_tvl(symbol, window_days=ONCHAIN_WINDOW_DAYS)
        dex_env = get_dex_volume(symbol, window_days=ONCHAIN_WINDOW_DAYS)
        sc_env = get_stablecoin_supply(symbol, window_days=ONCHAIN_WINDOW_DAYS)

        # 4c — Derivs
        fund_env = get_funding_rate(symbol)
        oi_env = get_open_interest(symbol)
        ls_env = get_long_short_ratio(symbol)

        # 4d — News
        news_env = get_recent_news(symbol)
        sent_env = get_social_sentiment(symbol)

        # Assemble per-asset dict
        _, asset_dict = assemble_per_asset_responses(
            symbol,
            {
                "market_summary": market_env,
                "indicators_4h": ind_4h,
                "indicators_1d": ind_1d,
                "indicators_1w": ind_1w,
                "network_metrics": net_env,
                "chain_tvl": tvl_env,
                "dex_volume": dex_env,
                "stablecoin_supply": sc_env,
                "funding_rate": fund_env,
                "open_interest": oi_env,
                "long_short_ratio": ls_env,
                "recent_news": news_env,
                "social_sentiment": sent_env,
            },
        )
        per_asset[symbol] = asset_dict

    # ═══ Phase 5 — Assemble + write snapshot ════════════════════════
    emit(
        "caimts-analyze:assembly",
        f"assembling snapshot for {len(candidates)} candidates",
    )

    duration = time.monotonic() - t_start

    snapshot_dict = assemble_snapshot_dict(
        scan_id=scan_id,
        mode="deep",
        timestamp=start_ts,
        duration_seconds=duration,
        watchlist=watchlist_symbols,
        watchlist_version=watchlist_version,
        prescreen_scores=scores,
        candidates=cand_symbols,
        per_asset=per_asset,
        market_pulse_summary=market_pulse_summary,
    )

    emit("caimts-analyze:snapshot", "writing snapshot")

    snapshot = Snapshot.model_validate(snapshot_dict)
    path = write_snapshot(snapshot)

    emit("caimts-analyze:snapshot", f"written to {path}")

    # ── Final output ──────────────────────────────────────────────────
    print(f"Deep-mode snapshot written to {path}")

    # ── Optional: write compact summary for AI reasoning ─────────────
    if output_summary:
        summary = _build_compact_summary(per_asset, {})
        payload = {
            "scan_id": scan_id,
            "timestamp": start_ts,
            "market_pulse": market_pulse_summary,
            "candidates": summary,
        }
        Path(output_summary).write_text(json.dumps(payload, indent=2, default=str))
        emit("caimts-analyze:summary", f"compact summary written to {output_summary}")
        print(f"Compact summary written to {output_summary}")


# ── Signals finalize mode (Phase 6-8) ─────────────────────────────────


def finalize_signals(signals_file: str) -> None:
    """Read signal dicts from a JSON file, validate, journal, and rewrite snapshot.

    The file must contain a JSON array of signal dicts conforming to the
    ``Signal`` schema.  Each dict is validated via ``validate_signal`` before
    being written via ``write_signal``.  Signal IDs are collected and written
    back into the latest ``mode="deep"`` snapshot.
    """
    emit("caimts-analyze:signals", f"reading signals from {signals_file}")

    # ── Load signal dicts ──────────────────────────────────────────────
    raw = Path(signals_file).read_text()
    signal_dicts: list[dict[str, Any]] = json.loads(raw)
    if not isinstance(signal_dicts, list):
        _abort(f"--signals-file must contain a JSON array, got {type(signal_dicts).__name__}")
    emit("caimts-analyze:signals", f"loaded {len(signal_dicts)} signal dict(s)")

    # ── Validate + write each signal ───────────────────────────────────
    signal_ids: list[str] = []
    for sig in signal_dicts:
        symbol = sig.get("symbol", "?")
        direction = sig.get("direction", "?")
        conf = sig.get("confidence", "?")

        # Validate
        val_result = validate_signal(sig)
        if not _is_ok(val_result):
            emit("caimts-analyze:error", f"validate_signal failed for {symbol}: {val_result}")
            continue

        val_data = val_result.get("data", {})
        if not val_data.get("ok"):
            errors = val_data.get("errors", [])
            emit("caimts-analyze:error", f"signal validation failed for {symbol}: {errors}")
            continue

        # Write
        write_result = write_signal(sig)
        if not _is_ok(write_result):
            emit("caimts-analyze:error", f"write_signal failed for {symbol}: {write_result}")
            continue

        sid = write_result["data"]["signal_id"]
        signal_ids.append(sid)
        emit(
            "caimts-analyze:signals",
            f"signal {sid[:8]} written for {symbol} ({direction}, conf={conf})",
        )

    emit("caimts-analyze:signals", f"{len(signal_ids)} signals validated + written to journal")

    # ── Rewrite snapshot with signal IDs ───────────────────────────────
    emit("caimts-analyze:assembly", "rewriting snapshot with signal IDs")

    s = load_latest(mode=SnapshotMode.DEEP)

    snapshot_dict = assemble_snapshot_dict(
        scan_id=s.scan_id,
        mode="deep",
        timestamp=s.timestamp.isoformat(),
        duration_seconds=s.duration_seconds,
        watchlist=s.watchlist,
        watchlist_version=s.watchlist_version,
        prescreen_scores=s.prescreen_scores,
        candidates=s.candidates,
        per_asset={sym: s.per_asset[sym].model_dump() for sym in s.candidates},
        market_pulse_summary=s.market_pulse_summary,
        signals_generated=signal_ids,
    )

    emit("caimts-analyze:snapshot", "writing snapshot")
    snapshot = Snapshot.model_validate(snapshot_dict)
    path = write_snapshot(snapshot)
    emit("caimts-analyze:snapshot", f"written to {path}")

    # ── Final output ──────────────────────────────────────────────────
    print(f"Signals written: {len(signal_ids)} to journal")
    print(f"Snapshot rewritten with signals: {path}")


# ── CLI ────────────────────────────────────────────────────────────────


def _main() -> None:
    parser = argparse.ArgumentParser(description="CAIMTS deep-mode market scan orchestrator")
    parser.add_argument(
        "--output-summary",
        metavar="PATH",
        default=None,
        help=(
            "Write a compact per-candidate summary for AI reasoning "
            f"(default: {DEFAULT_SUMMARY_PATH})"
        ),
    )
    parser.add_argument(
        "--signals-file",
        metavar="PATH",
        default=None,
        help="Read signal dicts from JSON file, validate + journal, then rewrite snapshot",
    )
    args = parser.parse_args()

    if args.signals_file:
        finalize_signals(args.signals_file)
    else:
        run(output_summary=args.output_summary)


if __name__ == "__main__":
    _main()
