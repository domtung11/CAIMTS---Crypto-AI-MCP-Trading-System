# STORY-011a: Deep-Mode Orchestration + Snapshot Assembly

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 5
**Status:** Not Started
**Assigned To:** Solo
**Created:** 2026-04-27
**Sprint:** 6 (2026-07-02 → 2026-07-16)

---

## User Story

As **a CAIMTS developer building toward the deep-mode signal engine**
I want **the deep-mode skill's orchestration and snapshot pipeline working end-to-end without signal emission yet**
So that **I can verify the 4-source data fan-out, all-six-on-chain coverage, and snapshot assembly are correct before STORY-011b layers on the hardest prompt-engineering work — multi-source reasoning and signal emission**.

---

## Description

### Background

STORY-011 was originally a single 10-point story. During sprint planning it was deliberately split into 011a + 011b ([sprint-plan-caimts-2026-04-22.md:664-673](../sprint-plan-caimts-2026-04-22.md)):

> "Why single-story sprint: Deliberately focused — the deep-mode skill is the crown jewel and 011a is the half where plumbing correctness matters most. Ship light, verify thoroughly."

> "The split into 011a + 011b means 011a validates the plumbing first, so 011b focuses purely on reasoning quality."

011a is the project's **second** user-invocable Claude Code skill (after STORY-010's [`caimts-quick`](../../.claude/skills/caimts-quick/SKILL.md)) and the **largest mechanical surface so far**: the per-candidate fan-out of 12 candidates × (TA + on-chain × 6 + derivs × 4 + news × 2) plus a one-time market-wide trending-topics call. The story doc [`STORY-010.md`](STORY-010.md) is the explicit pattern template (sprint plan: "Use STORY-010 (cheap-mode skill) as a pattern template").

