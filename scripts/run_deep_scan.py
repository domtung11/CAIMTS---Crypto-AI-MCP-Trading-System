"""Deep-mode market-scan orchestrator — one-shot end-to-end pipeline.

Imports MCP server tool functions directly (sync, no async needed) and runs
the full Phase-1-through-Phase-5 workflow from :file:`.claude/skills/caimts-analyze/SKILL.md`
without AI mediation.  All four data sources (TA, onchain, derivs, news) are
collected in a per-candidate fan-out, assembled via the snapshot assembler,
validated through the pydantic ``Snapshot`` model, and atomically written to
``docs/snapshots/``.

Usage::

    uv run python scripts/run_deep_scan.py

Token budget: ≤ 40 % of one Claude Max 5x session (NFR-005) when the AI calls
this single command instead of emitting 156 individual MCP tool invocations.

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

import sys
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from caimts.common.models import Snapshot
from caimts.common.progress import emit
from caimts.mcp_servers.analyst.server import get_watchlist, prescreen_rank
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


# ── Main pipeline ─────────────────────────────────────────────────────


def run() -> None:
    """Execute the full deep-mode scan pipeline."""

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


if __name__ == "__main__":
    run()
