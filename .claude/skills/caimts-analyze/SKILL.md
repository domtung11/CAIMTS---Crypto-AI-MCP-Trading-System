---
name: caimts-analyze
description: Deep-mode multi-source crypto market scan for the CAIMTS watchlist — orchestrates a per-candidate fan-out across TA + on-chain (DeFiLlama primary + CoinMetrics free secondary) + derivatives + news for the top-12 prescreened candidates, reasons across all 4 sources per candidate, emits high-conviction swing-trade signals (confidence ≥ 0.70, both long and short), validates and journals them, and persists a `mode="deep"` snapshot with signal IDs. Use when the user invokes `/caimts-analyze` for a deep multi-source market analysis. Token budget ≤40% of Max 5x session.
---

# /caimts-analyze — Deep-Mode Multi-Source Scan with Signal Emission

Produce a `mode="deep"` market snapshot persisted to `docs/snapshots/`, assembled from a per-candidate fan-out across TA + on-chain (DeFiLlama primary + CoinMetrics free secondary) + derivatives + news for the top-12 prescreened candidates. **Then reason across all 4 sources per candidate, emit high-conviction swing-trade signals (confidence ≥ 0.70, both long and short), validate them, write them to the journal, and render them in chat as structured markdown.** Token budget ≤ 40% of one Claude Max 5x session (NFR-005). Architecture: §Component 5b.

## WORKFLOW — 3 STEPS, NO EXCEPTIONS

This is the production deep-mode skill. There is exactly ONE correct path. Do not deviate. Do not manually call MCP tools — the orchestrator handles all 156 data calls automatically in ~60s.

### Step 1 — Data gathering (one command)

```bash
uv run python scripts/run_deep_scan.py --output-summary _deep_summary.json
```

This single command runs Phases 1-5: load watchlist, prescreen top-12, fetch trending topics, fan-out across 12 candidates (TA × 4 + onchain × 4 + derivs × 3 + news × 2 per candidate = 156 calls), assemble per-asset dicts, write the v1 snapshot, and output a compact per-candidate summary file (~200 bytes/candidate) for AI reasoning.

If the command fails (non-zero exit), surface the stderr and stop.

### Step 2 — AI reasoning + signal construction

Read `_deep_summary.json`. It contains compact per-candidate data: RSI (4h/1d/1w), MACD histogram, EMA alignment, BB position, ATR%, on-chain key metrics, funding rate, LS ratio, sentiment score.

For each candidate, reason across all 4 sources. **Consider both long AND short setups.** Construct signal dicts for every candidate where confidence ≥ 0.70. (See §SIGNAL CONSTRUCTION below for format.)

Build a `_signals.json` file containing a JSON array of signal dicts. Do NOT call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal` — the orchestrator handles those in Step 3.

### Step 3 — Signal finalization (one command)

```bash
uv run python scripts/run_deep_scan.py --signals-file _signals.json
```

This command validates each signal via `validate_signal`, writes valid signals to the journal via `write_signal`, loads the v1 snapshot, and rewrites it with `signals_generated=[signal_ids]`.

If validation fails for any signal, the orchestrator skips it and logs the errors. Surface those in chat.

### Cleanup

After the scan is complete, delete the temp files:

```bash
Remove-Item _deep_summary.json, _signals.json -ErrorAction SilentlyContinue
```

---

## ON-CHAIN COVERAGE

The orchestrator calls all four on-chain MCP tools per candidate. These are NEVER optional:

- `mcp__onchain__get_network_metrics` — CoinMetrics (keyless, community tier)
- `mcp__onchain__get_chain_tvl` — DeFiLlama (keyless)
- `mcp__onchain__get_dex_volume` — DeFiLlama (keyless)
- `mcp__onchain__get_stablecoin_supply` — DeFiLlama (keyless)

Null-with-reason is a data-gap signal, not a justification for omission. The compact summary includes `network_metrics`, `chain_tvl_pct`, `dex_volume_pct`, and `stablecoin_flow_m` — cite every one that has data in your reasoning.

---

## BOUNDARY RULES

**You MUST NOT:**
- manually call MCP tools for data gathering — the orchestrator does Phases 1-5
- call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal` directly — the orchestrator does Phases 7-8
- write temporary Python scripts for snapshot assembly — the orchestrator handles that
- emit signals with confidence < 0.70
- emit longs only — shorts must be considered for every candidate
- cite a data source you didn't actually see in the summary file
- retry failed steps — surface the error and stop
- run multiple orchestrator invocations — one `--output-summary`, one `--signals-file`, exactly two total