What 011a ships:
- A working `.claude/skills/caimts-analyze/SKILL.md` that loads the watchlist, prescreens top-12, fans out across all 4 data sources per candidate using all six on-chain MCP tools per the All-Provider On-Chain Coverage decision, assembles a full `AssetSnapshot` per candidate, and writes a `mode="deep"` snapshot
- Validation that the data pipeline holds together end-to-end at the deep-mode scale (vs cheap mode's selective enrichment)

What 011a deliberately defers to STORY-011b:
- Multi-source reasoning across the 4 sources per candidate (the synthesis prompt)
- Signal emission with `reasoning_by_source` / `synthesis` / `confidence`
- `mcp__analyst__validate_signal` calls
- `mcp__analyst__write_signal` calls and journal writes
- Confidence scoring guidance, both-long-and-short emission, zero-signal "noteworthy mentions" fallback
- Token-spend instrumentation (deferred per §Sprint-plan / Architecture Divergence #5)

Five PRD/architecture anchors constrain the design:

- **FR-018 (Dual-Mode Analysis)** ([prd line 369](../prd-caimts-2026-04-22.md)): deep mode "Calls all 4 data sources per candidate. Reasons across sources. Emits signals (≥0.70 confidence). Writes `mode: 'deep'` snapshot." 011a delivers everything except the signal-emission half, which is owned by 011b.
- **NFR-001 (Progress)** ([prd line 421](../prd-caimts-2026-04-22.md)): structured progress per major phase. The deep-mode skill's run is materially longer than cheap mode (architecture line 1386 estimates ~30 minutes); per-candidate progress lines are critical to the user knowing the run is alive.
- **NFR-002 (Durability)** ([prd line 433](../prd-caimts-2026-04-22.md)): "Signal journal entries and market-snapshot files must be written durably before the chat response is returned." 011a only writes the snapshot (no signals); a `validation_failed` envelope from `write_snapshot` MUST abort the chat response loud-fail.
- **NFR-005 (Token Budget)** ([prd line 490](../prd-caimts-2026-04-22.md)): deep mode ≤ 40% of one Claude Max 5x session — architecture line 1386 estimates ~200K-260K input tokens. The headroom (vs cheap mode's 10%) is spent on richer per-candidate context (3 timeframes × full indicator set, all 6 on-chain tools, all 4 derivs tools, news per asset). Top-N stays at 12 by default.
- **All-Provider On-Chain Coverage** ([architecture decision log + sprint plan](../architecture-caimts-2026-04-22.md)): per-candidate on-chain fan-out MUST call all six on-chain MCP tools by name. The decision was triggered by STORY-010's smoke surfacing the original cheap-mode-v1 omission of all DeFiLlama tools. Compliance is mechanically enforced by [`tests/unit/test_skills_compliance.py:119-147`](../../tests/unit/test_skills_compliance.py), which already has parametrized tests scaffolded for `caimts-analyze` that auto-fire the moment the SKILL.md lands.

The architecture's **§Component 5b Deep-Mode Skill** ([architecture lines 326-336](../architecture-caimts-2026-04-22.md)) defines the flow:

> #### 5b. Deep-mode skill: `.claude/skills/caimts-analyze/SKILL.md` (trigger: `/caimts-analyze`)
> **Flow:**
> - Load watchlist
> - Call `analyst.prescreen_rank(watchlist, top_n=12)` → top 12 candidates
> - For each candidate: parallel MCP calls — `ta.get_indicators`, **all on-chain providers (CoinMetrics + Alchemy + DeFiLlama — see All-Provider On-Chain Coverage decision)** including `onchain.get_network_metrics` + `onchain.get_exchange_flows` + `onchain.get_whale_activity` + `onchain.get_chain_tvl` + `onchain.get_dex_volume` + `onchain.get_stablecoin_supply`, `derivs.*`, `news.get_recent_news` + `news.get_social_sentiment`
> - Claude reasons across all 4 sources per candidate, emits signals (confidence ≥ 0.70, both long and short with `execution_venue` tag)
> - Validate signals → `analyst.write_signal` → `analyst.write_snapshot(mode="deep", ...)`
> - Render in chat with progress logs (NFR-001)
>
> **Token budget:** ≤ 40% of Max 5x session (NFR-005).

011a covers the first three bullets and the snapshot-write half of the fourth — everything except the signal-emission portion.

### Scope

**In scope:**
- [`.claude/skills/caimts-analyze/SKILL.md`](../../.claude/skills/caimts-analyze/SKILL.md) — new file; the deliverable. ~250-350 lines of prose-style markdown that Claude reads as instructions when the user types `/caimts-analyze`. Larger than [`caimts-quick/SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md)'s 240 lines because the per-candidate fan-out is wider and the boundary discipline (no signal emission) needs more reinforcement.
- Manual smoke verification recipe (live `/caimts-analyze` on the watchlist → inspect snapshot completeness + REPL round-trip; details in §Verification)
- [`docs/sprint-status.yaml`](../sprint-status.yaml) update — STORY-011a → `status: done`, `actual_points`, `completion_date`, `story_doc: docs/stories/STORY-011a.md`; sprint 6 + aggregate metrics adjusted on smoke completion

**Out of scope:**
- **Multi-source synthesis prompt** — the per-candidate reasoning chain across `ta` + `onchain` + `derivatives` + `news_sentiment` panels — STORY-011b
- **Signal emission** — `Signal` schema construction, `reasoning_by_source` dict, `synthesis` string, `confidence` derivation, both-long-and-short emission with `execution_venue` tag — STORY-011b
- **Validation flow** — `mcp__analyst__validate_signal` calls — STORY-011b
- **Journal writes** — `mcp__analyst__write_signal` and the resulting `signals.jsonl` append — STORY-011b
- **Zero-signal "noteworthy mentions" fallback** — when no candidate clears confidence ≥ 0.70 — STORY-011b
- **Chat-rendered signal markdown** per FR-009 — STORY-011b
- **Token-spend instrumentation** — `run_metadata.token_spend_estimate_pct` set to `null` in v1; helper deferred to STORY-011b where output tokens dominate (the synthesis is the largest single cost). See §Sprint-plan / Architecture Divergence #5 for the rationale update vs STORY-010's "011a is the natural place" expectation.
- **`/caimts-analyze --symbol BTC` argument modes** — single-asset deep mode is a future enhancement; 011a only supports the no-arg full-watchlist invocation
- **Streamlit consumption of `mode="deep"` snapshots** — STORY-016
- **Cheap-mode skill (`/caimts-quick`)** — STORY-010 (already shipped)

### User Flow

Single human-facing flow:

1. User types `/caimts-analyze` in Claude Code chat (no arguments)
2. Claude Code loads `.claude/skills/caimts-analyze/SKILL.md` and treats the body as instructions
3. Claude executes Phases 1-5 (load watchlist → prescreen top-12 → market-wide trending pulse → per-candidate parallel fan-out × 12 → snapshot assembly + write), emitting one structured progress line per major phase plus one per candidate to stderr per NFR-001
4. Final chat response: a single line — `Deep-mode snapshot written to <path>` — and nothing else. **No briefing rendered (cheap mode's output). No signals rendered (STORY-011b's output).** 011a's user-facing output is intentionally minimal because the orchestration-only deliverable is best validated by inspecting the snapshot artifact, not by reading chat text.
5. User inspects the snapshot file at the given path; confirms all 4 sources are populated for top-3 candidates and all sub-keys are present for top-12; reports observed Claude Code session-usage indicator as a sanity check on the 40% target.

---

## Acceptance Criteria

- [ ] **`.claude/skills/caimts-analyze/SKILL.md`** exists at the documented path. v1 is **orchestration-only** — multi-source synthesis, signal emission, journal writes, and `mcp__analyst__validate_signal` / `mcp__analyst__write_signal` calls are explicitly forbidden in this version (deferred to STORY-011b). No other skill files added (this story creates only the deep-mode skill).
- [ ] **Frontmatter** — YAML block in **Claude Code native format** (per STORY-010 §SKILL.md Frontmatter Decisions and Divergence #7): `name: caimts-analyze`, `description: <one-line, includes invocation cues for /caimts-analyze and "deep-mode multi-source scan, orchestration v1 with no signal emission yet">`. Omit `skill_id`, `version`, `module`, `allowed-tools` per the same precedent. Pre-emptively documented as Divergence #6 — do not re-discover during dev-story.
- [ ] **Title + tagline** at top of body — establishes "Deep-Mode Multi-Source Scan (Orchestration v1 — No Signals Yet)"; one-line summary anchored to NFR-005 + architecture §Component 5b.
- [ ] **Boundary statement near top** explicitly forbids escalation: "do NOT call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`; do NOT write to the signal journal; do NOT emit signals in chat; do NOT render multi-source reasoning chains (that's STORY-011b's deliverable, not v1's); do NOT retry failed phases — surface the error and stop". The boundary discipline is structurally different from cheap mode's "do not escalate to deep mode" — deep mode IS the escalated mode, but v1 must stop at the snapshot.
- [ ] **Phase 1 — load watchlist:** body instructs Claude to call `mcp__analyst__get_watchlist()`, store `data.symbols` and `data.version`, generate a fresh `scan_id` (UUID v4), capture start timestamp, abort the chat response with the envelope's `reason` if the envelope is `error`. Same pattern as STORY-010 Phase 1.
- [ ] **Phase 2 — prescreen top-12:** instructs `mcp__analyst__prescreen_rank(top_n=12)` (deep mode ranks the top-12, vs cheap mode's `top_n=len(symbols)` per [architecture line 330](../architecture-caimts-2026-04-22.md)); store `data.candidates` and `data.scores`; abort on `error` envelope. If the watchlist has fewer than 12 symbols, the prescreen returns the smaller set; the per-candidate loop iterates the actual returned count, not a hardcoded 12.
- [ ] **Phase 3 — market-wide trending pulse (one-time):** call `mcp__news__get_trending_topics()` once, before the per-candidate loop. Store the result for inclusion in `Snapshot.market_pulse_summary` (the field where 011b's synthesis later writes a market-wide narrative anchor). On `error` envelope: record the reason but DO NOT abort — trending topics is a nice-to-have for downstream synthesis, not load-bearing for the snapshot itself. Document as §Sprint-plan / Architecture Divergence #4 (architecture line 331 doesn't list this call).
- [ ] **Phase 4 — per-candidate fan-out across all 4 data sources** (interpretation: per-candidate parallel + serial across candidates — see §Sprint-plan / Architecture Divergence #2). For each of the prescreened candidates (up to 12), the body instructs Claude to emit a SINGLE assistant turn containing parallel `tool_use` blocks for the four sources at once. Across the candidates these turns are sequential — not concurrent — because Claude's tool-use loop batches calls per turn but cannot run multiple turns in parallel.
  - **4a — TA per candidate (full architecture spec):** call `mcp__ta__get_market_summary(symbol)` once + `mcp__ta__get_indicators(symbol, timeframe, ["rsi","macd","ema","sma","bb","atr"])` for each of the three timeframes `4h` / `1d` / `1w`. Build `per_asset[symbol].ta` with the actual server field names (`last`, `percentage_24h`, `quote_volume` from `get_market_summary` per [STORY-010 Adjacent Fix #3](STORY-010.md); `<indicator>_<timeframe>_latest` from `get_indicators`). On per-symbol failure (envelope `error` or `rate_limited`), record `per_asset[symbol].ta = {<partial>, "error": "<reason>"}` and **continue** — no retry, no abort. Document call-count divergence from architecture line 1387's ~180-call planning estimate as Divergence #3.
  - **4b — On-chain per candidate (All-Provider Coverage):** call **all six** on-chain MCP tools by exact name — `mcp__onchain__get_network_metrics(symbol, window_days=7)` (CoinMetrics) + `mcp__onchain__get_exchange_flows(symbol, window_days=7)` + `mcp__onchain__get_whale_activity(symbol, window_days=7)` (Alchemy) + `mcp__onchain__get_chain_tvl(symbol, window_days=7)` + `mcp__onchain__get_dex_volume(symbol, window_days=7)` + `mcp__onchain__get_stablecoin_supply(symbol, window_days=7)` (DeFiLlama). `per_asset[symbol].onchain` MUST be a tool-keyed merged dict with paired `<tool>_reason` sub-keys for null-with-reason cases, identical to STORY-010's schema. **DeFiLlama tools are NEVER optional — null-with-reason is a data-gap signal, not justification for omission.** Compliance auto-enforced by [`tests/unit/test_skills_compliance.py:119-147`](../../tests/unit/test_skills_compliance.py); the parametrized deep-mode tests start firing the moment this SKILL.md lands.
  - **4c — Derivs per candidate:** call all four derivs tools — `mcp__derivs__get_funding_rate(symbol)` + `mcp__derivs__get_open_interest(symbol)` + `mcp__derivs__get_long_short_ratio(symbol)` + `mcp__derivs__get_liquidations(symbol)`. Merge into `per_asset[symbol].derivatives` keyed by tool name with paired `<tool>_reason` sub-keys for null-with-reason cases (e.g., a spot-only symbol with no perp listing returns `not_supported`).
  - **4d — News per candidate:** call `mcp__news__get_recent_news(symbol)` + `mcp__news__get_social_sentiment(symbol)` per architecture line 331. Merge into `per_asset[symbol].news_sentiment` keyed by tool name with paired `<tool>_reason` sub-keys. Per-symbol failures recorded; never abort.
- [ ] **Phase 5 — snapshot assembly + write:** body specifies the exact dict shape (template in §Snapshot Assembly Detail). `mode="deep"`, `signals_generated: []` NOT null (STORY-010 Divergence #2 precedent), `candidates: [<top-12 symbols>]` (NOT empty — deep mode emits per-candidate analysis, so the candidates list is non-empty; the field is typed `list[str]`). `run_metadata.token_spend_estimate_pct: null` (deferred to STORY-011b — Divergence #5). `market_pulse_summary` populated from Phase 3's trending-topics result (or null with reason if Phase 3 errored). Call `mcp__analyst__write_snapshot(snapshot_dict)`. On `validation_failed`: abort chat response loud-fail per NFR-002 (no snapshot reaches archive without a valid envelope; the chat output also aborts). On generic error envelope (e.g., `OSError`): same loud-fail.
- [ ] **Final user-facing chat output:** a single line — `Deep-mode snapshot written to <data.path>`. No briefing rendered. No signals rendered. No multi-source reasoning rendered. The minimal output is intentional: 011a's quality is judged by inspecting the snapshot artifact, not the chat text. STORY-011b extends the chat output with rendered signals + synthesis.
- [ ] **Progress emission:** body documents the **unstepped** `caimts-analyze:<phase>` convention (per [progress.py:31-32](../../src/caimts/common/progress.py)) and instructs Claude to invoke `uv run python -c "from caimts.common.progress import emit; emit('caimts-analyze:<phase>', '<detail>')"` via Bash. Required emissions: `start`, `prescreen`, `trending`, `fan-out:<symbol>` (one per candidate; up to 12 total), `assembly`, `snapshot` — 17 max emissions per scan, scaling down with smaller watchlists.
- [ ] **Boundary reinforcement near the bottom of the body** — "STOP HERE. Do not emit signals. Do not write to the journal. Do not call `validate_signal` or `write_signal`. Do not render multi-source reasoning. The synthesis prompt is STORY-011b's deliverable, not v1's. This is the entire deliverable." Reinforces the top boundary after a long body when "what about synthesis?" temptations might surface.
- [ ] **Smoke test scope:** (1) snapshot file exists at `docs/snapshots/{ts}-deep-{8hex}.json` with all 4 nullable sources non-null for top-3 candidates per sprint-plan AC line 310; (2) for each of top-12 (or smaller actual count), every source's required sub-keys are present (even if null-with-reason) — catches silently-dropped tools, especially DeFiLlama whose null-with-reason is the easy thing to "skip"; (3) Python REPL round-trip via `caimts.snapshots.reader.load_latest(SnapshotMode.DEEP)` returns a valid `Snapshot` object that re-validates against the Pydantic model; (4) dev reports observed Claude Code session-usage indicator after run as a subjective sanity-check on the 40% NFR-005 target (real instrumentation deferred per Divergence #5).
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-011a → `status: done`, `actual_points: <n>`, `completion_date: 2026-...`, `story_doc: docs/stories/STORY-011a.md`; sprint 6 metrics adjusted on smoke completion.

---

## Technical Notes

### Components

- **New:** [`.claude/skills/caimts-analyze/SKILL.md`](../../.claude/skills/caimts-analyze/SKILL.md) — the deliverable. Note: the `.claude/skills/caimts-analyze/` directory does not yet exist; this story creates it. Second skill in the project (after `caimts-quick`).
- **Edit:** [`docs/sprint-status.yaml`](../sprint-status.yaml) (per AC 13)
- **Reused (no changes):** the entire MCP substrate plus shared modules. Specifically:
  - [`mcp__analyst__get_watchlist`](../../src/caimts/mcp_servers/analyst/server.py), [`prescreen_rank`](../../src/caimts/mcp_servers/analyst/server.py), [`write_snapshot`](../../src/caimts/mcp_servers/analyst/server.py) — STORY-009
  - [`mcp__ta__get_market_summary`](../../src/caimts/mcp_servers/ta/server.py), [`get_indicators`](../../src/caimts/mcp_servers/ta/server.py) — STORY-002
  - [`mcp__derivs__get_funding_rate`](../../src/caimts/mcp_servers/derivs/server.py), [`get_open_interest`](../../src/caimts/mcp_servers/derivs/server.py), [`get_long_short_ratio`](../../src/caimts/mcp_servers/derivs/server.py), [`get_liquidations`](../../src/caimts/mcp_servers/derivs/server.py) — STORY-004
  - [`mcp__onchain__get_network_metrics`](../../src/caimts/mcp_servers/onchain/server.py) (CoinMetrics, STORY-003c), [`get_exchange_flows`](../../src/caimts/mcp_servers/onchain/server.py) + [`get_whale_activity`](../../src/caimts/mcp_servers/onchain/server.py) (Alchemy, STORY-003d), [`get_chain_tvl`](../../src/caimts/mcp_servers/onchain/server.py) + [`get_dex_volume`](../../src/caimts/mcp_servers/onchain/server.py) + [`get_stablecoin_supply`](../../src/caimts/mcp_servers/onchain/server.py) (DeFiLlama, STORY-003b) — first time all six fire together at scale
  - [`mcp__news__get_recent_news`](../../src/caimts/mcp_servers/news/server.py), [`get_social_sentiment`](../../src/caimts/mcp_servers/news/server.py), [`get_trending_topics`](../../src/caimts/mcp_servers/news/server.py) — STORY-005 (first time the news MCP tools are exercised in any skill — cheap mode skipped news per STORY-010 Divergence #5)
  - [`caimts.common.progress.emit`](../../src/caimts/common/progress.py) — STORY-001 / STORY-012
  - [`caimts.common.models.{Snapshot, AssetSnapshot, SnapshotMode}`](../../src/caimts/common/models.py) — STORY-007 (validated server-side by `write_snapshot` per STORY-009's loud-fail discipline)
  - [`caimts.snapshots.reader.load_latest`](../../src/caimts/snapshots/reader.py) — STORY-014 (used by §Verification's REPL round-trip with `SnapshotMode.DEEP`)
- **No changes required to** [`.mcp.json`](../../.mcp.json) — all 5 MCP servers are already registered.
- **`.gitignore`** — already carved out for `.claude/skills/` per STORY-010 Adjacent Fix; the new `.claude/skills/caimts-analyze/SKILL.md` is git-tracked by inheritance.

### SKILL.md Frontmatter Decisions

**Claude Code native format** per STORY-010 §SKILL.md Frontmatter Decisions and Divergence #7:

```yaml
---
name: caimts-analyze
description: Deep-mode multi-source crypto market scan for the CAIMTS watchlist — orchestrates a per-candidate fan-out across TA + on-chain (CoinMetrics + Alchemy + DeFiLlama) + derivatives + news for the top-12 prescreened candidates, assembles full per-candidate AssetSnapshots, and persists a `mode="deep"` snapshot. v1 is orchestration-only; emits NO signals and writes NO journal entries (deferred to STORY-011b's synthesis layer). Use when the user invokes `/caimts-analyze` for a deep multi-source market analysis. Token budget ≤40% of Max 5x session.
---
```

Decisions copied from STORY-010's precedent (do not re-debate during dev-story):

- **`name: caimts-analyze`** — kebab-case, matches the slash-command (`/caimts-analyze`) and the progress-emission `<skill-id>:<phase>` convention. Single source of truth.
- **`description`** — dense; **explicitly notes "v1 is orchestration-only; emits NO signals"** so Claude reading the description never auto-invokes the skill expecting to deliver signals. Critical for this story because the description IS the contract Claude reads when deciding whether to use the skill.
- **No `skill_id`, no `version`, no `module`, no `allowed-tools`** — same rationale as STORY-010 §SKILL.md Frontmatter Decisions. Pre-emptively documented as Divergence #6 so the dev does not re-discover the BMAD-vs-Claude-Code-native frontmatter mismatch mid-implementation.
- **No `argument-hint`** — `/caimts-analyze` takes no arguments in v1; single-asset (`--symbol BTC`) and other arg modes are explicit out-of-scope.

### SKILL.md Body Structure

The full body the developer writes into the file. Target ~250-350 lines of prose-style markdown. Section ordering (mirrors STORY-010 with deep-mode-specific deltas):

1. **Title + tagline** (1-2 lines) — `# /caimts-analyze — Deep-Mode Multi-Source Scan (Orchestration v1 — No Signals Yet)` + one-line summary anchored to NFR-005 + architecture §Component 5b.
2. **DEEP MODE v1 — DO NOT EMIT SIGNALS** boundary block (top boundary; renamed from cheap mode's "DO NOT ESCALATE")
3. **Outputs** section — what the user sees in chat at end (a single `Snapshot written to <path>` line; no briefing; no signals; no synthesis)
4. **Progress emission** — Bash invocation idiom + 6 phase-name patterns (start, prescreen, trending, fan-out:<symbol>, assembly, snapshot)
5. **Phase 1 — Load watchlist + scan_id** — exact MCP call + scan_id generation + abort condition
6. **Phase 2 — Prescreen top-12** — exact MCP call + retain shape; explicit handling of < 12 candidates
7. **Phase 3 — Market-wide trending pulse (one-time)** — `get_trending_topics` call + non-fatal error handling
8. **Phase 4 — Per-candidate fan-out (parallel within candidate, serial across candidates)** — explicit guidance to emit single assistant turn per candidate with all 4 sources' tool_use blocks; per-source merge schemas; per-tool null-with-reason discipline
9. **Phase 5 — Snapshot assembly + write** — full dict template + write call + abort-on-validation-failure rule
10. **Final user-facing output** — the single-line chat output template
11. **STOP HERE** — boundary reinforcement (bottom boundary)

The body avoids pseudocode in favor of plain English instructions. MCP tool names are referenced literally so Claude binds them unambiguously to the MCP namespace and the compliance test passes by construction.

### Snapshot Assembly Detail

The exact dict the skill assembles in Phase 5, with field-by-field notes for deep mode. Verified against [`Snapshot`](../../src/caimts/common/models.py:98) and [`AssetSnapshot`](../../src/caimts/common/models.py:82) Pydantic models — both have `extra="forbid"`, so any drift fails loud at `write_snapshot`:

```python
snapshot_dict = {
    "schema_version": "1.0",
    "scan_id": "<fresh UUID v4 from Phase 1>",
    "mode": "deep",                     # SnapshotMode.DEEP; required (extra="forbid" + use_enum_values)
    "timestamp": "<ISO-8601 UTC start ts from Phase 1>",
    "duration_seconds": <float>,        # measured: end-of-Phase-5 minus start-of-Phase-1
    "watchlist": [<symbols from Phase 1>],
    "watchlist_version": "<from Phase 1, data.version>",
    "prescreen_scores": {<from Phase 2, data.scores>},
    "candidates": [<top-12 symbols from Phase 2, data.candidates[*].symbol>],
                                        # NOT empty — deep mode produces per-candidate analysis;
                                        # candidates list reflects the actual prescreened top-N.
                                        # Typed list[str] per STORY-010 Divergence #2 — empty-list-not-null
                                        # discipline still applies for the lower-bound case.
    "per_asset": {                      # one entry per CANDIDATE (up to 12), NOT per watchlist symbol
        "<symbol>": {
            "ta": {                     # ALWAYS populated for every candidate (Phase 4a)
                "last": <float>,
                "percentage_24h": <float>,    # actual server field name per STORY-010 Adjacent Fix #3
                "quote_volume": <float>,      # actual server field name per STORY-010 Adjacent Fix #3
                "rsi_4h_latest": <float | null>,
                "rsi_1d_latest": <float | null>,
                "rsi_1w_latest": <float | null>,
                "macd_4h_latest": <dict | null>,    # MACD returns macd/signal/histogram triplet
                "macd_1d_latest": <dict | null>,
                "macd_1w_latest": <dict | null>,
                "ema_4h_latest": <float | null>,
                "ema_1d_latest": <float | null>,
                "ema_1w_latest": <float | null>,
                "sma_4h_latest": <float | null>,
                "sma_1d_latest": <float | null>,
                "sma_1w_latest": <float | null>,
                "bb_4h_latest": <dict | null>,      # BB returns upper/middle/lower triplet
                "bb_1d_latest": <dict | null>,
                "bb_1w_latest": <dict | null>,
                "atr_4h_latest": <float | null>,
                "atr_1d_latest": <float | null>,
                "atr_1w_latest": <float | null>,
            },
            "onchain": {                # ALWAYS populated for every candidate (Phase 4b — All-Provider Coverage)
                "network_metrics":          <dict | null>,   # CoinMetrics
                "network_metrics_reason":   <str | null>,    # e.g. "tier_unavailable" for SOL
                "exchange_flows":           <dict | null>,   # Alchemy
                "exchange_flows_reason":    <str | null>,    # e.g. "no_coverage" for non-EVM
                "whale_activity":           <dict | null>,   # Alchemy
                "whale_activity_reason":    <str | null>,
                "chain_tvl":                <dict | null>,   # DeFiLlama
                "chain_tvl_reason":         <str | null>,    # e.g. "not_a_defi_chain"
                "dex_volume":               <dict | null>,   # DeFiLlama
                "dex_volume_reason":        <str | null>,
                "stablecoin_supply":        <dict | null>,   # DeFiLlama
                "stablecoin_supply_reason": <str | null>,
            },                          # Note: differs from cheap mode by adding `exchange_flows` + `whale_activity`
            "derivatives": {            # ALWAYS populated for every candidate (Phase 4c — all 4 derivs tools)
                "funding_rate":             <dict | null>,
                "funding_rate_reason":      <str | null>,
                "open_interest":            <dict | null>,
                "open_interest_reason":     <str | null>,
                "long_short_ratio":         <dict | null>,
                "long_short_ratio_reason":  <str | null>,
                "liquidations":             <dict | null>,
                "liquidations_reason":      <str | null>,
            },                          # Note: differs from cheap mode (single funding_rate scalar)
                                        # by being a tool-keyed merged dict — same pattern as `onchain`
            "news_sentiment": {         # ALWAYS populated for every candidate (Phase 4d)
                "recent_news":              <dict | null>,
                "recent_news_reason":       <str | null>,
                "social_sentiment":         <dict | null>,
                "social_sentiment_reason":  <str | null>,
            },
        },
        ...one entry per candidate symbol from Phase 2...
    },
    "signals_generated": [],            # MUST be empty list, not null — STORY-010 Divergence #2 precedent.
                                        # Deep-mode v1 (011a) emits NO signals; the field stays empty.
                                        # 011b later replaces with non-empty list of signal_ids.
    "run_metadata": {
        "skill_id": "caimts-analyze",
        "skill_version": "1.0",
        "duration_seconds": <float>,    # mirrors top-level field
        "token_spend_estimate_pct": null,   # deferred to STORY-011b — see Divergence #5
        "mcp_versions": {},             # no version-discovery helper; left empty (acceptable per dict[str, object] type)
    },
    "market_pulse_summary": "<trending-topics summary from Phase 3, or null with reason if Phase 3 errored>",
}
```

Field discipline (deep-mode-specific deltas vs STORY-010):

- **`mode: "deep"`** (NOT `"DEEP"`, NOT the enum object). `Snapshot` model uses `use_enum_values=True`.
- **`candidates`** is non-empty in deep mode (the top-12 from prescreen). Cheap mode keeps it empty because cheap mode comments on every watchlist asset without designating "candidates"; deep mode's `candidates` list reflects the actual prescreened top-N.
- **`signals_generated: []`** — same empty-list discipline as STORY-010 Divergence #2. 011a never emits signals; 011b populates this list with `signal_id` strings.
- **All 4 nullable AssetSnapshot fields populated for every candidate** — vs cheap mode where only `ta` was always populated and `onchain` / `derivatives` / `news_sentiment` were selectively populated for top-N subsets. Deep mode's per-candidate completeness is the structural difference.
- **TA dict has 19 keys per candidate** (last + percentage_24h + quote_volume + 6 indicators × 3 timeframes = 21 fields total when all timeframes return data — minus 2 for "latest is just the price/volume" ambiguity). The full set is locked here so 011b's synthesis prompt has consistent inputs across candidates.
- **`derivatives` shape changed** from cheap mode's flat `{funding_rate_latest, mark_price}` to a tool-keyed merged dict mirroring `onchain` — necessary because deep mode calls all 4 derivs tools, not just one. Document drift: snapshot consumers (Streamlit per STORY-016, journal review) need to handle both shapes.
- **`market_pulse_summary`** populated in deep mode v1 from `get_trending_topics`; cheap mode left it as the briefing markdown. STORY-011b will likely append synthesis-derived market commentary; the field's semantic owner shifts across stories.

### MCP Tool Call Budget

For watchlist=3 (current; prescreen returns 3 candidates) and watchlist=30 (when top-N preset eventually fires; prescreen returns 12):

| Tool | watchlist=3 calls | watchlist=30 calls | Subset | Justification |
|---|---|---|---|---|
| `mcp__analyst__get_watchlist` | 1 | 1 | — | Phase 1 |
| `mcp__analyst__prescreen_rank` | 1 | 1 | top_n=12 | Phase 2 |
| `mcp__news__get_trending_topics` | 1 | 1 | — | Phase 3 (one-time) |
| `mcp__ta__get_market_summary` | 3 | 12 | every candidate | Phase 4a |
| `mcp__ta__get_indicators` | 9 (3×3 tf) | 36 (12×3 tf) | every candidate × 3 timeframes | Phase 4a (full indicator list per call) |
| `mcp__onchain__get_network_metrics` | 3 | 12 | every candidate | Phase 4b — CoinMetrics |
| `mcp__onchain__get_exchange_flows` | 3 | 12 | every candidate | Phase 4b — Alchemy (paid) |
| `mcp__onchain__get_whale_activity` | 3 | 12 | every candidate | Phase 4b — Alchemy (paid) |
| `mcp__onchain__get_chain_tvl` | 3 | 12 | every candidate | Phase 4b — DeFiLlama |
| `mcp__onchain__get_dex_volume` | 3 | 12 | every candidate | Phase 4b — DeFiLlama |
| `mcp__onchain__get_stablecoin_supply` | 3 | 12 | every candidate | Phase 4b — DeFiLlama |
| `mcp__derivs__get_funding_rate` | 3 | 12 | every candidate | Phase 4c |
| `mcp__derivs__get_open_interest` | 3 | 12 | every candidate | Phase 4c |
| `mcp__derivs__get_long_short_ratio` | 3 | 12 | every candidate | Phase 4c |
| `mcp__derivs__get_liquidations` | 3 | 12 | every candidate | Phase 4c |
| `mcp__news__get_recent_news` | 3 | 12 | every candidate | Phase 4d |
| `mcp__news__get_social_sentiment` | 3 | 12 | every candidate | Phase 4d |
| `mcp__analyst__write_snapshot` | 1 | 1 | — | Phase 5 |
| **Total at watchlist=3** | **48 MCP calls** | | per scan | |
| **Total at watchlist=30** | | **183 MCP calls** | per scan | matches architecture line 1387's ~180 estimate within rounding |

The `get_indicators` call returns all six requested indicators in a single response per [STORY-002](STORY-002.md), so it's 1 call per timeframe (not 6). This keeps the 12-candidate × 3-timeframe TA fan-out at 36 calls + 12 market summaries = 48 TA calls total.

The architecture line 1387 estimate of ~180 calls is achieved at watchlist=30 (when prescreen actually returns the top-12 from a larger pool). At watchlist=3 the call count is 48 — much smaller because prescreen returns 3 not 12. The story doc surfaces both numbers so the dev knows what to expect during smoke (watchlist=3 today) and what the load looks like when the watchlist eventually expands.

### Token Budget Strategy

NFR-005's ≤40% Max 5x cap maps to ~240K input tokens per architecture line 1386 (~600K-token Max 5x session × 40%). Math at watchlist=3:

- 48 MCP calls × ~2-5K input tokens average (deep-mode envelopes carry richer data: 3 timeframes of indicators, 7-day on-chain windows, news article lists with content) = **~150K input tokens for tool I/O**
- SKILL.md body itself, read once at skill load = **~5K tokens** (larger body than cheap mode)
- Boundary buffer + per-candidate prompt instruction overhead = **~20-30K tokens**
- **Estimated total at watchlist=3: ~175-185K input tokens** — well below the 240K target, but tighter than cheap mode's 25-35K estimate

At watchlist=30 (prescreen returns 12) the projection grows to ~280K-340K — uncomfortably close to or over the 240K cap. **This is the trigger condition for building the token-counter helper** (STORY-011b territory): once the deep-mode skill is exercised against a non-trivial watchlist, real measurement becomes load-bearing.

**Enforcement is prompt-only in v1:** no token-spend infrastructure exists. The skill body's prescriptive phase ordering, the cap on per-candidate fan-out at 4 sources (no further expansion), and the absence of arbitrary "ask Claude to think more about X" detours are what keep the budget bounded. Output tokens are minimal in 011a because the chat output is a single-line snapshot path (vs cheap mode's 200-400-word briefing); STORY-011b's synthesis is where output tokens dominate and the helper has empirical data to calibrate against.

`run_metadata.token_spend_estimate_pct: null` in v1 per Divergence #5.

### Stop-at-Plumbing Enforcement

Exact prompt language for the body's top-of-file boundary block:

```markdown
## DEEP MODE v1 — DO NOT EMIT SIGNALS

This is the deep-mode plumbing skill (orchestration v1). The deliverable is a
`mode="deep"` snapshot file with all 4 data sources populated per candidate.
**You MUST NOT:**

- call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`
- write to the signal journal (`docs/journal/signals.jsonl`)
- emit signals in chat output (rendered structured signals are STORY-011b's deliverable, not v1's)
- render multi-source reasoning chains, synthesis, or confidence scores
- pivot to any other skill or run `/caimts-quick`
- retry failed phases — surface the error and stop
- skip any of the six on-chain MCP tools — DeFiLlama tools are NEVER optional;
  null-with-reason is a data-gap signal, not a justification for omission

If the user wants signals, STORY-011b ships that — not this v1.
```

And the bottom-of-file reinforcement block:

```markdown
## STOP HERE

Do not emit signals. Do not write to the journal. Do not call `validate_signal`
or `write_signal`. Do not render multi-source reasoning. The synthesis prompt
is STORY-011b's deliverable, not v1's. The user gets a snapshot path; that's
the entire deliverable. Stop.
```

Both blocks are required. Top boundary sets the framing before Claude reads the long phase chain; bottom reinforces after a 250-line body when "but the user might want a brief summary?" temptations might surface. Manual smoke verifies the boundaries hold (snapshot written without any signal-emission attempts; chat output is a single line).

### Progress Emission Pattern

Per [STORY-012's progress.py module docstring](../../src/caimts/common/progress.py) (lines 21-37), skill orchestration uses **unstepped** `<skill-id>:<phase>` for branching phase counts. **This story uses unstepped** because Phase 4's per-candidate count varies (≤ 12, depends on prescreen output) and per-candidate failure handling means the actual fan-out count may differ from prescreen's reported count.

The 17-emit pattern at watchlist=3 / max 12 candidates:

| Phase name | When | Detail format |
|---|---|---|
| `caimts-analyze:start` | end of Phase 1 | `"watchlist=N symbols, scan_id=<8hex>"` |
| `caimts-analyze:prescreen` | end of Phase 2 | `"prescreening top-12 from N symbols"` |
| `caimts-analyze:trending` | end of Phase 3 | `"market-wide trending topics fetched"` (or `"trending topics unavailable: <reason>"`) |
| `caimts-analyze:fan-out:<symbol>` | end of each candidate's Phase 4 fan-out | `"<symbol>: TA + onchain×6 + derivs×4 + news×2 ({k}/{N})"` |
| `caimts-analyze:assembly` | start of Phase 5 | `"assembling snapshot for N candidates"` |
| `caimts-analyze:snapshot` | end of Phase 5 | `"writing snapshot"` |

Invocation idiom (Bash, same as cheap mode):

```bash
uv run python -c "from caimts.common.progress import emit; emit('caimts-analyze:fan-out:BTC/USDT', 'TA + onchain×6 + derivs×4 + news×2 (1/3)')"
```

`uv run` ensures the package is on path; `emit` writes to stderr per [progress.py:54](../../src/caimts/common/progress.py).

### Edge Cases

- **Empty watchlist** — `prescreen_rank` returns `{candidates: [], scores: {}}`. Snapshot written with empty `candidates` and empty `per_asset`; `market_pulse_summary` populated from trending topics. Not an error.
- **Prescreen returns < 12 candidates** (watchlist has 3 symbols) — body iterates the actual returned count, not 12. `candidates` list reflects the actual size. Documented as the expected case for the current 3-symbol watchlist.
- **Per-tool null-with-reason for everything in a candidate** (e.g., a delisted symbol where TA returns `not_supported`, on-chain returns `unknown_slug`, derivs returns `not_supported`, news returns `no_articles`) — record every reason in the matching `<tool>_reason` sub-key; per-source dict still has all expected sub-keys. Not an error. Smoke test AC 11 catches silently-dropped tools because every sub-key is required to be present even when null.
- **`get_trending_topics` errors** (Phase 3) — record the reason in `market_pulse_summary` as a string starting with `"trending_topics_unavailable: <reason>"` so consumers can distinguish "no trending pulse data" from "synthesis hasn't run yet". DO NOT abort — Phase 3 is a nice-to-have for downstream synthesis, not load-bearing for the snapshot.
- **`write_snapshot` returns `{status:"error", reason:"validation_failed", errors:[...]}`** — abort the chat response with the errors verbatim per NFR-002. The snapshot dict's per-candidate completeness (every sub-key required) is the seam most likely to fail validation; the body uses the exact field names from the Pydantic models per §Snapshot Assembly Detail to minimize this.
- **`write_snapshot` returns generic error envelope** (e.g., `OSError`) — same loud-fail.
- **Two near-simultaneous `/caimts-analyze` invocations** — each generates a fresh `scan_id`, so snapshot filenames don't collide per STORY-014's filename design. Progress lines on stderr from two runs may interleave (acceptable; rare in practice).
- **News API rate-limit during per-candidate fan-out** (Reddit / RSS) — per-candidate `news_sentiment` records the rate-limit reason in the matching `<tool>_reason` sub-key and continues. The fan-out doesn't abort; downstream candidates may succeed if the rate-limit is symbol-specific or short-lived.
- **Alchemy quota exhausted mid-run** — `get_exchange_flows` and `get_whale_activity` start returning `quota_exceeded` reasons. Per-candidate `onchain.exchange_flows_reason` and `onchain.whale_activity_reason` capture this; fan-out continues. STORY-011a is the first story exercising the Alchemy paid-API path at scale; expect to record observed quota behavior in the dev-story Adjacent Fixes section (analog of STORY-010's CoinMetrics 403 discovery).
- **Run takes longer than NFR-001's 30-min budget** — body documents the budget but does not enforce a hard timeout. If smoke shows the run consistently exceeding 30 minutes, that's a STORY-011b discussion (parallelism strategies, candidate count tuning).

### Sprint-plan / Architecture / Code Divergence

Pre-emptively documented divergences (anticipated; some will be confirmed/refined during dev-story per the STORY-009 / STORY-013 / STORY-014 / STORY-010 precedent of recording supersession in the story doc rather than silently following):

1. **`signals_generated: []` and `candidates: [<top-12>]` typed as lists, not None** — same Pydantic model discipline as STORY-010 Divergence #2. The two top-level list fields on `Snapshot` are typed `list[str]` (not `list[str] | None`), so they MUST be empty list (or non-empty list for `candidates` in deep mode), never null. The three nullable AssetSnapshot fields (`onchain` / `derivatives` / `news_sentiment`) ARE typed `dict | None` and CAN be null per-symbol — but in deep mode v1, all four AssetSnapshot dict fields are populated for every candidate per the per-candidate completeness AC.

2. **"Parallel" interpretation clarified to per-candidate parallel + serial across candidates** — sprint plan ([line 303](../sprint-plan-caimts-2026-04-22.md)) and architecture ([line 331](../architecture-caimts-2026-04-22.md)) say "parallel MCP fan-out" / "parallel MCP calls". The only feasible interpretation given Claude's tool-use loop is: within one assistant turn Claude can emit multiple `tool_use` blocks (true parallelism for that candidate's 4 sources); across the 12 candidates these turns are sequential because Claude cannot run multiple turns in parallel. Dev-story body must explicitly document this interpretation so the dev does not waste time trying to fan out across candidates.

3. **TA indicator scope = full 6 × 3 timeframes spec; call count diverges from architecture line 1387's ~180-call planning estimate** — architecture line 1381 mentions "12 candidates × 3 timeframes × 4 data sources" without specifying indicator count per timeframe. The TA server supports 6 indicators (rsi/macd/ema/sma/bb/atr); v1 calls all six per timeframe so 011b's synthesis has the full indicator surface available without re-asking. The total call count at watchlist=30 lands at ~183 (matching the architecture line 1387 estimate within rounding); at watchlist=3 it's 48 (much smaller because prescreen returns 3). User-confirmed during /bmad:create-story planning via AskUserQuestion.

4. **`get_trending_topics` added at scan start (Phase 3); not in architecture line 331** — architecture's per-candidate news fan-out lists only `get_recent_news` + `get_social_sentiment`. v1 adds one upfront call to `get_trending_topics` to populate `Snapshot.market_pulse_summary` with a market-wide narrative anchor for STORY-011b's downstream synthesis ("everyone is selling memecoins this week" colors per-asset signals). One extra call (~2K tokens), high reasoning value for 011b. User-confirmed during /bmad:create-story planning via AskUserQuestion.

5. **Token-spend instrumentation deferred to STORY-011b (rationale updated vs STORY-010's "011a is the natural place")** — STORY-010 Divergence #6 named 011a as the natural home for the token-counter helper because deep mode "actually approaches the 40% threshold". After the 011/011a/011b split was finalized, the rationale shifted: 011b is the synthesis-heavy half where output tokens dominate (the synthesis prompt is the largest single cost), so 011b is the natural calibration home with empirical data. v1 sets `run_metadata.token_spend_estimate_pct: null` and notes the deferral; smoke uses Claude Code's session-usage indicator as a subjective sanity-check. User-confirmed during /bmad:create-story planning via AskUserQuestion.

6. **Frontmatter format pre-documented as Claude Code native (vs BMAD)** — STORY-010 Divergence #7 discovered mid-dev-story that BMAD frontmatter (`skill_id`/`version`/`module`) is incompatible with Claude Code's `.claude/skills/` live-watcher, which expects native `name` + `description`. Convention now established for all project-local skills. Pre-emptively encoded in §SKILL.md Frontmatter Decisions so this dev-story does NOT re-discover the issue.

7. **Alchemy paid-API path exercised at scale for first time** — `get_exchange_flows` + `get_whale_activity` had unit-test coverage (STORY-003d) but no 12-candidate fan-out smoke. Cheap mode deliberately skipped Alchemy paths per STORY-010 §Sprint-plan Divergence #5. STORY-011a's smoke is the first production-shaped test of the Alchemy quota / latency / error-shape behavior at deep-mode scale; expect to record observed behavior here in an Adjacent Fixes section (analog of STORY-010's CoinMetrics 403 discovery).

The dev should expect to surface at least one additional emergent divergence during smoke (STORY-010 surfaced two; this story's larger surface area means at least one symbol-specific or rate-limit-related discovery is likely). All divergences should be appended here following the same pattern.

### Security / Secret Handling

- **`ALCHEMY_API_KEY` required for full deep-mode coverage** — `get_exchange_flows` and `get_whale_activity` use Alchemy's paid API. Without the key in `.env`, both tools return null-with-reason `missing_credentials`; the snapshot still writes (per-tool nulls are acceptable per the All-Provider Coverage rule), but two of the six on-chain panels are unpopulated. This is the first skill that requires `ALCHEMY_API_KEY` to deliver its full deliverable; cheap mode worked on a fresh clone with no `.env` (per STORY-010 §Security / Secret Handling).
- **No new secrets.** All credentials live in MCP servers' `.env` per STORY-005 / STORY-003c/d. The skill never sees keys; it only invokes MCP tools.
- **Snapshot file is git-tracked** per architecture decision D1. The deep-mode snapshot includes per-candidate news article excerpts (`get_recent_news`) and Reddit post excerpts (`get_social_sentiment`); these are public data, but the skill body should not embed user-private context in the snapshot if any ever exists.
- **Progress lines on stderr** include phase names, symbol names, scan_id (8 hex chars), and progress counters. No free-text content from news articles or social posts is emitted in progress lines — that data only goes into the snapshot.
- **Rate-limit secrets are not part of the skill** — Reddit / Alchemy quota state is per-server; the skill does not see quota internals, only the envelope responses.

---

## Dependencies

**Prerequisite Stories (all done):**
- **STORY-001** — Project Scaffolding + Common Module: shipped [`atomic_io`](../../src/caimts/common/atomic_io.py), [`progress`](../../src/caimts/common/progress.py), `env`, MCP SDK setup, [`.mcp.json`](../../.mcp.json) baseline, [`models`](../../src/caimts/common/models.py)
- **STORY-002** — TA/Price MCP Server: `mcp__ta__get_market_summary` + `get_indicators` (full indicator set: rsi/macd/ema/sma/bb/atr)
- **STORY-003 / 003b / 003c / 003d** — On-Chain MCP Server: all 6 on-chain tools (CoinMetrics + Alchemy + DeFiLlama)
- **STORY-004** — Derivatives MCP Server: all 4 derivs tools (funding rate, OI, L/S ratio, liquidations)
- **STORY-005** — News MCP Server: `get_recent_news` + `get_social_sentiment` + `get_trending_topics` (first time the news MCP tools are invoked from a skill)
- **STORY-006** — Watchlist Configuration
- **STORY-007** — Signal Schema & Models: `Snapshot`, `AssetSnapshot`, `SnapshotMode` Pydantic v2 models
- **STORY-008** — Pre-screen Ranking Logic
- **STORY-009** — Analyst MCP Server: `prescreen_rank`, `get_watchlist`, `write_snapshot` — the surface this skill orchestrates
- **STORY-010** — Cheap-Mode Skill (`/caimts-quick`): pattern template per sprint plan line 314; established Claude Code native frontmatter convention; established All-Provider On-Chain Coverage decision and the four-layered enforcement (architecture decision log + sprint-plan ACs + this story's compliance with [tests/unit/test_skills_compliance.py:119-147](../../tests/unit/test_skills_compliance.py))
- **STORY-012** — Progress Logging Helper: `caimts.common.progress.emit` + phase-naming convention
- **STORY-013** — Signal Journal: not directly called by 011a (no signal emission), but its existence enables STORY-011b's synthesis layer
- **STORY-014** — Market-Snapshot Archive: `caimts.snapshots.writer.write` (wrapped by `mcp__analyst__write_snapshot`); `caimts.snapshots.reader.load_latest` (used by §Verification's REPL round-trip with `SnapshotMode.DEEP`)

**Blocks:**
- **STORY-011b** — Deep-Mode Synthesis + Signal Emission (Sprint 7): 011b extends `caimts-analyze/SKILL.md` with the synthesis prompt and signal-emission flow on top of 011a's tested orchestration substrate. The split rationale ([sprint-plan:664-673](../sprint-plan-caimts-2026-04-22.md)) commits to 011a validating the plumbing first so 011b focuses purely on reasoning quality.

**External Dependencies:**
- **`ALCHEMY_API_KEY`** in `.env` for full deep-mode coverage (Alchemy `get_exchange_flows` + `get_whale_activity`). Without the key, those two panels are null-with-reason but the run still completes per the All-Provider Coverage rule.
- **Reddit API credentials** in `.env` for `get_social_sentiment` per STORY-005. Without them, `news_sentiment.social_sentiment` is null-with-reason per candidate.
- All other paths are keyless (Binance public, CoinMetrics community, DeFiLlama public, RSS feeds).

---

## Definition of Done

- [ ] [`.claude/skills/caimts-analyze/SKILL.md`](../../.claude/skills/caimts-analyze/SKILL.md) created with the full body per §SKILL.md Body Structure
- [ ] Frontmatter matches §SKILL.md Frontmatter Decisions (Claude Code native: `name` + `description` only; no `skill_id`/`version`/`module`/`allowed-tools`)
- [ ] Body covers all 5 phases (1=load, 2=prescreen, 3=trending, 4=per-candidate fan-out across 4 sources, 5=snapshot) with the exact MCP calls per §MCP Tool Call Budget
- [ ] All 6 on-chain MCP tools referenced by exact name; compliance test [tests/unit/test_skills_compliance.py:119-147](../../tests/unit/test_skills_compliance.py) passes (auto-fires the moment SKILL.md lands)
- [ ] Boundary statements (top + bottom) explicitly forbid signal emission, journal writes, `validate_signal`/`write_signal` calls per §Stop-at-Plumbing Enforcement
- [ ] Progress-emission pattern documented and demonstrated for the 6 emit phases per §Progress Emission Pattern (`start`, `prescreen`, `trending`, `fan-out:<symbol>` × N, `assembly`, `snapshot`)
- [ ] Snapshot assembly dict matches §Snapshot Assembly Detail (correct field names; `mode="deep"`; `candidates: [<top-N>]`; `signals_generated: []` empty list; all 4 AssetSnapshot dict fields populated for every candidate; `token_spend_estimate_pct: null`)
- [ ] Manual smoke completed: `/caimts-analyze` invoked in Claude Code; chat output is a single `Snapshot written to <path>` line; `docs/snapshots/<file>.json` exists with `mode:"deep"`; for top-3 candidates, all 4 sources are non-null; for top-12 (or smaller actual count), every source's required sub-keys are present (even if null-with-reason); `Snapshot.model_validate` round-trip via `caimts.snapshots.reader.load_latest(SnapshotMode.DEEP)` returns a valid model
- [ ] No signals emitted, no journal writes — verified by inspecting `docs/journal/signals.jsonl` is unchanged after the run
- [ ] Token spend during smoke is within ≤40% NFR-005 target (visual confirmation against Claude Code session-usage indicator; real instrumentation deferred to STORY-011b per Divergence #5)
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated per AC 13
- [ ] Committed to `develop` with message `STORY-011a: Deep-Mode Orchestration + Snapshot Assembly — caimts-analyze skill v1, snapshot only, no signals yet`

---

## Story Points Breakdown

- **SKILL.md frontmatter + boundary statements + outputs/progress sections:** **0.5 points**
- **Phases 1-3 body** (load + prescreen + trending): **0.5 points**
- **Phase 4 body** (per-candidate fan-out across 4 sources, all 6 on-chain tools, all 4 derivs tools, news ×2 — the per-candidate completeness AC is the largest single specification): **1.5 points**
- **Phase 5 body** (snapshot assembly dict for deep mode + write call + validation_failed handling — larger dict than cheap mode by ~3×): **0.75 points**
- **Manual smoke** (Claude Code invoke + verify snapshot completeness across top-3 + sub-key presence across top-12 + REPL round-trip + Alchemy paid-API observation + token-spend visual check): **0.75 points**
- **Iterative dev-story tuning** (1-2 cycles based on smoke discoveries — Alchemy quota / latency surprises, news rate-limit handling, missing field-name mismatches): **0.75 points**
- **Sprint-status update + dev-story commit:** **0.25 points**
- **Total: 5 points**

**Rationale:** Implementation surface is one markdown file (~250-350 lines, ~1.5× cheap mode's body), but the **per-candidate completeness discipline** is materially harder than cheap mode's selective enrichment — every candidate must populate all 4 source dicts with all sub-keys present, and the compliance test enforces all 6 on-chain tools per candidate. The 5-point estimate matches the sprint-plan estimate; depth of design pass mirrors STORY-010's 5-point story.

---

## Additional Notes

- **This story is the second skill in the project** — first was STORY-010's `caimts-quick`. The conventions established by STORY-010 (Claude Code native frontmatter, unstepped progress emission, body section ordering, `extra="forbid"` snapshot dict discipline, top + bottom boundary block discipline) are inherited verbatim. STORY-011a contributes new conventions specific to deep-mode orchestration: per-candidate parallel + serial across candidates interpretation, tool-keyed merged dict pattern extended to `derivatives` (cheap mode kept it flat), per-candidate completeness AC structure.
- **All-Provider On-Chain Coverage decision is the load-bearing constraint** — this story is the second to comply (after STORY-010); the four-layered enforcement (architecture decision log + sprint-plan ACs + compliance test + skill-doc explicit enumeration) hardens here for the first time at deep-mode scale. The `caimts-analyze` compliance tests in [tests/unit/test_skills_compliance.py:119-147](../../tests/unit/test_skills_compliance.py) start firing automatically the moment this story's deliverable lands.
- **Future iteration notes:**
  - **Token-spend helper** — when STORY-011b layers on synthesis (the long-output cost driver), build a shared helper that estimates input + output tokens. Both modes can adopt. NFR-005 AC line 491's chat-message reporting follows from the same helper.
  - **Top-N watchlist preset support** — when the watchlist expands beyond the current 3 symbols, prescreen will return the actual top-12. The story doc's MCP Tool Call Budget table includes the watchlist=30 projection (~183 calls); document any rate-limit / quota surprises from the first scaled run.
  - **Single-asset deep mode (`/caimts-analyze --symbol BTC`)** — argument modes are out of scope for v1. If users request "deep dive on this one asset" frequently, a follow-up story adds `--symbol` parsing + scoped fan-out.
  - **Solana-native on-chain provider** — STORY-010 surfaced that CoinMetrics community tier returns `tier_unavailable` for Solana, and Alchemy doesn't own Solana on-chain methods (Solana isn't EVM). DeFiLlama covers Solana for chain-level metrics (TVL, DEX volume, stablecoin supply) but not Solana-native network metrics (active addresses, tx count, etc.). A future story could add a Solana RPC / Solscan provider if real Solana network-metric coverage is load-bearing for synthesis quality.
  - **Streaming / incremental snapshot writes** — current design writes the snapshot once at the end. A future story could write progressive partial snapshots after each candidate so a mid-run failure doesn't lose all the data; out of scope for v1.

---

## Verification

**Manual smoke recipe** (the only quality gate; SKILL.md files have no automated test harness beyond the grep-level compliance tests):

```
1. Restart Claude Code so .claude/skills/caimts-analyze/SKILL.md is loaded
2. Verify clean state and prerequisites:
     ls docs/snapshots/  # should show existing files; new file will appear after run
     test -n "$ALCHEMY_API_KEY" || echo "WARN: Alchemy paths will return missing_credentials"
     uv run pytest tests/unit/test_skills_compliance.py -v
       # Expected: 12 PASS — 6 cheap-mode + 6 deep-mode (deep-mode tests start firing now)
3. In Claude Code chat, invoke:
     /caimts-analyze
4. Watch the stderr stream — progress lines should appear:
     [CAIMTS caimts-analyze:start] watchlist=N symbols, scan_id=<8hex>
     [CAIMTS caimts-analyze:prescreen] prescreening top-12 from N symbols
     [CAIMTS caimts-analyze:trending] market-wide trending topics fetched
     [CAIMTS caimts-analyze:fan-out:<sym>] TA + onchain×6 + derivs×4 + news×2 (1/N)
     ... (one per candidate, up to 12)
     [CAIMTS caimts-analyze:assembly] assembling snapshot for N candidates
     [CAIMTS caimts-analyze:snapshot] writing snapshot
5. Confirm chat output is a single line:
     `Deep-mode snapshot written to docs/snapshots/<filename>.json`
   No briefing. No signals. No multi-source reasoning.
6. Verify the snapshot file exists:
     ls docs/snapshots/  # one new file matching {timestamp}-deep-{8hex}.json
7. Re-load via Python REPL — round-trip integrity check:
     uv run python -c "from caimts.snapshots.reader import load_latest; from caimts.common.models import SnapshotMode; s = load_latest(SnapshotMode.DEEP); print(s.mode, s.scan_id[:8], len(s.per_asset), len(s.candidates), s.signals_generated, bool(s.market_pulse_summary))"
   Expected: "deep <8hex> N N [] True"  (or False for market_pulse_summary if Phase 3 errored)
8. Top-3 completeness check (all 4 sources non-null):
     uv run python -c "
     from caimts.snapshots.reader import load_latest
     from caimts.common.models import SnapshotMode
     s = load_latest(SnapshotMode.DEEP)
     top3 = s.candidates[:3]
     for sym in top3:
         a = s.per_asset[sym]
         print(sym, bool(a.ta), bool(a.onchain), bool(a.derivatives), bool(a.news_sentiment))
     "
   Expected: 3 lines, all four bools True for each
9. Top-N sub-key presence check (catches silently-dropped tools):
     uv run python -c "
     from caimts.snapshots.reader import load_latest
     from caimts.common.models import SnapshotMode
     REQUIRED_ONCHAIN = {'network_metrics', 'exchange_flows', 'whale_activity', 'chain_tvl', 'dex_volume', 'stablecoin_supply'}
     REQUIRED_DERIVS = {'funding_rate', 'open_interest', 'long_short_ratio', 'liquidations'}
     REQUIRED_NEWS = {'recent_news', 'social_sentiment'}
     s = load_latest(SnapshotMode.DEEP)
     for sym in s.candidates:
         a = s.per_asset[sym]
         missing_oc = REQUIRED_ONCHAIN - set(a.onchain.keys()) if a.onchain else REQUIRED_ONCHAIN
         missing_dv = REQUIRED_DERIVS - set(a.derivatives.keys()) if a.derivatives else REQUIRED_DERIVS
         missing_nw = REQUIRED_NEWS - set(a.news_sentiment.keys()) if a.news_sentiment else REQUIRED_NEWS
         assert not missing_oc, f'{sym} missing onchain keys: {missing_oc}'
         assert not missing_dv, f'{sym} missing derivs keys: {missing_dv}'
         assert not missing_nw, f'{sym} missing news keys: {missing_nw}'
     print('all sub-keys present across', len(s.candidates), 'candidates')
     "
10. Visual check on Claude Code session usage indicator: ≤40% of session budget consumed (NFR-005 enforcement is visual since real token-spend infrastructure is deferred to STORY-011b)
```

**Boundary verification** (manual):
- Confirm Claude did NOT call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal` (check stderr for unexpected MCP tool invocations)
- Confirm `docs/journal/signals.jsonl` is unchanged (`git status docs/journal/signals.jsonl` returns clean)
- Confirm chat output is exactly one line (no briefing, no signals, no synthesis)
- Confirm Claude did not pivot to deep-mode-flavored synthesis or attempt 011b-style multi-source reasoning

**Edge-case spot-check** (optional — only if a real edge case is observed during smoke):
- Empty watchlist: temporarily edit `config/watchlist.yaml` to `symbols: []`, re-invoke; confirm snapshot writes with empty `candidates` and empty `per_asset`; no abort
- Alts-only watchlist (e.g., `symbols: [DOGE/USDT, SHIB/USDT]`): confirm `network_metrics` returns `unknown_slug`, `chain_tvl` returns `not_a_defi_chain`, but the snapshot still writes — null-with-reason is the expected case
- Without `ALCHEMY_API_KEY` in `.env`: confirm `exchange_flows` and `whale_activity` return `missing_credentials` reasons; rest of the snapshot is complete

---

## Progress Tracking

**Status History:**
- 2026-04-27: Created by Scrum Master (BMAD create-story workflow)
- (Pending): Code implementation by Developer (BMAD dev-story workflow, Sprint 6: 2026-07-02 → 2026-07-16)
- (Pending): Manual smoke verification by user
- (Pending): Sprint-status → done; committed

**Actual Effort:** TBD (filled after smoke confirms snapshot completeness and no v1.1 prompt-tuning required)

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
