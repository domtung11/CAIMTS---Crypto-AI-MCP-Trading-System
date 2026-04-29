---
name: caimts-analyze
description: Deep-mode multi-source crypto market scan for the CAIMTS watchlist — orchestrates a per-candidate fan-out across TA + on-chain (DeFiLlama primary + CoinMetrics free secondary) + derivatives + news for the top-12 prescreened candidates, assembles full per-candidate AssetSnapshots, and persists a `mode="deep"` snapshot. v1 is orchestration-only; emits NO signals and writes NO journal entries (deferred to STORY-011b's synthesis layer). Use when the user invokes `/caimts-analyze` for a deep multi-source market analysis. Token budget ≤40% of Max 5x session.
---

# /caimts-analyze — Deep-Mode Multi-Source Scan (Orchestration v1 — No Signals Yet)

Produce a `mode="deep"` market snapshot persisted to `docs/snapshots/`, assembled from a per-candidate fan-out across TA + on-chain (DeFiLlama primary + CoinMetrics free secondary) + derivatives + news for the top-6 prescreened candidates. Token budget ≤ 40% of one Claude Max 5x session (NFR-005). Architecture: §Component 5b. **v1 is orchestration-only — STORY-011b layers on multi-source synthesis and signal emission.**

## DEEP MODE v1 — DO NOT EMIT SIGNALS

This is the deep-mode plumbing skill (orchestration v1). The deliverable is a `mode="deep"` snapshot file with all 4 data sources populated per candidate. **You MUST NOT:**

- call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`
- write to the signal journal (`docs/journal/signals.jsonl`)
- emit signals in chat output (rendered structured signals are STORY-011b's deliverable, not v1's)
- render multi-source reasoning chains, synthesis, or confidence scores
- pivot to any other skill or run `/caimts-quick`
- retry failed phases — surface the error and stop
- skip any of the four on-chain MCP tools — DeFiLlama tools (chain_tvl, dex_volume, stablecoin_supply) and CoinMetrics network_metrics are NEVER optional; null-with-reason is a data-gap signal, not a justification for omission

If the user wants signals, STORY-011b ships that — not this v1.

## Outputs

At the end of the run, the user sees in chat **exactly one line**:

```
Deep-mode snapshot written to <path>
```

No briefing. No signals. No multi-source reasoning chains. The deliverable's quality is judged by inspecting the snapshot artifact, not the chat text. STORY-011b extends the chat output with rendered signals + synthesis.

The skill takes no arguments — invoke as `/caimts-analyze`.

## Progress emission

Between major phases (and once per candidate during Phase 4), emit one structured progress line via Bash:

```bash
uv run python -c "from caimts.common.progress import emit; emit('caimts-analyze:<phase>', '<detail>')"
```

The emit phases (unstepped per [progress.py](../../../src/caimts/common/progress.py) module docstring): `start`, `prescreen`, `trending`, `fan-out:all`, `assembly`, `snapshot`. Unstepped (vs `caimts-analyze/n-of-N`) because Phase 4's per-candidate count branches on prescreen output and per-source data availability — step counting would be misleading. Maximum 6 emissions per scan; scales down with smaller watchlists.

## Phase 1 — Load watchlist + scan_id

1. Call `mcp__analyst__get_watchlist()`
2. Save `data.symbols` (list[str]) and `data.version` (str) for later snapshot assembly
3. Generate a fresh `scan_id` via Bash:
   ```bash
   uv run python -c "import uuid; print(uuid.uuid4())"
   ```
   Save the full UUID; the first 8 hex chars become the snapshot filename suffix per STORY-014.
4. Capture the start timestamp (also via Bash):
   ```bash
   uv run python -c "from datetime import datetime, UTC; print(datetime.now(UTC).isoformat())"
   ```
5. Emit `caimts-analyze:start` with detail `"watchlist=N symbols, scan_id=<8hex>"`

If the envelope is `{"status": "error", ...}`, surface the `reason` in chat and stop. Do not retry.

## Phase 2 — Prescreen top-12

1. Call `mcp__analyst__prescreen_rank(top_n=12)`. Deep mode ranks the top-12 (vs cheap mode's full ranked list per architecture line 330) — the per-candidate fan-out runs against this subset, not the full watchlist.
2. Save `data.candidates` (list of `{symbol, score, reason}`) and `data.scores` (dict `{symbol: score}`)
3. **If the watchlist has fewer than 12 symbols**, prescreen returns the smaller set. The Phase 4 loop iterates the actual returned count (`len(data.candidates)`), not a hardcoded 12. At watchlist=3 today, you'll loop 3 times, not 12.
4. Emit `caimts-analyze:prescreen` with detail `"prescreening top-12 from N symbols (got K candidates)"`

If the envelope is `error`, surface the reason and stop.

## Phase 3 — Market-wide trending pulse (one-time)

1. Call `mcp__news__get_trending_topics()` — one upfront call before the per-candidate loop. Populates `Snapshot.market_pulse_summary` with a market-wide narrative anchor for STORY-011b's downstream synthesis ("everyone is selling memecoins this week" colors per-asset signals).
2. Save the response payload — typically a list of trending topic strings or a summary dict, depending on the news server's return shape. Stringify the salient content (topic titles, sentiment summary) into a compact summary string for `market_pulse_summary`.
3. Emit `caimts-analyze:trending` with detail `"market-wide trending topics fetched"` (or `"trending topics unavailable: <reason>"` if the call errored)

**On `error` envelope: DO NOT abort.** Trending topics is a nice-to-have for downstream synthesis, not load-bearing for the snapshot itself. Record the reason as a string starting with `"trending_topics_unavailable: <reason>"` for the `market_pulse_summary` field, then continue to Phase 4. Distinguishes "trending pulse data unavailable" from "synthesis hasn't run yet" (which is the v1 case where the field reflects only the trending data, not synthesis output).

## Phase 4 — Per-candidate fan-out across all 4 data sources

**Interpretation of "parallel MCP fan-out":** OpenCode can emit tool_use blocks for all candidates in a SINGLE assistant turn — no sequential per-candidate loop. **Fire every candidate's tools in ONE turn** for maximum parallelism. For N=12 candidates this is ~156 parallel MCP calls (13 tools × 12 candidates) in one burst.

For ALL N candidates from `data.candidates` (Phase 2), in a single turn:

1. Emit `caimts-analyze:fan-out:all` with detail `"parallel fan-out across N candidates (TA×4 + onchain×4 + derivs×3 + news×2 each)"`.
2. For each candidate symbol, invoke ALL four sources' tools — every candidate's tools in the SAME assistant turn (parallel across candidates AND across sources):

### Phase 4a — TA per candidate (full architecture spec)

- `mcp__ta__get_market_summary(symbol)` — once. From `data`, save `last`, `percentage_24h`, `quote_volume` (these are the actual server field names per [STORY-010 Adjacent Fix #3](../../../docs/stories/STORY-010.md); `percentage` and `quoteVolume` are NOT what the server returns).
- `mcp__ta__get_indicators(symbol, "4h", ["rsi","macd","ema20","ema50","sma50","sma200","bbands","atr"], latest_only=True)` — 8 indicators on the 4h timeframe; `latest_only=True` returns flat scalars, no series arrays
- `mcp__ta__get_indicators(symbol, "1d", ["rsi","macd","ema20","ema50","sma50","sma200","bbands","atr"], latest_only=True)` — same on 1d
- `mcp__ta__get_indicators(symbol, "1w", ["rsi","macd","ema20","ema50","sma50","sma200","bbands","atr"], latest_only=True)` — same on 1w

Each `get_indicators` call returns all 8 indicators in a single response, so the TA fan-out is 1 + 3 = **4 TA calls per candidate**. With `latest_only=True` the response is a flat dict of scalars (e.g. `{"rsi": 36.32, "macd": -0.52, "signal": -0.24, "hist": 1.64, "ema20": 85.47, ...}`) — no 200-element series arrays in Claude's context.

**Response key reference for `latest_only=True`:** simple indicators (`rsi`, `ema20`, `ema50`, `sma50`, `sma200`, `atr`) → single float. Compound indicators are still flat scalars at the response level: `macd`, `signal`, `hist` are three separate floats; `lower`, `middle`, `upper` are three separate floats. The assembler's `assemble_ta()` groups them back into the snapshot's compound-key format (`{"macd","signal","histogram"}` / `{"lower","middle","upper"}`).

**Rounding:** the assembler's `round_ta()` uses 3 significant figures (not 2 decimal places) to preserve small values like MACD histogram (`-0.00291` stays meaningful instead of rounding to `0.00`).

Build `per_asset[symbol].ta` with the actual server field names — see §Snapshot Assembly Detail below for the exact dict shape.

**Per-symbol failure handling:** if any TA call returns `{"status": "error", ...}` or `{"status": "rate_limited", ...}`, record `per_asset[symbol].ta = {<partial fields>, "error": "<reason>"}` and **continue** to the next phase for this candidate. Do **not** retry. Do **not** abort the run. Per-candidate data gaps are acceptable; one missing reading does not invalidate the snapshot.

### Phase 4b — On-chain per candidate (DeFiLlama-primary + CoinMetrics-secondary)

Call **all four** on-chain MCP tools by exact name — three DeFiLlama (always-on primary) + CoinMetrics community (free secondary, fast-fails for unsupported tickers). **DeFiLlama tools are NEVER optional** — null-with-reason is a data-gap signal, not a justification for omission. Compliance is mechanically enforced by [tests/unit/test_skills_compliance.py](../../../tests/unit/test_skills_compliance.py), which auto-fires the moment this SKILL.md exists.

Alchemy was removed from the on-chain stack in the 2026-04-28 provider-rationalization decision (deep-mode pagination at scale was structurally too slow — 460-request worst case per ETH call; only covered 5 EVM tickers). The `OnChainProvider` abstract base class + `CompositeOnChainProvider` are preserved as the extensibility seam for future paid-tier additions (Glassnode, Dune, Alchemy re-add, etc.).

- `mcp__onchain__get_network_metrics(symbol, window_days=7)` — CoinMetrics community keyless. Three response shapes: success → keep `data`; `tier_unavailable` (e.g. SOL — community tier doesn't include it) or `unknown_slug` (alts) → keep the reason; transport error → keep the reason.
- `mcp__onchain__get_chain_tvl(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, current_tvl, pct_change, ...}` for chains in the DeFiLlama map (Bitcoin, Ethereum, Solana, BSC, etc.); null-with-reason `not_a_defi_chain` for unmapped tickers (e.g. XRP, DOGE).
- `mcp__onchain__get_dex_volume(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, total_volume, latest_24h, pct_change_vs_window_start, ...}`. Surfaces trading-activity spikes across the chain ecosystem.
- `mcp__onchain__get_stablecoin_supply(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, current_supply_usd, net_flow, pct_change, ...}`. Captures capital flow into/out of the chain ecosystem (stablecoin minting/burning).

Build the merged `onchain` dict with a tool-named sub-key for each call:

```python
per_asset[symbol].onchain = {
    "network_metrics":          <data | None>,   # CoinMetrics
    "network_metrics_reason":   <reason | None>,
    "chain_tvl":                <data | None>,   # DeFiLlama
    "chain_tvl_reason":         <reason | None>,
    "dex_volume":               <data | None>,   # DeFiLlama
    "dex_volume_reason":        <reason | None>,
    "stablecoin_supply":        <data | None>,   # DeFiLlama
    "stablecoin_supply_reason": <reason | None>,
}
```

**All eight sub-keys MUST be present for every candidate** (four data sub-keys + four paired reason sub-keys), even when the data is None and the reason captures why. The smoke test grep-verifies sub-key presence across top-12; silently dropping a tool fails verification.

**Per-tool error handling:** if any individual tool returns `{"status": "error", ...}` (transport failure, not null-with-reason), record the reason in the matching `<tool>_reason` sub-key with `data` set to None, and continue to the next tool. Do **not** retry. Do **not** abort the run.

### Phase 4c — Derivs per candidate

Call all three derivs MCP tools (liquidations skipped — always returns `binance_historical_liquidations_require_auth`):

- `mcp__derivs__get_funding_rate(symbol)` — Binance Futures public. Returns the funding-rate history (default `history_limit=30`); the latest entry carries `funding_rate` and `mark_price`.
- `mcp__derivs__get_open_interest(symbol)` — open-interest history. Trend signal for derivatives positioning.
- `mcp__derivs__get_long_short_ratio(symbol)` — long-vs-short positioning ratio. Sentiment signal.

Store only the **latest entry** from each derivs series (not the full 30-row history) to keep snapshot size manageable. ``liquidations`` is always a known data gap — record as ``null`` with reason ``"binance_historical_liquidations_require_auth"``.

Build the merged `derivatives` dict mirroring the on-chain shape:

```python
per_asset[symbol].derivatives = {
    "funding_rate":             <data | None>,
    "funding_rate_reason":      <reason | None>,
    "open_interest":            <data | None>,
    "open_interest_reason":     <reason | None>,
    "long_short_ratio":         <data | None>,
    "long_short_ratio_reason":  <reason | None>,
    "liquidations":             <data | None>,
    "liquidations_reason":      <reason | None>,
}
```

Per-tool failure handling: same rules as Phase 4b — record the reason, continue, no retry, no abort. Spot-only symbols with no perp listing typically return `not_supported`.

### Phase 4d — News per candidate

Call both per-candidate news tools:

- `mcp__news__get_recent_news(symbol)` — RSS-feed and crypto-news aggregation. Returns recent headlines + content snippets relevant to the symbol.
- `mcp__news__get_social_sentiment(symbol)` — Reddit (and similar) sentiment scoring. Requires Reddit API credentials in `.env`; returns `missing_credentials` if absent.

Build the merged `news_sentiment` dict:

```python
per_asset[symbol].news_sentiment = {
    "recent_news":              <data | None>,
    "recent_news_reason":       <reason | None>,
    "social_sentiment":         <data | None>,
    "social_sentiment_reason":  <reason | None>,
}
```

Per-tool failure handling: same rules as 4b/4c — record the reason, continue. News-API rate limits during the per-candidate loop are recorded per candidate; the fan-out doesn't abort.

## Phase 5 — Assemble + write snapshot

Capture the end timestamp and compute duration:

```bash
uv run python -c "from datetime import datetime, UTC; print(datetime.now(UTC).isoformat())"
```

Compute `duration_seconds` as `end_ts - start_ts` in seconds (float).

Emit `caimts-analyze:assembly` with detail `"assembling snapshot for K candidates"` where `K` is the actual candidate count.

**Build the snapshot dict using the assembler module** (`src/caimts/snapshots/assembler.py`).  Do NOT construct the dict manually — field-name drift, rounding mistakes, and missing null-with-reason keys were the #1 cause of validation failures in early runs.  The assembler was created specifically to eliminate that class of bug.

**Preferred path: use the `scripts/run_deep_scan.py` orchestrator.** When available, a single invocation handles the full Phase 4 fan-out + Phase 5 assembly + write:

```bash
uv run python scripts/run_deep_scan.py
```

If the orchestrator is unavailable or the AI must assemble manually, write a temporary Python script (use the Write tool) that imports the assembler + writer **in-process** — do NOT pipe JSON through stdout (Windows PowerShell defaults to UTF-16-LE, which breaks JSON parsing). The script should construct the Snapshot pydantic model directly and call the atomic writer:

```python
# _assemble_and_write.py (temporary, written by Write tool)
from caimts.snapshots.assembler import assemble_per_asset_responses, assemble_snapshot_dict
from caimts.common.models import Snapshot
from caimts.snapshots.writer import write as write_snapshot

per_asset = {}
for candidate in cands:
    symbol = candidate["symbol"]
    _, per_asset[symbol] = assemble_per_asset_responses(symbol, {
        "market_summary":     <market_summary_envelope>,
        "indicators_4h":      <indicators_4h_envelope>,
        "indicators_1d":      <indicators_1d_envelope>,
        "indicators_1w":      <indicators_1w_envelope>,
        "network_metrics":    <network_metrics_envelope>,
        "chain_tvl":          <chain_tvl_envelope>,
        "dex_volume":         <dex_volume_envelope>,
        "stablecoin_supply":  <stablecoin_supply_envelope>,
        "funding_rate":       <funding_rate_envelope>,
        "open_interest":      <open_interest_envelope>,
        "long_short_ratio":   <long_short_ratio_envelope>,
        "recent_news":        <recent_news_envelope>,
        "social_sentiment":   <social_sentiment_envelope>,
    })

snapshot_dict = assemble_snapshot_dict(
    scan_id=scan_id,
    mode="deep",
    timestamp=start_ts,
    duration_seconds=duration,
    watchlist=watchlist_symbols,
    watchlist_version=watchlist_version,
    prescreen_scores=scores,
    candidates=candidate_symbols,
    per_asset=per_asset,
    market_pulse_summary=market_pulse_summary,
)

# Write via pydantic model — in-process, no stdout piping
model = Snapshot(**snapshot_dict)
path = write_snapshot(model)
print("SNAPSHOT_PATH:" + str(path))
```

Then execute with:

```bash
uv run python _assemble_and_write.py
```

Capture the `SNAPSHOT_PATH:...` line from stdout for the final chat output.

**What the assembler handles** (no manual dict construction needed):

- TA value rounding via `round_ta()` (3 significant figures — preserves small MACD/ATR values that 2-decimal-place rounding destroyed)
- `get_indicators` flat-key to compound-key expansion (macd/signal/hist → `{"macd","signal","histogram"}`; lower/middle/upper → `{"lower","middle","upper"}`)
- `get_indicators` server-side key `"hist"` → snapshot key `"histogram"`
- Tool-keyed onchain merge with all 8 sub-keys (4 data + 4 paired `_reason`) always present
- Derivatives latest-entry extraction from 30-row series arrays
- Liquidations always `null` with reason `"binance_historical_liquidations_require_auth"`
- `run_metadata` structure (skill_id, version, duration, null token estimate, empty mcp_versions)

Field discipline (enforced by the assembler):

- `mode` MUST be the string `"deep"` (NOT `"DEEP"`, NOT the enum object).
- `candidates` is **non-empty** in deep mode (the top-N from prescreen).
- `signals_generated` MUST be empty list `[]`, not null.
- All four nullable AssetSnapshot fields are dict-populated for every candidate.
- Field name: `per_asset[symbol].derivatives` (NOT `derivs`).

Call `mcp__analyst__write_snapshot(snapshot_dict)`. Emit `caimts-analyze:snapshot` with detail `"writing snapshot"`.

**Error handling:**

- On `{"status": "error", "reason": "validation_failed", "errors": [...]}` — abort the chat response. Surface the validation errors verbatim in chat (they identify exactly which field broke). Per NFR-002: no snapshot reaches archive without a valid envelope; the chat output also aborts.
- On any other error envelope (e.g., `{"status": "error", "reason": "OSError"}`) — same loud-fail. Surface the reason and stop.
- On success: capture `data.path` for the final user-facing output.

## Final user-facing output

Render in chat exactly one line:

```
Deep-mode snapshot written to <data.path from Phase 5>
```

That's the entire deliverable. **No briefing. No signals. No multi-source reasoning.** The user inspects the snapshot file at the given path, confirms top-3 completeness, and can later invoke STORY-011b's synthesis-extended `/caimts-analyze` (when that ships) for actual signal output.

## STOP HERE

Do **not** emit signals. Do **not** write to the journal. Do **not** call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`. Do **not** render multi-source reasoning chains. The synthesis prompt is STORY-011b's deliverable, not v1's.

Do **not** retry the workflow if any phase failed — the user can re-invoke `/caimts-analyze` themselves. Do **not** continue past the snapshot path even if the user's earlier message hinted at wanting signals or a briefing summary.

This is the entire deliverable. Stop.