**On-chain reasoning MUST reference all four sub-panels.** The compact summary includes `network_metrics`, `chain_tvl_pct`, `dex_volume_pct`, and `stablecoin_flow_m` — cite every one that has data (or note the null-with-reason gap).

---

## SIGNAL CONSTRUCTION (Step 2 detail)

For each candidate where confidence ≥ 0.70, the signal dict must match the `Signal` schema:

```python
{
    "schema_version": "1.0",
    "signal_id": "<fresh UUID v4>",
    "timestamp": "<ISO-8601 UTC now>",
    "symbol": "<symbol>",
    "direction": "long" | "short",
    "execution_venue": "spot" if direction == "long" else "futures-required",
    "timeframe": "1d",
    "entry_zone": {"low": <float>, "high": <float>},
    "stop_loss": <float>,
    "take_profit_targets": [<tp1>, <tp2>],
    "confidence": <float 0.0-1.0>,
    "reasoning_by_source": {
        "ta": "<2-4 sentences citing specific RSI, MACD, EMA, BB, ATR values>",
        "onchain": "<2-4 sentences citing ALL FOUR sub-panels. Note null-with-reason gaps explicitly.>",
        "derivs": "<2-4 sentences citing funding_rate, long_short_ratio, open_interest>",
        "news": "<1-3 sentences citing sentiment score and headlines if available. Note gaps.>"
    },
    "synthesis": "<3-5 sentence trade thesis weaving all sources. Start with direction. Acknowledge contrary evidence. Conclude with the core bet.>",
    "data_sources_used": ["ta", "onchain", "derivatives", "news"],
    "data_gaps": ["<reason strings for null-with-reason panels>"]
}
```

**Confidence ladder:**
- 0.90+: Multiple sources in strong agreement, clear extreme readings, multi-timeframe confirmation. Rare.
- 0.80–0.89: 3-4 sources agree, one source neutral or mildly contrary. Strong setup.
- 0.70–0.79: 2-3 sources agree, some ambiguity but overall tilt is clear. Emit-able.
- 0.55–0.69: Interesting but insufficient convergence. Goes into "noteworthy mentions."
- <0.55: No clear edge. Skip.

**Entry / stop / targets:** Derive from TA — use BB bands + ATR. Entry zone ≤3% wide for majors, ≤5% for alts. Stop = 1-2× ATR beyond zone edge. 2 take-profit levels with R:R ≥ 1.5:1.

**`reasoning_by_source.onchain` MUST cite all four sub-panels** — network_metrics + chain_tvl + dex_volume + stablecoin_supply. If a sub-panel is null-with-reason, acknowledge the gap explicitly. Dropping a DeFiLlama signal is a defect.

---

## CHAT OUTPUT (FR-009)

### If 1+ signals emitted:

For each signal:

```
## {SYMBOL} — {DIRECTION.uppercase()}
**Confidence:** {confidence} | **Venue:** {execution_venue} | **Timeframe:** {timeframe}
**Signal ID:** `{signal_id}`

### Entry & Risk
- **Entry zone:** {low} – {high}
- **Stop loss:** {stop_loss}
- **Take profit:** {tp1} / {tp2}

### Reasoning by source
**TA:** {reasoning_by_source.ta}

**On-chain:** {reasoning_by_source.onchain}

**Derivatives:** {reasoning_by_source.derivs}

**News/Sentiment:** {reasoning_by_source.news}

### Synthesis
{synthesis}

### Data gaps
{bullets, or "None"}

---
```

Then footer:

```
## Scan complete — {K} signal(s) emitted
**Watchlist:** {N} symbols → {K} candidates analyzed
**Artifacts:**
- Signals: {K} written to `docs/journal/signals.jsonl`
- Snapshot: `{path}`
```

### If zero signals:

```
## Deep-mode scan complete — no signals this run
Scanned {K} candidates across TA + on-chain + derivatives + news. No setups cleared ≥ 0.70 threshold.

### Noteworthy mentions
- **{symbol} ({confidence}):** {one-line summary of what was close}

**Artifacts:**
- Signals: 0 written to journal
- Snapshot: `{path}`
```

---

## STOP HERE

The scan is complete after Step 3 + cleanup. Do not retry. Do not pivot to other skills. Do not offer to re-run. The user has their signals (or zero-signal summary), their snapshot path, and their journal entries. That is the entire deliverable.
