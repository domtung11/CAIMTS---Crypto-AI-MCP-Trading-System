---
name: caimts-quick
description: Daily market-pulse briefing for the CAIMTS crypto watchlist — cheap-mode scan that ranks the watchlist, fetches TA + light enrichment (top-5 funding rate, top-3 on-chain pulse via CoinMetrics network metrics + DeFiLlama chain TVL + DEX volume + stablecoin supply), synthesizes a natural-language briefing covering overall posture / noteworthy assets / anomalies, and persists a `mode="quick"` snapshot. Use when the user asks for a quick market pulse, daily briefing, or invokes `/caimts-quick`. Token budget ≤10% of Max 5x session. No signals, no journal writes.
---

# /caimts-quick — Daily Market Pulse (Cheap Mode)

Produce a concise natural-language market briefing on the CAIMTS watchlist plus a `mode="quick"` snapshot persisted to `docs/snapshots/`. Token budget ≤ 10% of one Claude Max 5x session (NFR-005). Architecture: §Component 5a.

## CHEAP MODE — DO NOT ESCALATE

This is the cheap-mode pulse skill. The deliverable is a natural-language briefing plus a `mode="quick"` snapshot. **You MUST NOT:**

- call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`
- write to the signal journal (`docs/journal/signals.jsonl`)
- run `/caimts-analyze` or any deep-mode flow
- fetch additional data beyond the documented Phase 1-4 calls below
- call `mcp__news__*` tools — cheap mode skips news to stay strictly within architecture spec
- retry failed phases — surface the error and stop

If the user wants signals, they will invoke `/caimts-analyze` separately.

## Outputs

At the end of the run, the user sees in chat:

1. A markdown briefing with three sections — **Overall Posture**, **Noteworthy Assets**, **Anomalies**
2. A trailing line: `Snapshot written to <path>`

The skill takes no arguments — invoke as `/caimts-quick`.

## Progress emission

Between each phase, emit one structured progress line via Bash:

```bash
uv run python -c "from caimts.common.progress import emit; emit('caimts-quick:<phase>', '<detail>')"
```

The 6 emit phases (unstepped per [progress.py](../../../src/caimts/common/progress.py) module docstring): `start`, `prescreen`, `ta-fanout`, `enrichment`, `synthesis`, `snapshot`. Unstepped (vs `caimts-quick/n-of-6`) because Phase 4's per-symbol fan-out branches by data availability — step counting would be misleading.

## Phase 1 — Load watchlist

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
5. Emit `caimts-quick:start` with detail `"watchlist=N symbols, scan_id=<8hex>"`

If the envelope is `{"status": "error", ...}`, surface the `reason` in chat and stop. Do not retry.

## Phase 2 — Pre-screen rank

1. Call `mcp__analyst__prescreen_rank(top_n=N)` where `N = len(symbols)` from Phase 1 — full ranked list because cheap mode comments on every asset, not just the top-N
2. Save `data.candidates` (list of `{symbol, score, reason}`) and `data.scores` (dict `{symbol: score}`)
3. Emit `caimts-quick:prescreen` with detail `"ranking N symbols"`

If the envelope is `error`, surface the reason and stop.

## Phase 3 — TA fan-out (every symbol)

For **each** symbol in the watchlist, in series:

1. Call `mcp__ta__get_market_summary(symbol)` → save `last`, `percentage_24h`, `quote_volume` from `data` (these are the actual field names returned by `caimts.mcp_servers.ta.server.get_market_summary` — `percentage` and `quoteVolume` are NOT what the server returns)
2. Call `mcp__ta__get_indicators(symbol, "4h", ["rsi"])` → save `data.rsi.latest` as `rsi_4h_latest` (may be `None` if the indicator failed to compute)

Build `per_asset[symbol].ta = {"last": ..., "percentage_24h": ..., "quote_volume": ..., "rsi_4h_latest": ...}` for each symbol.

**Per-symbol failure handling:** if either call returns `{"status": "error", ...}` or `{"status": "rate_limited", ...}`, record `per_asset[symbol].ta = {<partial fields>, "error": "<reason>"}` and **continue** to the next symbol. Do **not** retry. Do **not** abort the run. Per-symbol data gaps are acceptable; one missing reading does not invalidate the briefing.

Emit `caimts-quick:ta-fanout` with detail `"market summary + RSI for N symbols"`.

## Phase 4 — Optional enrichment within budget

**Top-5 funding rate.** Sort `data.scores` from Phase 2 descending. For the top-5 symbols (or fewer if `len(watchlist) < 5`):

1. Call `mcp__derivs__get_funding_rate(symbol)` (default `history_limit=30`)
2. From the latest entry in `data` (the response is a list ordered chronologically, latest last), take `funding_rate` and `mark_price`
3. Set `per_asset[symbol].derivatives = {"funding_rate_latest": <float>, "mark_price": <float>}`

Symbols outside the top-5: leave `per_asset[symbol].derivatives = None` (the AssetSnapshot default).

**Top-3 on-chain pulse.** From the same sorted list, take the top-3 symbols. For each, call **four** on-chain MCP tools and merge the results into `per_asset[symbol].onchain` keyed by tool name:

1. `mcp__onchain__get_network_metrics(symbol, window_days=1)` — CoinMetrics keyless. Three response shapes: success → keep `data`; `tier_unavailable` (e.g. SOL — community tier doesn't include it) or `unknown_slug` (alts) → keep the reason; transport error → keep the reason.
2. `mcp__onchain__get_chain_tvl(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, current_tvl, pct_change, ...}` for chains in the DeFiLlama map (Bitcoin, Ethereum, Solana, BSC, etc.); null-with-reason `not_a_defi_chain` for unmapped tickers.
3. `mcp__onchain__get_dex_volume(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, total_volume, latest_24h, pct_change_vs_window_start, ...}`.
4. `mcp__onchain__get_stablecoin_supply(symbol, window_days=7)` — DeFiLlama keyless. Returns `{chain, current_supply_usd, net_flow, pct_change, ...}`.

Build the merged `onchain` dict with a tool-named sub-key for each call:

```python
per_asset[symbol].onchain = {
    "network_metrics":      <data | None>,
    "network_metrics_reason": <reason | None>,    # populated only when data is None
    "chain_tvl":            <data | None>,
    "chain_tvl_reason":     <reason | None>,
    "dex_volume":           <data | None>,
    "dex_volume_reason":    <reason | None>,
    "stablecoin_supply":    <data | None>,
    "stablecoin_supply_reason": <reason | None>,
}
```

If **all four** sub-tools returned None data (extreme edge case — symbol uncovered by every provider), set `per_asset[symbol].onchain = None` to keep the snapshot lean.

Symbols outside the top-3: leave `per_asset[symbol].onchain = None`.

**Per-tool error handling:** if any individual tool returns `{"status": "error", ...}` (transport failure, not null-with-reason), record the reason in the matching `<tool>_reason` sub-key and continue to the next tool. Do **not** retry. Do **not** abort the run.

Emit `caimts-quick:enrichment` with detail `"funding on top-5, network metrics + chain TVL + DEX volume + stablecoin supply on top-3"`.

## Phase 5 — Synthesize the briefing

Compose a markdown briefing using **only** the data gathered in Phases 1-4. Three sections, in this order:

### Overall Posture (1-3 sentences)

The tone of the watchlist as a whole — risk-on or risk-off? Use prescreen scores, the aggregate of 24h `percentage_24h` values, any visible funding-rate sign or RSI cluster, and the on-chain macro state for top-3 (TVL trend, DEX-volume trend, stablecoin-flow direction across the chains touched). Ground every claim in the data; do not invent narrative.

### Noteworthy Assets (3-6 bullets, one per asset)

An asset is "noteworthy" if **at least one** of:

- prescreen score `> 0.6`
- `|percentage_24h| > 5%` (24h move)
- RSI extreme: `< 30` (oversold) or `> 70` (overbought)
- funding-rate sign anomaly (e.g., positive funding on a falling asset, or vice versa)
- network-metrics anomaly (active addresses or tx count visibly off-baseline)
- chain TVL move `|pct_change| > 5%` over 7 days (chain-health shift)
- DEX volume `|pct_change_vs_window_start| > 25%` (trading activity spike)
- stablecoin net flow magnitude > $100M (capital flow into/out of chain ecosystem)

One bullet per noteworthy asset. One short sentence each, citing the qualifying signal(s).

### Anomalies (0-3 bullets)

Things that don't fit the overall posture — funding flips against the trend, on-chain divergence from price, TVL falling while DEX volume rises (or vice versa), stablecoin flowing OUT of a chain whose price is rising, mismatch between prescreen ranking and actual price action. **Skip this section entirely if nothing qualifies** — don't manufacture anomalies for completeness.

**Length budget: 200-400 words across all three sections.** This is a pulse briefing, not a research report. The deep-mode skill (`/caimts-analyze`) exists for research.

Emit `caimts-quick:synthesis` with detail `"composing briefing"`.

## Phase 6 — Assemble + write snapshot

Capture the end timestamp and compute duration:

```bash
uv run python -c "from datetime import datetime, UTC; print(datetime.now(UTC).isoformat())"
```

Compute `duration_seconds` as `end_ts - start_ts` in seconds (float).

Build the snapshot dict. Field names are exact — `Snapshot` and `AssetSnapshot` use `extra="forbid"`, so any drift fails loud at `write_snapshot`:

```python
snapshot_dict = {
    "schema_version": "1.0",
    "scan_id": "<UUID v4 from Phase 1>",
    "mode": "quick",
    "timestamp": "<start ISO-8601 UTC from Phase 1>",
    "duration_seconds": <float>,
    "watchlist": [<symbols from Phase 1>],
    "watchlist_version": "<data.version from Phase 1>",
    "prescreen_scores": {<data.scores from Phase 2>},
    "candidates": [],
    "per_asset": {
        "<symbol>": {
            "ta": {
                "last": <float>,
                "percentage_24h": <float>,
                "quote_volume": <float>,
                "rsi_4h_latest": <float | null>,
            },
            "onchain": {                              # tool-keyed merge for top-3 by prescreen; null otherwise
                "network_metrics":          <dict | null>,
                "network_metrics_reason":   <str | null>,
                "chain_tvl":                <dict | null>,
                "chain_tvl_reason":         <str | null>,
                "dex_volume":               <dict | null>,
                "dex_volume_reason":        <str | null>,
                "stablecoin_supply":        <dict | null>,
                "stablecoin_supply_reason": <str | null>,
            },                                          # OR null when symbol is outside top-3 OR all 4 tools returned None
            "derivatives": <dict | null>,
            "news_sentiment": null,
        },
        ...one entry per watchlist symbol...
    },
    "signals_generated": [],
    "run_metadata": {
        "skill_id": "caimts-quick",
        "skill_version": "1.0",
        "duration_seconds": <float>,
        "token_spend_estimate_pct": null,
        "mcp_versions": {},
    },
    "market_pulse_summary": "<the briefing markdown from Phase 5>",
}
```

Field discipline:

- `mode` MUST be the string `"quick"` (not `"QUICK"`, not the enum object). The Snapshot model uses `use_enum_values=True`.
- `candidates` and `signals_generated` MUST be empty lists `[]`, not `null` — they're typed `list[str]` on the model, not optional.
- `news_sentiment` MUST be `null` for every symbol — cheap mode does not call any news MCP tool.
- `per_asset[symbol].derivatives` is the field name (NOT `derivs`). The field name is `derivatives` in the AssetSnapshot model.

Call `mcp__analyst__write_snapshot(snapshot_dict)`. Emit `caimts-quick:snapshot` with detail `"writing snapshot"`.

**Error handling:**

- On `{"status": "error", "reason": "validation_failed", "errors": [...]}` — abort the chat response. Do **not** render the briefing. Surface the validation errors verbatim in chat (they identify exactly which field broke). Per NFR-002: no briefing reaches the user without a corresponding archive entry.
- On any other error envelope (e.g., `{"status": "error", "reason": "OSError"}`) — same loud-fail. Surface the reason and stop.
- On success: capture `data.path` for the final user-facing output.

## Final user-facing output

Render in chat, in this order:

1. The briefing markdown from Phase 5 (the three-section briefing — Overall Posture / Noteworthy Assets / Anomalies)
2. A trailing line:
   ```
   Snapshot written to <data.path from Phase 6>
   ```

That's the entire deliverable. The user reads the briefing in chat, optionally inspects the snapshot file, and decides whether to deep-dive on any flagged asset via `/caimts-analyze` later.

## STOP HERE

Do **not** pivot to deep-mode tools. Do **not** call `validate_signal`, `write_signal`, or any journal writer. Do **not** retry the workflow if any phase failed — the user can re-invoke `/caimts-quick` themselves. Do **not** continue past the snapshot path even if the user's earlier message hinted at wanting more.

This is the entire deliverable. Stop.
