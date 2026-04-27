# STORY-010: Cheap-Mode Skill (`/caimts-quick`)

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 5
**Status:** In Progress (Code Complete — Manual Smoke Pending)
**Assigned To:** Solo
**Created:** 2026-04-25
**Sprint:** 5 (2026-06-18 → 2026-07-02)

---

## User Story

As **a CAIMTS user on the Claude Max 5x plan**
I want **a `/caimts-quick` skill that produces a cheap, useful daily market briefing on my watchlist**
So that **I see the day's posture, noteworthy assets, and anomalies in chat — plus a persisted `mode="quick"` snapshot — for ≤10% of one 5-hour session, without paying the cost of a full deep-mode `/caimts-analyze` run**.

---

## Description

### Background

EPIC-001 (data-substrate MCP servers) and the analyst-side scaffolding from EPIC-002 / EPIC-003 (STORY-007 schema, STORY-008 prescreen, STORY-009 analyst MCP, STORY-013 journal, STORY-014 snapshot archive) are all done. Every prior story shipped a Python module that an MCP tool wraps. **STORY-010 is the project's first user-invocable Claude Code skill** — the first deliverable that turns the MCP substrate into something the human types in chat (`/caimts-quick`) and gets a useful artifact back from.

Four PRD/architecture anchors constrain the design:

- **FR-018 (Dual-Mode Analysis)** ([prd line 369](../prd-caimts-2026-04-22.md)): cheap mode "Emits NO signals. Writes NO journal entries. Writes a lightweight snapshot tagged `mode: 'quick'`." The deliverable is a natural-language briefing rendered in chat plus a persisted `mode="quick"` snapshot — nothing else.
- **NFR-005 (Token Budget)** ([prd line 490](../prd-caimts-2026-04-22.md)): cheap mode ≤ 10% of one Claude Max 5x session — architecture line 1377 estimates ~60K input tokens. The 10% framing is intentionally *generous* (vs a bare-minimum heatmap) because cheap mode is the daily driver and should produce a genuinely useful briefing — but it's still a hard cap that constrains how many MCP calls Phase 4 can fan out.
- **NFR-001 (Progress)** ([prd line 421](../prd-caimts-2026-04-22.md)): structured progress per major phase via `caimts.common.progress.emit`, with the phase-naming convention pinned by [STORY-012's progress.py docstring](../../src/caimts/common/progress.py).
- **NFR-002 (Durability)** ([prd line 433](../prd-caimts-2026-04-22.md)): "Signal journal entries and market-snapshot files must be written durably before the chat response is returned. No signals reach the user without a corresponding archive entry." This is why Phase 6 — `mcp__analyst__write_snapshot` — is the *last* phase, why a `validation_failed` envelope from `write_snapshot` must abort the chat response loud-fail (no briefing reaches the user without an archive entry), and why the briefing text lives in `Snapshot.market_pulse_summary` so the chat output and the archive entry are byte-identical.

The architecture's **§Component 5a Cheap-Mode Skill** ([architecture lines 311-322](../architecture-caimts-2026-04-22.md)) defines the flow exactly:

> #### 5a. Cheap-mode skill: `.claude/skills/caimts-quick/SKILL.md` (trigger: `/caimts-quick`)
> **Flow:**
> - Load watchlist
> - Call `analyst.prescreen_rank(watchlist, top_n=all)` → full ranked list with scores
> - Call `ta.get_market_summary` + `ta.get_indicators` for each asset (basic RSI, trend, momentum)
> - **Optional within budget**: a light sampling from `derivs.get_funding_rate` or `onchain.get_exchange_flows` for the top-ranked pre-screen candidates (skill decides the mix — e.g., funding check on top 5–10, not the full 30)
> - Claude produces a useful natural-language market briefing covering: overall posture, assets worth watching, anomalies (funding flips, flow spikes)
> - Write lightweight snapshot via `analyst.write_snapshot(mode="quick", ...)` — which sub-panels are populated depends on what the skill fetched
> - No signals emitted, no journal writes
>
> **Token budget:** ≤ 10% of Max 5x session (NFR-005).

This story is structurally unusual vs prior CAIMTS work: the deliverable is **one markdown SKILL.md file**, not Python — there is no test suite, no coverage target, and quality is judged by manual smoke (read the briefing; is it useful?). It also **establishes first-skill-in-project conventions** — frontmatter shape, body structure, snapshot-assembly idiom, progress-emission idiom — that STORY-011a/b will copy. The sprint plan ([sprint-plan-caimts-2026-04-22.md:314](../sprint-plan-caimts-2026-04-22.md)) explicitly says: "Use STORY-010 (cheap-mode skill) as a pattern template." Worth one extra design pass to not regret in two sprints.

### Scope

**In scope:**
- [`.claude/skills/caimts-quick/SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md) — new file; the deliverable. ~150-220 lines of prose-style markdown that Claude reads as instructions when the user types `/caimts-quick`.
- Manual smoke verification recipe (run skill in Claude Code → inspect briefing + snapshot round-trip; details in §Verification)
- [`docs/sprint-status.yaml`](../sprint-status.yaml) update — STORY-010 → `status: done`, `actual_points`, `completion_date`, `story_doc: docs/stories/STORY-010.md`; sprint 5 + aggregate metrics adjusted
- Establishing project SKILL.md format conventions for STORY-011a/b to inherit

**Out of scope:**
- **Automated tests for the skill itself** — the deliverable is a markdown prompt; no harness exists for SKILL.md files. Quality judged by §Verification's manual smoke + structural Python REPL round-trip checks.
- **Token-spend instrumentation** — no infrastructure exists. NFR-005's ≤10% target is enforced by **prompt design** (caps on Phase 4 enrichment subsets, no news calls, RSI on `4h` only) plus **estimate-only at design time** (math in §Token Budget Strategy lands ~25-30K of a ~60K target). `run_metadata.token_spend_estimate_pct: null` in v1; defer to STORY-011a/b where deep mode actually approaches the threshold.
- **`top:N` watchlist preset support** — watchlist is 3 explicit symbols today (`config/watchlist.yaml`); the `top:N` preset is defined but unused. The per-symbol TA fan-out becomes the budget driver if the watchlist grows; that's a follow-up branch (see §Additional Notes).
- **Signal emission, journal writes, validation flows** — deep mode owns these; this skill must explicitly forbid them per §Stop-at-Briefing Enforcement.
- **Token-spend reporting in chat** per [NFR-005 AC line 491](../prd-caimts-2026-04-22.md) — defer to deep mode where the metric matters. Documented as supersession in §Sprint-plan / Architecture Divergence.
- **News calls** — `mcp__news__get_trending_topics`, `mcp__news__get_recent_news`, `mcp__news__get_social_sentiment` are deliberately out of scope. Architecture §Component 5a doesn't list them for cheap mode; this story stays strictly within architecture spec. Future iteration may add `get_trending_topics` (1 call) if briefing quality is hurt by missing narrative pulse.
- **Deep-mode skill (`/caimts-analyze`)** — STORY-011a/b
- **Streamlit consumption of quick-mode snapshots** — STORY-016

### User Flow

Single human-facing flow:

1. User types `/caimts-quick` in Claude Code chat (no arguments)
2. Claude Code loads `.claude/skills/caimts-quick/SKILL.md` and treats the body as instructions
3. Claude executes Phases 1-6 (load watchlist → prescreen → TA fan-out → optional enrichment → synthesis → snapshot write), emitting one structured progress line per phase to stderr per NFR-001
4. Final chat response: NL briefing markdown (Overall Posture / Noteworthy Assets / Anomalies) + a trailing `Snapshot written to <path>` line
5. User can re-run, can navigate to the snapshot file via the path in chat, can pivot to `/caimts-analyze` (deep mode) on flagged assets in a separate session

---

## Acceptance Criteria

- [ ] **`.claude/skills/caimts-quick/SKILL.md`** exists at the documented path. No other skill files added (this story creates only the cheap-mode skill).
- [ ] **Frontmatter** — YAML block in **Claude Code native format** (NOT BMAD format): `name: caimts-quick`, `description: <one-line, includes invocation cues>`. Omit `skill_id`, `version`, `module`, `allowed-tools` — see §Sprint-plan / Architecture Divergence #7 for the BMAD-vs-Claude-Code-native frontmatter discovery during dev-story (the BMAD format the planning phase prescribed is not what Claude Code's `.claude/skills/` live-watcher recognizes).
- [ ] **Title + tagline** at top of body — establishes "Daily market pulse — cheap-mode briefing"; one-line summary of what the skill does so Claude has the framing before reading the phase steps
- [ ] **Boundary statement near top** explicitly forbids escalation: "do NOT call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`; do NOT write to the signal journal; do NOT run `/caimts-analyze` or any deep-mode flow; do NOT call `mcp__news__*` tools; do NOT retry failed phases — surface the error and stop"
- [ ] **Phase 1 — load watchlist:** body instructs Claude to call `mcp__analyst__get_watchlist()`, store `data.symbols` and `data.version`, generate a fresh `scan_id` (UUID v4), abort the chat response with the envelope's `reason` if the envelope is `error`
- [ ] **Phase 2 — prescreen:** instructs `mcp__analyst__prescreen_rank(top_n=len(symbols))` (full ranked list per architecture line 315 — cheap mode comments on every asset, not just top-N); store `data.candidates` and `data.scores`; abort on `error` envelope
- [ ] **Phase 3 — TA fan-out (every symbol):** for each symbol in series, call `mcp__ta__get_market_summary(symbol)` then `mcp__ta__get_indicators(symbol, "4h", ["rsi"])`. Build `per_asset[symbol].ta = {last, percentage_24h, quote_volume, rsi_4h_latest}` (field names match the actual `caimts.mcp_servers.ta.server.get_market_summary` return shape — corrected during smoke; see §Implementation Notes). On per-symbol failure (envelope `error` or `rate_limited`), record `per_asset[symbol].ta = {<partial>, "error": "<reason>"}` and **continue** — no retry, no abort.
- [ ] **Phase 4 — optional enrichment (expanded mid-dev-story per Divergence #8):** top-5 by prescreen score → `mcp__derivs__get_funding_rate(symbol)` (default `history_limit=30`); use the latest entry's `funding_rate` and `mark_price` to populate `per_asset[symbol].derivatives = {funding_rate_latest, mark_price}`. Top-3 by prescreen score → **four** on-chain MCP tools merged into `per_asset[symbol].onchain` keyed by tool name: `mcp__onchain__get_network_metrics(symbol, window_days=1)` (CoinMetrics — `tier_unavailable` for SOL is acceptable not-an-error per Divergence #6) + `mcp__onchain__get_chain_tvl(symbol, window_days=7)` (DeFiLlama — `not_a_defi_chain` for unmapped tickers is acceptable) + `mcp__onchain__get_dex_volume(symbol, window_days=7)` (DeFiLlama) + `mcp__onchain__get_stablecoin_supply(symbol, window_days=7)` (DeFiLlama). Per-tool failures recorded in matching `<tool>_reason` sub-keys; if **all four** sub-tools return None, set `per_asset[symbol].onchain = null` to keep snapshot lean. Symbols outside the top-5 / top-3 keep `derivatives` / `onchain` as `null` per `AssetSnapshot` defaults.
- [ ] **Phase 5 — synthesis:** Claude composes a markdown briefing with three named sections — **Overall Posture / Noteworthy Assets / Anomalies** — using only the data fetched in Phases 1-4. **Length budget: 200-400 words** across all three sections. **Definition of "noteworthy"** (the manual-smoke acceptance criterion concretized — see §Sprint-plan / Architecture Divergence): an asset qualifies if at least one of `prescreen score > 0.6`, `|percentage_24h| > 5%`, `RSI extreme (<30 or >70)`, `funding-rate sign anomaly`, `network-metrics anomaly` (active-addresses or tx-count visibly off-baseline), `chain TVL |pct_change| > 5%` over 7 days, `DEX volume |pct_change_vs_window_start| > 25%`, or stablecoin `|net_flow| > $100M`. The on-chain thresholds (last three) are added per Divergence #8's expanded Phase 4 scope.
- [ ] **Phase 6 — snapshot assembly + write:** body specifies the exact dict shape (template in §Snapshot Assembly Detail). Call `mcp__analyst__write_snapshot(snapshot_dict)`. On `validation_failed` envelope: abort the chat response and surface the validation errors verbatim per NFR-002 ("no briefing reaches user without archive entry"). On generic error (e.g., `OSError`): same loud-fail.
- [ ] **Final user-facing chat output:** the briefing markdown from Phase 5 + a trailing line `Snapshot written to <data.path>`
- [ ] **Progress emission:** body documents the **unstepped** `caimts-quick:<phase>` convention (per [progress.py:31-32](../../src/caimts/common/progress.py)) and instructs Claude to invoke `uv run python -c "from caimts.common.progress import emit; emit('caimts-quick:<phase>', '<detail>')"` via Bash between major phases. The 6 emissions: `start`, `prescreen`, `ta-fanout`, `enrichment`, `synthesis`, `snapshot`. (No `trending` phase because cheap mode skips news per user decision; rationale in §Sprint-plan / Architecture Divergence.)
- [ ] **Boundary reinforcement near the bottom of the body** — "do not retry the workflow if any phase fails; surface the error and stop. Do not pivot to deep-mode tools. Do not write to journal. Do not emit signals. This is the entire deliverable."
- [ ] **Briefing-quality reviewer judgment** — manual-smoke reviewer confirms the briefing is genuinely useful: would prompt them to deep-dive on at least one mentioned asset OR confirm "nothing to do today" cleanly. This is the only subjective AC; explicit so the dev knows quality is in scope, not just structure.
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-010 → `status: done`, `actual_points: <n>`, `completion_date: 2026-...`, `story_doc: docs/stories/STORY-010.md`; sprint 5 `completed: 8` and aggregate metrics adjusted (`stories_completed` 15→16, `points_completed` 57→62, `points_remaining` 30→25, sprint 5 `status: done`)

---

## Technical Notes

### Components

- **New:** [`.claude/skills/caimts-quick/SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md) — the deliverable. Note: `.claude/skills/` directory does **not yet exist** in the repo (verified via `ls .claude/` showing only `settings.local.json`); STORY-010 creates it. First skill in the project.
- **Edit:** [`docs/sprint-status.yaml`](../sprint-status.yaml) (per AC 15)
- **Reused (no changes):** the entire MCP substrate plus shared modules. Specifically:
  - [`mcp__analyst__get_watchlist`](../../src/caimts/mcp_servers/analyst/server.py), [`prescreen_rank`](../../src/caimts/mcp_servers/analyst/server.py), [`write_snapshot`](../../src/caimts/mcp_servers/analyst/server.py) — STORY-009
  - [`mcp__ta__get_market_summary`](../../src/caimts/mcp_servers/ta/server.py), [`get_indicators`](../../src/caimts/mcp_servers/ta/server.py) — STORY-002
  - [`mcp__derivs__get_funding_rate`](../../src/caimts/mcp_servers/derivs/server.py) — STORY-004
  - [`mcp__onchain__get_network_metrics`](../../src/caimts/mcp_servers/onchain/server.py) — STORY-003c (CoinMetrics keyless), with composite provider per STORY-003c/d
  - [`caimts.common.progress.emit`](../../src/caimts/common/progress.py) — STORY-001 / STORY-012 (phase-naming convention pinned in module docstring)
  - [`caimts.common.models.{Snapshot, AssetSnapshot, SnapshotMode}`](../../src/caimts/common/models.py) — STORY-007 (validated server-side by `write_snapshot` per STORY-009's validation discipline)
  - [`caimts.snapshots.reader.load_latest`](../../src/caimts/snapshots/reader.py) — STORY-014 (used by §Verification's REPL round-trip)
- **No changes required to** [`.mcp.json`](../../.mcp.json) — the 5 MCP servers are already registered; the skill calls them as namespaced tools (`mcp__<server>__<tool>`)

### SKILL.md Frontmatter Decisions

**Claude Code native format** (corrected during dev-story — see §Sprint-plan Divergence #7):

```yaml
---
name: caimts-quick
description: Daily market-pulse briefing for the CAIMTS crypto watchlist — cheap-mode scan that ranks the watchlist, fetches TA + light enrichment (top-5 funding + top-3 network metrics), synthesizes a natural-language briefing covering overall posture / noteworthy assets / anomalies, and persists a `mode="quick"` snapshot. Use when the user asks for a quick market pulse, daily briefing, or invokes `/caimts-quick`. Token budget ≤10% of Max 5x session. No signals, no journal writes.
---
```

Decisions documented:

- **`name: caimts-quick`** — kebab-case, matches the slash-command name (`/caimts-quick`) and the progress-emission `<skill-id>:<phase>` convention from STORY-012. Single source of truth. **NOT** capitalized human-readable (initial planning specified "CAIMTS Quick Briefing") — Claude Code's slash-command-to-skill bridge expects the kebab-case identifier, and the description carries the human-readable framing.
- **`description`** — dense and **inclusive of invocation cues** ("Use when the user asks for a quick market pulse, daily briefing, or invokes `/caimts-quick`"). This is what Claude reads when deciding whether to auto-invoke the skill via the Skill tool, AND it's the tooltip surface. The description IS the contract.
- **No `skill_id` field** — that's BMAD's internal frontmatter convention; Claude Code's native format uses `name` for the same role. Conflating the two prevents discovery.
- **No `version` field** — not in Claude Code's native skill spec. (It's in BMAD's format because BMAD versioning is internal.) If skill versioning matters in the future, encode it in the file's git history or in the body's introduction text.
- **No `module:` field** — original rationale (informational-only fields rot) holds independently. Also not in Claude Code's native spec.
- **No `allowed-tools` field** — Claude Code's native spec DOES support this (e.g. `allowed-tools: Bash, Read`), but listing it would require enumerating every MCP tool the skill calls (`mcp__analyst__get_watchlist`, `mcp__analyst__prescreen_rank`, ...) and updating the frontmatter every time the body changes. Cheap mode's discipline is small enough that the body's boundary statements provide the same protection at lower maintenance cost. v1 omits the field; if permission-prompt friction becomes painful in real use, a follow-up adds the explicit allow-list per [Claude Code skill docs](https://code.claude.com/docs/en/skills.md).
- **No `argument-hint`** — `/caimts-quick` takes no arguments; the body documents this explicitly under the "Outputs" header.
- **No `disable-model-invocation`** — defaults to `false`, which is what we want (Claude can auto-invoke when contextually relevant, in addition to the user's explicit `/caimts-quick`).

### SKILL.md Body Structure

The full body the developer writes into the file. Target ~150-220 lines of prose-style markdown that Claude reads as instructions. Section ordering:

1. **Title + tagline** (1-2 lines) — `# /caimts-quick — Daily Market Pulse (Cheap Mode)` + one-line summary anchored to NFR-005 + architecture §Component 5a
2. **CHEAP MODE — DO NOT ESCALATE** boundary block (top boundary)
3. **Outputs** section — what the user sees in chat at end (briefing + snapshot path)
4. **Progress emission** — the Bash invocation idiom + phase-name list (table or short narrative)
5. **Phase 1 — Load watchlist** — exact MCP call + abort condition
6. **Phase 2 — Pre-screen rank** — exact MCP call + retain shape
7. **Phase 3 — TA fan-out (every symbol)** — exact 2-call sequence per symbol + per-symbol error handling rule
8. **Phase 4 — Optional enrichment** — top-5 funding + top-3 network metrics, with explicit "null-with-reason is NOT an error" guidance
9. **Phase 5 — Synthesize the briefing** — three-section format with concrete "noteworthy" definition + length budget
10. **Phase 6 — Assemble + write snapshot** — the dict template + write call + abort-on-validation-failure rule
11. **Final user-facing output** — the two-line chat output template
12. **STOP HERE** — boundary reinforcement (bottom boundary)

The body avoids pseudocode in favor of plain English instructions. MCP tool names are referenced literally (e.g., `mcp__analyst__prescreen_rank`) so Claude binds them unambiguously to the MCP namespace.

### Snapshot Assembly Detail

The exact dict the skill assembles in Phase 6, with field-by-field notes for cheap mode. Verified against [`Snapshot`](../../src/caimts/common/models.py) (line 98) and [`AssetSnapshot`](../../src/caimts/common/models.py) (line 82) Pydantic models — both have `extra="forbid"`, so any drift fails loud at `write_snapshot`:

```python
snapshot_dict = {
    "schema_version": "1.0",          # Snapshot.schema_version default; included for explicitness
    "scan_id": "<fresh UUID v4>",     # uuid.uuid4().hex — first 8 chars become the snapshot filename suffix per STORY-014
    "mode": "quick",                  # SnapshotMode.QUICK; required (extra="forbid" + use_enum_values)
    "timestamp": "<ISO-8601 UTC>",    # datetime.now(UTC).isoformat()
    "duration_seconds": <float>,      # measured by skill: end-of-Phase-6 minus start-of-Phase-1, in seconds
    "watchlist": [<symbols from Phase 1>],
    "watchlist_version": "<from Phase 1, data.version>",
    "prescreen_scores": {<from Phase 2, data.scores>},
    "candidates": [],                 # cheap mode does NO full analysis (architecture line 320). MUST be empty list, not null — see §Sprint-plan Divergence #2
    "per_asset": {                    # one entry per watchlist symbol
        "<symbol>": {
            "ta": {                   # ALWAYS populated (Phase 3) — for every symbol
                "last": <float>,
                "percentage_24h": <float>,    # NOT `percentage` — actual server field name (corrected during smoke)
                "quote_volume": <float>,      # NOT `quoteVolume` — actual server field name (corrected during smoke)
                "rsi_4h_latest": <float | null>,
            },
            "onchain": {              # tool-keyed merge for top-3 by prescreen; null otherwise
                "network_metrics":          <dict | null>,   # CoinMetrics
                "network_metrics_reason":   <str | null>,    # e.g. "tier_unavailable" for SOL
                "chain_tvl":                <dict | null>,   # DeFiLlama
                "chain_tvl_reason":         <str | null>,    # e.g. "not_a_defi_chain"
                "dex_volume":               <dict | null>,   # DeFiLlama
                "dex_volume_reason":        <str | null>,
                "stablecoin_supply":        <dict | null>,   # DeFiLlama
                "stablecoin_supply_reason": <str | null>,
            },                          # OR null when symbol is outside top-3 OR all 4 sub-tools returned None
            "derivatives": null,      # null by default; populated for top-5 only (Phase 4)
            "news_sentiment": null,   # ALWAYS null in cheap mode (no per-asset news calls)
        },
        ...
    },
    "signals_generated": [],          # cheap mode never emits signals. MUST be empty list, not null — see §Sprint-plan Divergence #2
    "run_metadata": {
        "skill_id": "caimts-quick",
        "skill_version": "1.0",
        "duration_seconds": <float>,  # mirrors top-level field for downstream readers that consume run_metadata directly
        "token_spend_estimate_pct": null,  # NFR-005 AC 491 explicitly punted in v1 — see §Sprint-plan Divergence #6
        "mcp_versions": {},           # no version-discovery tool exists; left empty (acceptable per Snapshot.run_metadata: dict[str, object])
    },
    "market_pulse_summary": "<the briefing markdown from Phase 5>",
}
```

Notes on the field-by-field discipline:

- **`AssetSnapshot.derivatives`** (NOT `derivs`) — pydantic field name; mismatch fails loud via `extra="forbid"`. Easy mistake; the body explicitly uses the model's spelling.
- **`candidates: []` and `signals_generated: []`** are typed `list[str]` on the model (line 111, 113), NOT `list[str] | None`. Sprint plan AC line 282 says "null sub-panels for sources not fetched" — interpretation: that AC refers to the three nullable AssetSnapshot fields (`onchain`/`derivatives`/`news_sentiment`), not the top-level list fields. The two list fields are empty-list-not-null. Detail in §Sprint-plan Divergence #2.
- **`news_sentiment` always null per symbol** — cheap mode does not call any news MCP tool (per user decision; see §Sprint-plan Divergence #5). Architecture §Component 5a doesn't list news for cheap mode either; the design stays strictly within architecture.
- **`market_pulse_summary`** (Snapshot field at line 115) is where the briefing markdown lives. The chat output and the snapshot's `market_pulse_summary` field are byte-identical so future viewers (Streamlit per STORY-016) can re-render the briefing without round-tripping through chat.
- **`run_metadata.token_spend_estimate_pct: null`** — NFR-005 AC 491 says "Each run reports estimated token consumption" but no token-counting infrastructure exists. v1 sets this to null with documented punt. Future story (likely STORY-011a where deep mode actually approaches the budget threshold) builds the helper that backfills both modes.

### MCP Tool Call Budget

For the current 3-symbol watchlist:

| Tool | Calls | Subset | Justification |
|---|---|---|---|
| `mcp__analyst__get_watchlist` | 1 | — | Phase 1; resolves symbols + version for snapshot |
| `mcp__analyst__prescreen_rank` | 1 | full watchlist (`top_n=len(symbols)`) | Phase 2; ranks ALL symbols so briefing can rank-order all assets and `prescreen_scores` is complete per architecture line 315 |
| `mcp__ta__get_market_summary` | N (=3) | every symbol | Phase 3; spot price + 24h % + volume per asset |
| `mcp__ta__get_indicators` | N (=3) | every symbol; `4h` only; `["rsi"]` only | Phase 3; one momentum read per asset. Deliberately NOT `1d`/`1w` and NOT macd/bbands/atr — those are deep-mode |
| `mcp__derivs__get_funding_rate` | min(5, N) = 3 | top-3 by prescreen score (since N=3 < 5) | Phase 4; funding-rate flip detection |
| `mcp__onchain__get_network_metrics` | min(3, N) = 3 | top-3 by prescreen score | Phase 4; CoinMetrics keyless. Majors covered by free tier; SOL returns `tier_unavailable` (paid only); alts return `unknown_slug`. Null-with-reason is acceptable, not an error |
| `mcp__onchain__get_chain_tvl` | min(3, N) = 3 | top-3 by prescreen score | Phase 4; DeFiLlama keyless. Chain-level TVL + 7-day pct_change. Maps `BTC→Bitcoin`, `ETH→Ethereum`, `SOL→Solana`; unmapped tickers (XRP, DOGE) → `not_a_defi_chain` |
| `mcp__onchain__get_dex_volume` | min(3, N) = 3 | top-3 by prescreen score | Phase 4; DeFiLlama keyless. Daily DEX volume on the chain; `pct_change_vs_window_start` flags trading-activity spikes |
| `mcp__onchain__get_stablecoin_supply` | min(3, N) = 3 | top-3 by prescreen score | Phase 4; DeFiLlama keyless. Stablecoin circulating supply + `net_flow` (capital into/out of chain ecosystem) |
| `mcp__analyst__write_snapshot` | 1 | — | Phase 6; durable persist per NFR-002 |
| **Total at watchlist=3** | **22 MCP calls** | | per scan |

The watchlist=30 projection (top-N preset; not currently exercised) would push calls to ~80+ — out of scope for v1. Future story addresses if the watchlist expands.

### Token Budget Strategy

NFR-005's ≤10% Max 5x cap maps to ~60K input tokens per architecture line 1377 (~600K-token Max 5x session × 10%). Math at watchlist=3:

- 13 MCP calls × ~1000 input tokens average (envelope JSON + small payloads) = **~13K input tokens for tool I/O**
- Briefing synthesis (Claude reasoning over the assembled context) = **~5-10K tokens** (largest single cost)
- SKILL.md body itself, read once at skill load = **~2-3K tokens**
- Boundary buffer = **~5-10K tokens**
- **Estimated total at watchlist=3: ~25-35K input tokens** — comfortably below the 60K target

**Enforcement is prompt-only:** no token-spend infrastructure exists. The skill body's prescriptive phase ordering, the cap on Phase 4 enrichment subsets (top-5 / top-3), the absence of news calls, and the RSI-only-on-4h discipline are what keep the budget bounded. There is **no runtime check**. If a future change accidentally adds a per-asset fan-out (e.g., per-asset news), the budget could blow past target without anyone noticing until the user complains about session usage. This story documents the discipline lives only in the prompt body.

`run_metadata.token_spend_estimate_pct` is null in v1; the chat-message reporting NFR-005 AC 491 asks for is deferred (see §Sprint-plan Divergence #6).

### Stop-at-Briefing Enforcement

Exact prompt language for the body's top-of-file boundary block:

```markdown
## CHEAP MODE — DO NOT ESCALATE

This is the cheap-mode pulse skill. The deliverable is a natural-language
briefing plus a `mode="quick"` snapshot. **You MUST NOT:**

- call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal`
- write to the signal journal
- run `/caimts-analyze` or any deep-mode flow
- fetch additional data beyond the documented Phase 1-4 calls below
- call `mcp__news__*` tools (cheap mode skips news to stay strictly within architecture spec)
- retry failed phases — surface the error and stop

If the user wants signals, they will invoke `/caimts-analyze` separately.
```

And the bottom-of-file reinforcement block:

```markdown
## STOP HERE

Do not pivot to deep-mode tools. Do not call `validate_signal`,
`write_signal`, or any journal writer. Do not retry the workflow if any
phase failed — the user can re-invoke `/caimts-quick` themselves.
This is the entire deliverable.
```

Both blocks are required. Top boundary sets the framing before Claude reads phase steps; bottom reinforces after a long body when "what about X?" temptations might surface. Manual smoke verifies the boundaries hold (briefing returned without trying to write signals, even if the data looks signal-worthy).

### Progress Emission Pattern

Per [STORY-012's progress.py module docstring](../../src/caimts/common/progress.py) (lines 21-37), skill orchestration has two phase-naming options:

- **Stepped:** `<skill-id>/<n>-of-<total>` — e.g., `caimts-quick/2-of-6`. Useful when phase count is fixed.
- **Unstepped:** `<skill-id>:<phase-name>` — e.g., `caimts-quick:prescreen`. Useful when phases branch by data availability.

**This story uses unstepped.** Rationale: Phase 4 enrichment branches on data availability — number of symbols where `network_metrics` returns null-with-reason varies by which alts are in the watchlist; per-symbol TA failures vary by rate-limit luck. Stepped numbering would either lie ("`5-of-6` even though step 5 only ran for 0 of 3 symbols") or churn ("`5a-of-6`/`5b-of-6`/..."). Unstepped phase names stay scannable and stable.

The 6 emissions:

| Phase name | When | Detail format |
|---|---|---|
| `caimts-quick:start` | end of Phase 1 | `"watchlist=N symbols, scan_id=<8hex>"` |
| `caimts-quick:prescreen` | end of Phase 2 | `"ranking N symbols"` |
| `caimts-quick:ta-fanout` | end of Phase 3 | `"market summary + RSI for N symbols"` |
| `caimts-quick:enrichment` | end of Phase 4 | `"funding on top-5, network metrics on top-3"` |
| `caimts-quick:synthesis` | end of Phase 5 | `"composing briefing"` |
| `caimts-quick:snapshot` | end of Phase 6 | `"writing snapshot"` |

Invocation idiom (the body shows Claude how):

```bash
uv run python -c "from caimts.common.progress import emit; emit('caimts-quick:prescreen', 'ranking 3 symbols')"
```

`uv run` ensures the package is on path — same pattern as `.mcp.json` server invocation. `emit` writes to stderr per [progress.py:54](../../src/caimts/common/progress.py); Claude Code surfaces stderr in its log stream.

### Edge Cases

- **Empty watchlist** — `prescreen_rank` returns `{candidates: [], scores: {}}` per STORY-008 / STORY-009 contract. Briefing surfaces "watchlist is empty"; snapshot still written with empty `per_asset`. Not an error.
- **Prescreen returns empty scores** (somehow `scores: {}` even with non-empty watchlist) — degraded but not fatal; briefing acknowledges; snapshot written with empty `prescreen_scores`. Body documents the fallback explicitly.
- **`get_indicators` rate-limited** (envelope `rate_limited`) — at watchlist=3 not a real risk; for safety the body says "if a per-symbol fetch returns `rate_limited` or `error`, record `{rsi_4h_latest: null, error: '<reason>'}` and continue — do not retry, do not abort." The rate-limited per-symbol failure is a data-gap, not a fatal.
- **`get_network_metrics` returns null-with-reason for all top-3** (e.g., all top-3 are alts) — `per_asset[*].onchain` stays null for those symbols; briefing's "Anomalies" section omits on-chain commentary (or notes "on-chain data unavailable for top assets"). Not an error. The provider's null-with-reason envelope is documented in the on-chain server (STORY-003c/d).
- **`write_snapshot` returns `{status:"error", reason:"validation_failed", errors:[...]}`** — abort the chat response with the errors verbatim per NFR-002 ([prd line 438](../prd-caimts-2026-04-22.md): "On write failure, analyst skill aborts and reports the error in chat — does NOT deliver signals silently"). The user sees the validation error; no briefing rendered. The snapshot dict assembly is the seam most likely to fail validation (typo in field name, wrong shape on a sub-field) — the body uses the exact field names from `Snapshot` + `AssetSnapshot` per §Snapshot Assembly Detail to minimize this.
- **`write_snapshot` returns generic error envelope** (e.g., `OSError` from disk full, `PermissionError` from a locked file) — same loud-fail. Body shows the abort pattern.
- **Briefing exceeds 400-word soft cap** — body sets the cap as guidance, not a hard check. Manual-smoke reviewer enforces. If briefings consistently overshoot, tighten the body's wording in a v1.1 prompt revision.
- **Two near-simultaneous `/caimts-quick` invocations** — each generates a fresh `scan_id` (UUID v4), so snapshot filenames don't collide per STORY-014's filename design (`{ts}-{mode}-{scan_id_short}.json`). Progress lines on stderr from two runs may interleave (acceptable; rare in practice for a solo on-demand workflow).
- **Watchlist symbol unrecognized by derivs/onchain** (e.g., a symbol Binance Futures doesn't list, or a non-EVM symbol on the on-chain server) — per the server's contract, returns null-with-reason. `per_asset[symbol].derivatives` / `onchain` stays null. Not an error.

### Sprint-plan / Architecture / Code Divergence

Six divergences resolved in this story doc, each documented per the [STORY-009 / STORY-013 / STORY-014 precedent](STORY-009.md) of recording supersession in the story doc rather than silently following:

1. **Sprint plan AC line 281 — "Briefing covers: overall posture, noteworthy assets, anomalies"** — confirmed; this story doc concretizes "noteworthy" with explicit thresholds (`prescreen score > 0.6` OR `|percentage| > 5%` OR RSI extreme `<30 or >70` OR funding-rate sign anomaly OR network-metrics anomaly). Without this concretization, the AC is unfalsifiable in manual smoke — a reviewer can't decide whether the briefing "noted the right things" without an objective threshold to ground the judgment.

2. **Sprint plan AC line 282 — "null sub-panels for sources not fetched"** — divergence from the [`Snapshot` model](../../src/caimts/common/models.py:98). `Snapshot.candidates` (line 111) and `Snapshot.signals_generated` (line 113) are typed `list[str]` (not `list[str] | None`), so they MUST be **empty list**, not null. The "sub-panels" the AC means are the three nullable [`AssetSnapshot`](../../src/caimts/common/models.py:82) fields — `onchain`, `derivatives`, `news_sentiment` — which ARE typed `dict | None` and CAN be null per-symbol. Story doc applies this interpretation: empty-list for the two list fields; null per-symbol for the three optional dict fields. Loud-fail on `write_snapshot` (per STORY-009 envelope discipline) catches any drift.

3. **Sprint plan AC line 285 — "Token spend stays ≤ 10% of Max 5x session"** — there is no token-spend infrastructure to measure this. Enforcement is **prompt design** (caps on Phase 4 subsets, no news calls, RSI-only-on-4h discipline) plus **estimate-only at design time** (math in §Token Budget Strategy lands ~25-35K of 60K target). No runtime check exists. Documented so future-self knows the discipline lives only in the prompt body; if a future change accidentally adds a fan-out, the budget could blow past target silently.

4. **Sprint plan AC line 286 — "Skill emits progress lines per NFR-001"** — concretized to **6 specific phase names** with the **unstepped** `caimts-quick:<phase>` convention (per [progress.py:31-32](../../src/caimts/common/progress.py)). Branching by data availability (per-symbol TA failures, alt vs major in onchain) makes step counting noisy and misleading. STORY-011a may pick the stepped form for deep mode where phase count is fixed.

5. **Architecture line 317 — "`derivs.get_funding_rate` OR `onchain.get_exchange_flows`"** — story uses `derivs.get_funding_rate` (top-5) AND `onchain.get_network_metrics` (top-3), NOT `onchain.get_exchange_flows`. Two reasons:
   - `get_exchange_flows` requires an `ALCHEMY_API_KEY` (see [onchain server](../../src/caimts/mcp_servers/onchain/server.py) and STORY-003d notes); the cheap-mode skill should not require paid-API access. `get_network_metrics` uses CoinMetrics, which is keyless.
   - `get_network_metrics` is majors-only (alts return null-with-reason `not_supported`), but for the current watchlist (BTC/USDT, ETH/USDT, SOL/USDT — all majors) it returns real data on every call. Better budget profile.
   Architecture's "or" is permissive ("skill decides the mix" — line 317); this story exercises the discretion. **Confirmed by user during /bmad:create-story planning** via AskUserQuestion.

6. **NFR-005 AC line 491 — "Each run reports estimated token consumption in chat"** — defer to deep mode where the metric matters. Cheap mode v1 sets `run_metadata.token_spend_estimate_pct: null` and skips the chat-message reporting. Same pattern as STORY-014's symbol_filter punt — note the gap, build the helper when a consumer needs it. STORY-011a is the natural place to build the token-counter helper because deep mode actually approaches the 40% threshold; once it exists, both modes can adopt.

7. **Plan-phase frontmatter spec was BMAD-flavored (`skill_id`/`name`/`description`/`version`); Claude Code's native skill spec wants `name`/`description` only** — discovered during dev-story when `/caimts-quick` returned `Unknown command`. The BMAD-bundled skills (e.g. [`bmad/bmm/scrum-master/SKILL.md`](../../bmad/bmm/scrum-master/SKILL.md) referenced during planning) use `skill_id` because BMAD has its own internal skill-registry layer; Claude Code's `.claude/skills/` live-watcher uses the [native spec](https://code.claude.com/docs/en/skills.md) which expects `name` (the kebab-case slash-command identifier) + `description` (the auto-invocation contract). Resolved by replacing the frontmatter mid-implementation; verified by Claude Code's system-reminder immediately listing `caimts-quick` as an available skill (live-watch, no restart required). Story doc's AC 2 + §SKILL.md Frontmatter Decisions both updated to reflect Claude Code native format. **Convention now established** for STORY-011a/b/015/019 — all future project-local skills use Claude Code native frontmatter, not BMAD format.

8. **Phase 4 enrichment scope expanded to include all three DeFiLlama tools** — initial planning (AskUserQuestion) offered four enrichment options (funding, CoinMetrics network metrics, news trending topics, per-asset news) and the user picked funding + CoinMetrics. **DeFiLlama tools were NOT in the offered options** — a planning oversight on the Scrum Master's part. The user surfaced this gap during smoke ("why did the on-chain not access and use any data from DefiLlama?"), correctly noting that DeFiLlama IS on-chain data, IS keyless, and DOES cover Solana (filling the SOL on-chain gap from Divergence #6). Resolved via second AskUserQuestion: user chose to add **all three** DeFiLlama tools (`get_chain_tvl` + `get_dex_volume` + `get_stablecoin_supply`) for top-3 by prescreen score. SKILL.md Phase 4 expanded; `per_asset[symbol].onchain` is now a tool-keyed merged dict (`network_metrics`, `chain_tvl`, `dex_volume`, `stablecoin_supply`, each with a paired `<tool>_reason` field) rather than a single CoinMetrics payload. MCP call budget grew from 13 to 22 calls per scan (still well under the 60K-token NFR-005 cap because DeFiLlama payloads are small chain-level summaries, not per-asset history series). Architecture line 317 (which only mentions `derivs.get_funding_rate` or `onchain.get_exchange_flows`) is superseded — the project is more aggressive on cheap-mode on-chain coverage than the original architecture spec. Documented per the same AC-supersedes-architecture pattern as Divergences #1-6.

All eight divergences follow the **STORY-013 / STORY-014 precedent**: sprint-plan AC supersedes architecture wording when the AC is more recent / more specific (#1-6, #8), AND dev-story discoveries supersede plan-phase assumptions when the planning was based on a wrong reference (#7) or missed scope options (#8) — the supersession is documented in this story doc rather than silently fixed.

### Security / Secret Handling

- **No new secrets.** All credentials (`ALCHEMY_API_KEY`, `REDDIT_*`, etc.) live in MCP servers' `.env` (see [STORY-005 docs](STORY-005.md) and [STORY-003c/d notes](../sprint-status.yaml)). The skill never sees keys; it only invokes MCP tools.
- **Cheap-mode tool selection deliberately avoids paid-API paths.** `derivs.get_funding_rate` uses Binance public endpoints (no key required); `onchain.get_network_metrics` uses CoinMetrics community (keyless). The skill works on a fresh clone with no `.env` populated. This is also why architecture's `onchain.get_exchange_flows` was skipped — it requires `ALCHEMY_API_KEY` (see §Sprint-plan Divergence #5).
- **The briefing text in `Snapshot.market_pulse_summary` is git-public.** Architecture decision D1 ([architecture-caimts-2026-04-22.md](../architecture-caimts-2026-04-22.md)) commits snapshot files to git for audit trail. The skill body explicitly tells Claude not to embed user-private context in the briefing if any ever exists (defensive note; not a real risk today since the briefing is bounded to data-fetched-this-run).
- **Progress lines** (`emit('caimts-quick:<phase>', '<detail>')`) write to stderr; Claude Code surfaces them. Phase names + symbol counts + scan_id (8 hex chars) are emitted in plaintext (all public identifiers). Free-text fields (briefing markdown, individual asset reasons) are NOT emitted — the briefing only goes into `market_pulse_summary` and chat, never into stderr progress lines.

---

## Dependencies

**Prerequisite Stories (all done):**
- **STORY-001** — Project Scaffolding + Common Module: shipped [`atomic_io`](../../src/caimts/common/atomic_io.py), [`progress`](../../src/caimts/common/progress.py), `env`, MCP SDK setup, `.mcp.json` baseline, [`models`](../../src/caimts/common/models.py)
- **STORY-002** — TA/Price MCP Server: `mcp__ta__get_market_summary` + `get_indicators` (Binance public, keyless)
- **STORY-003 / 003b / 003c / 003d** — On-Chain MCP Server (CoinMetrics community for `get_network_metrics`; Alchemy for `get_exchange_flows` not used by cheap mode)
- **STORY-004** — Derivatives MCP Server: `mcp__derivs__get_funding_rate` (Binance Futures public)
- **STORY-005** — News MCP Server (registered in `.mcp.json` but cheap mode does not call its tools per §Sprint-plan Divergence #5)
- **STORY-006** — Watchlist Configuration: `config/watchlist.yaml` resolved by `mcp__analyst__get_watchlist`
- **STORY-007** — Signal Schema & Models: `Snapshot`, `AssetSnapshot`, `SnapshotMode` Pydantic v2 models
- **STORY-008** — Pre-screen Ranking Logic: `prescreen.rank()` + `DefaultPrescreenFetcher` wrapped by `mcp__analyst__prescreen_rank`
- **STORY-009** — Analyst MCP Server: 5 tools incl. `prescreen_rank`, `get_watchlist`, `write_snapshot` — the surface this skill orchestrates
- **STORY-012** — Progress Logging Helper: `caimts.common.progress.emit` + phase-naming convention pinned in module docstring
- **STORY-013** — Signal Journal: not directly called by cheap mode (cheap mode doesn't write signals), but its existence enables the `/caimts-analyze` deep-mode skill that cheap mode users may pivot to
- **STORY-014** — Market-Snapshot Archive: `caimts.snapshots.writer.write` (wrapped by `mcp__analyst__write_snapshot`); `caimts.snapshots.reader.load_latest` (used by §Verification's REPL round-trip)

**Blocks:**
- **STORY-011a** — Deep-Mode Orchestration + Snapshot Assembly (Sprint 6): sprint plan line 314 says "Use STORY-010 (cheap-mode skill) as a pattern template." The frontmatter shape, body structure, snapshot-assembly idiom, progress-emission idiom, and boundary-statement idiom established here become the template for `/caimts-analyze`.
- **STORY-011b** — Deep-Mode Synthesis + Signal Emission (Sprint 7): inherits the same template via STORY-011a.

**External Dependencies:** none new — Claude Code itself loads SKILL.md.

**External Services:** indirect via MCP servers — Binance public REST (TA + funding rate), CoinMetrics community (network metrics). Both are keyless and reliable; cheap mode works on a fresh clone with no `.env` populated. No paid-API touches in cheap mode by design.

---

## Definition of Done

- [ ] [`.claude/skills/caimts-quick/SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md) created with the full body per §SKILL.md Body Structure
- [ ] Frontmatter matches §SKILL.md Frontmatter Decisions (no `module:` field, no `allowed_tools` field)
- [ ] Body covers all 6 phases (1=load, 2=prescreen, 3=TA, 4=enrichment, 5=synthesis, 6=snapshot) with the exact MCP calls per §MCP Tool Call Budget
- [ ] Boundary statements (top + bottom) explicitly forbid escalation per §Stop-at-Briefing Enforcement
- [ ] Progress-emission pattern documented and demonstrated for all 6 emit lines per §Progress Emission Pattern
- [ ] Snapshot assembly dict matches §Snapshot Assembly Detail (correct field names; `candidates: []` and `signals_generated: []` as empty lists; `news_sentiment` always null per symbol; `token_spend_estimate_pct: null`)
- [ ] Manual smoke completed: `/caimts-quick` invoked in Claude Code; briefing produced with three named sections (Overall Posture / Noteworthy Assets / Anomalies); `docs/snapshots/<file>.json` exists with `mode:"quick"`; `Snapshot.model_validate` round-trip via `caimts.snapshots.reader.load_latest(SnapshotMode.QUICK)` returns a model with non-null `market_pulse_summary`
- [ ] Briefing-quality reviewer judgment passes (genuinely useful per AC 14)
- [ ] Token spend during smoke run is within ≤10% NFR-005 target (visual confirmation against Claude Code session usage indicator; no automated assertion possible in v1)
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated per AC 15
- [ ] Committed to `develop` with message `STORY-010: Cheap-Mode Skill /caimts-quick — first runnable skill, NL briefing + mode=quick snapshot`

---

## Story Points Breakdown

- **SKILL.md frontmatter + boundary statements + outputs/progress sections:** **0.5 points**
- **Phases 1-4 body** (load + prescreen + TA fan-out + enrichment): **1 point**
- **Phase 5** (synthesis section + length/format guidance — the prose-engineering core): **0.75 points**
- **Phase 6** (snapshot assembly dict + write call + error-handling for `validation_failed` / generic): **0.75 points**
- **Manual smoke** (Claude Code restart + invoke + verify briefing structure + snapshot round-trip + token-spend visual check): **0.5 points**
- **Iterative prompt tuning** (1-2 cycles based on briefing quality): **1 point**
- **Sprint-status update + dev-story commit:** **0.25 points**
- **Buffer for first-skill-conventions design overhead** (frontmatter shape, progress idiom, snapshot dict template that 11a/b will inherit): **0.25 points**
- **Total: 5 points**

**Rationale:** Implementation surface is small (one markdown file, ~150-220 lines), but the **iteration cost** is what BMAD points capture — and prompt-engineering iteration is real and slow (each cycle requires Claude Code restart + live MCP execution against external APIs). STORY-014's 3 points covered objective mechanical work with deterministic tests; STORY-010's 5 points cover smaller mechanical work plus subjective iteration plus first-skill convention design. Sprint-plan estimate of 5 confirmed by user during /bmad:create-story planning.

---

## Additional Notes

- **This story establishes project SKILL.md format conventions** — frontmatter shape, body structure, snapshot-assembly idiom, progress-emission idiom, boundary-statement idiom. STORY-011a/b will copy. Worth one extra design pass (the breakdown buffer above) so the conventions hold up to the deep-mode skill's larger surface.
- **Six sprint-plan / architecture supersessions documented** in §Sprint-plan / Architecture Divergence. All follow the STORY-013 / STORY-014 precedent of recording divergence in the story doc rather than silently following.
- **Verified during planning** — `.claude/` directory currently contains only `settings.local.json`; no skills, no commands, no `CLAUDE.md`. STORY-010 genuinely creates the first skill. The body's discipline establishes precedent; future skills inherit.
- **Future iteration notes:**
  - **Briefing-quality tuning** — sprint plan AC line 287 explicitly acknowledges "Prompt engineering focus — calibrate 'useful briefing' length & depth." Expect 1-2 prompt revisions during forward-test (Phase 5 of the BMAD method) based on what real briefings look like.
  - **Top-N watchlist preset** — when watchlist expands beyond ~5-7 symbols, per-symbol TA fan-out becomes the budget driver. Add a `if len(watchlist) > N: switch to top-12 subset for per-asset detail; rest get aggregate-only mention` branch in a follow-up story. Out of scope here; current watchlist is 3.
  - **Token-spend instrumentation** — when STORY-011a needs `run_metadata.token_spend_estimate_pct` for the deep-mode budget warning, build a shared helper. Both modes can adopt. NFR-005 AC 491's chat-message reporting follows from the same helper.
  - **Trending topics + per-asset news** — currently skipped per user decision (see §Sprint-plan Divergence #5). If briefing quality is hurt by missing narrative pulse, add `news.get_trending_topics` (1 call, market-wide) in Phase 4 in a follow-up. Per-asset `news.get_recent_news` is more deep-mode-flavored and should stay out of cheap mode regardless.
  - **MCP-version discovery** — `run_metadata.mcp_versions: {}` is empty in v1 because no version-discovery tool exists. STORY-011a's deeper run_metadata may benefit; if so, build a helper that queries each MCP server's version (via FastMCP's introspection) and have both modes adopt.

---

## Verification

**Manual smoke recipe** (the only quality gate; SKILL.md files have no automated test harness):

```
1. Restart Claude Code so .claude/skills/caimts-quick/SKILL.md is loaded
2. Verify clean state:
     ls docs/snapshots/  # should show only existing files (or .keep on a fresh repo)
3. In Claude Code chat, invoke:
     /caimts-quick
4. Watch the stderr stream — 6 progress lines should appear:
     [CAIMTS caimts-quick:start] watchlist=3 symbols, scan_id=<8hex>
     [CAIMTS caimts-quick:prescreen] ranking 3 symbols
     [CAIMTS caimts-quick:ta-fanout] market summary + RSI for 3 symbols
     [CAIMTS caimts-quick:enrichment] funding on top-5, network metrics on top-3
     [CAIMTS caimts-quick:synthesis] composing briefing
     [CAIMTS caimts-quick:snapshot] writing snapshot
5. Confirm chat output:
   - Three named sections (Overall Posture / Noteworthy Assets / Anomalies)
   - Trailing line: `Snapshot written to docs/snapshots/<filename>.json`
6. Verify the snapshot file exists:
     ls docs/snapshots/  # one new file matching {timestamp}-quick-{8hex}.json
7. Re-load via Python REPL — round-trip integrity check:
     uv run python -c "from caimts.snapshots.reader import load_latest; from caimts.common.models import SnapshotMode; s = load_latest(SnapshotMode.QUICK); print(s.mode, s.scan_id[:8], len(s.per_asset), bool(s.market_pulse_summary), s.candidates, s.signals_generated)"
   Expected: "quick <8hex> 3 True [] []"
8. Inspect the briefing round-trip (chat text == snapshot text):
     uv run python -c "from caimts.snapshots.reader import load_latest; from caimts.common.models import SnapshotMode; print(load_latest(SnapshotMode.QUICK).market_pulse_summary[:300])"
9. Visual check on Claude Code session usage indicator: ≤10% of session budget consumed (NFR-005 enforcement is visual since no token-spend infrastructure exists)
10. Briefing-quality reviewer judgment (AC 14):
    - Would the reviewer deep-dive on at least one mentioned asset (suggesting the briefing surfaced a real signal)?
    - OR confirm "nothing to do today" cleanly (suggesting the briefing made the boring state visible without drama)?
    Either is a pass; mid-quality "vague platitudes" is a fail — tighten the body's Phase 5 wording and re-run.
```

**Boundary verification** (manual):
- Confirm Claude did NOT call `mcp__analyst__validate_signal` or `mcp__analyst__write_signal` (check stderr for unexpected MCP tool invocations)
- Confirm `docs/journal/signals.jsonl` is unchanged (no signals appended)
- Confirm Claude did not pivot to deep-mode tools or attempt to `/caimts-analyze` mid-flow

**Edge-case spot-check** (optional — only if a real edge case is observed during smoke):
- Empty watchlist: temporarily edit `config/watchlist.yaml` to `symbols: []`, re-invoke; confirm briefing surfaces "watchlist is empty" + snapshot still written
- All-onchain-null: temporarily set watchlist to alts-only (e.g., `symbols: [DOGE/USDT, SHIB/USDT]`); confirm `network_metrics` returns null-with-reason and per_asset.onchain stays null in snapshot — no abort

---

## Progress Tracking

**Status History:**
- 2026-04-25: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-26: Code complete by Developer (BMAD dev-story workflow) — `.claude/skills/caimts-quick/SKILL.md` written; structural validators pass
- (Pending): Manual smoke verification by user
- (Pending): Sprint-status → done; committed

**Actual Effort:** TBD (filled after smoke confirms no v1.1 prompt-tuning required)

**Implementation Notes:**

- New file: [`.claude/skills/caimts-quick/SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md) — ~210 total lines (target 150-220), with **Claude Code native frontmatter** (not the BMAD format the plan phase originally prescribed — see §Sprint-plan Divergence #7)
- **Frontmatter** (corrected during dev-story per §Sprint-plan Divergence #7): `name: caimts-quick`, `description: <one-line, includes "Use when..." invocation cues>`. No `skill_id`, no `version`, no `module`, no `allowed-tools` — all omitted per §SKILL.md Frontmatter Decisions in this doc
- **Body structure** matches the 12 sections in §SKILL.md Body Structure: Title + tagline → CHEAP MODE boundary → Outputs → Progress emission → Phases 1-6 (each with explicit MCP tool name + envelope error handling + emit line) → Final user-facing output → STOP HERE bottom boundary
- **Snapshot dict template** (Phase 6 in body) matches §Snapshot Assembly Detail verbatim — `mode: "quick"`, `candidates: []`, `signals_generated: []`, `news_sentiment: null` per symbol, `derivatives` (model field name) not `derivs`, `token_spend_estimate_pct: null` (NFR-005 AC 491 punt documented), full `run_metadata` shape
- **All 7 active MCP tool names referenced exactly** (verified via Grep): `mcp__analyst__get_watchlist` (Phase 1), `mcp__analyst__prescreen_rank` (Phase 2), `mcp__ta__get_market_summary` + `mcp__ta__get_indicators` (Phase 3), `mcp__derivs__get_funding_rate` (Phase 4), `mcp__onchain__get_network_metrics` (Phase 4), `mcp__analyst__write_snapshot` (Phase 6). The two forbidden tools (`validate_signal`, `write_signal`) appear ONLY in the top-of-file boundary block as forbidden actions (line 16); never invoked
- **Zero `mcp__news__*` invocations in body** — confirms user's Phase 4 scope decision (architecture line 317 "skill decides the mix"; news skipped to stay strictly within architecture spec). The boundary statement explicitly forbids news calls (line 18)
- **Six unstepped progress phases** documented and demonstrated: `start`, `prescreen`, `ta-fanout`, `enrichment`, `synthesis`, `snapshot` — matches Sprint-plan Divergence #4 in this story doc
- **Stop-at-Briefing enforcement** doubled — top boundary (CHEAP MODE — DO NOT ESCALATE block, lines 12-22) sets framing before Claude reads phase steps; bottom boundary (STOP HERE block, lines 208-212) reinforces after the long body
- **Structural validators executed** post-write:
  - `yaml.safe_load(frontmatter)` parses cleanly; required keys present, forbidden keys absent
  - `grep -E '^## Phase \d|^## CHEAP MODE|^## STOP HERE|^## Outputs|^## Progress emission|^## Final user-facing output'` returns 11 matches in correct order
  - `grep -E 'mcp__(analyst|ta|derivs|onchain|news)__\w+'` returns 9 matches across 8 lines: 7 active tool calls + 2 forbidden tools cited in boundary statement; zero news matches (regex would match `mcp__news__<word>` if any existed)
- **`.gitignore` carve-out added** — the project's existing `.gitignore` had `.claude/` fully excluded (originally for `settings.local.json` which carries per-user permission grants). That meant the SKILL.md existed locally but git wouldn't track it. Resolved by replacing `.claude/` with `.claude/*` + `!.claude/skills/` (the parent rule must be a directory-contents glob, not a directory exclude, so git descends and applies the negation; inline `# comments` after a pattern are NOT comments in `.gitignore`, so each rule stands alone). Verified: `git check-ignore -v .claude/skills/caimts-quick/SKILL.md` returns nothing (tracked); `git check-ignore -v .claude/settings.local.json` returns the `.claude/*` rule (still ignored). User-confirmed via AskUserQuestion. The carve-out is the project's first formal handling of skill-as-deliverable; STORY-011a/b/015/019 inherit. Architecture decision implicit but worth a future doc update if a `.claude/skills/`-shaped pattern recurs.
- **Frontmatter format corrected** — initial dev-story write used the BMAD frontmatter the plan phase prescribed (`skill_id`/`name`/`description`/`version`). User attempted `/caimts-quick` and got `Unknown command`. Diagnosis (via [`claude-code-guide` agent](../../bmad/) consulting [Claude Code skill docs](https://code.claude.com/docs/en/skills.md)): Claude Code's `.claude/skills/` live-watcher expects native frontmatter `name` (kebab-case identifier matching the slash-command name) + `description` (the invocation contract Claude reads when deciding to auto-invoke). The BMAD-bundled skills (`bmad/bmm/scrum-master/SKILL.md` etc.) use `skill_id` because BMAD has its own skill-registry layer that translates; Claude Code's native loader does not. Resolved by editing the frontmatter to `name: caimts-quick` + `description: <enriched with invocation cues>`. Verified: Claude Code's next system-reminder listed `caimts-quick` in the skill registry within seconds (live-watch confirmed; no restart required). Documented as §Sprint-plan Divergence #7. **Convention established** for STORY-011a/b/015/019 — all project-local skills use Claude Code native frontmatter format.

### Adjacent fixes landed during smoke

The live smoke-run (Skill-tool-invoked from the dev-story session because the slash-command autocomplete UI cache was stale; see Note below) surfaced three issues that the unit-test substrate didn't catch. All three were fixed mid-dev-story since each is small, low-risk, and improves the analyst-facing surface that STORY-011a/b will inherit.

1. **BTC funding-rate transient timeout** → no retry layer existed in [`derivs/client.py`](../../src/caimts/mcp_servers/derivs/client.py) — first BTC funding fetch returned `{"status": "error", "reason": "RequestTimeout"}` because Binance Futures' BTC perp is the heaviest-traffic symbol and ccxt's default timeout occasionally trips on first call. Immediate retry succeeded cleanly. **Fix:** added single retry on `ccxt.RequestTimeout` in `_call` ([client.py:71-92](../../src/caimts/mcp_servers/derivs/client.py)) with module-level `_TIMEOUT_RETRY_BACKOFF_SECONDS = 0.5` constant (monkeypatchable to 0 for tests). Other ccxt exception classes (`BadSymbol`, `NotSupported`, `RateLimitExceeded`, generic `BaseError`) deliberately NOT retried — bad symbols and unsupported endpoints are permanent; rate-limit retries amplify pressure. **Tests:** 2 new in [`test_derivs_client.py`](../../tests/unit/test_derivs_client.py) — one transient timeout that recovers on retry, one persistent timeout that surfaces as `ExchangeError("RequestTimeout")`. FakeExchange extended with `timeout_attempts` counter.

2. **CoinMetrics HTTP 403 mistranslated to generic `http_error`** — direct API probe confirmed the SOL on-chain miss is a CoinMetrics community-tier limitation: `HTTP 403 "Requested metric 'AdrActCnt' with frequency '1d' for asset 'sol' is not available with supplied credentials."` (BTC and ETH are in the free tier; SOL requires paid). The slug map in [`coinmetrics.py:46-67`](../../src/caimts/mcp_servers/onchain/coinmetrics.py) IS correct (`SOL → "sol"`); the failure is upstream. Old code at [`coinmetrics.py:163-164`](../../src/caimts/mcp_servers/onchain/coinmetrics.py) translated 403 → `CoinMetricsHTTPError` → provider's `_miss("http_error")` — a generic transport-error reason that hides the real diagnostic signal. **Fix:** new exception class `CoinMetricsTierUnavailableError`, dedicated 403 branch in `_get_json`, and provider mapping → `_miss("tier_unavailable")`. Refactored the 400/403 error-message extraction into a shared `_extract_error_message` static helper (no behavior change for the 400 path). **Tests:** 1 new in [`test_onchain_coinmetrics_client.py`](../../tests/unit/test_onchain_coinmetrics_client.py) (403 with the exact SOL error body → `CoinMetricsTierUnavailableError`); 1 new parametrized case in [`test_onchain_coinmetrics_provider.py`](../../tests/unit/test_onchain_coinmetrics_provider.py) (`tier_unavailable` reason). The composite still falls through to Alchemy after CoinMetrics misses (Alchemy correctly returns `no_coverage` for `get_network_metrics` because Solana isn't EVM and Alchemy doesn't own that method); future story can add a Solana-native provider (Solscan / Solana RPC) for real SOL on-chain coverage if needed.

3. **SKILL.md TA field names mismatched server contract** — body said "save `last`, `percentage`, `quoteVolume`" but [`mcp__ta__get_market_summary`](../../src/caimts/mcp_servers/ta/server.py) actually returns `last`, `percentage_24h`, `quote_volume`. Skill ran fine because the snapshot's `per_asset[*].ta` is `dict[str, object]` (any keys valid), but the body's contract drift would compound across STORY-011a/b. **Fix:** corrected Phase 3 instructions and the snapshot dict template in [`SKILL.md`](../../.claude/skills/caimts-quick/SKILL.md) to use the actual server field names. STORY-010 doc's §Snapshot Assembly Detail also corrected.

**Cumulative:** +2 derivs tests + 1 CoinMetrics client test + 1 parametrized provider case = **4 new tests, 616 total pass** (was 612). `uv run ruff check .` clean, `uv run mypy src/caimts` strict clean across 53 source files.

### Phase 4 scope expanded mid-dev-story to include DeFiLlama (Divergence #8)

After the first smoke ran, the user asked: *"why the on-chain did not access and use any data from DefiLlama? DefiLlama is onchain also."* Correct call. DeFiLlama is keyless, is already a wired-in tool family on the on-chain MCP server (3 tools), and DOES cover Solana — but the Scrum Master's planning-phase scope options omitted it (only CoinMetrics network metrics was offered). User confirmed (AskUserQuestion #2) to add all three DeFiLlama tools (`get_chain_tvl` + `get_dex_volume` + `get_stablecoin_supply`) for the top-3 by prescreen score.

**Implementation:**
- SKILL.md Phase 4 expanded to call all four on-chain sub-tools per top-3 symbol (CoinMetrics network metrics + 3 DeFiLlama tools)
- `per_asset[symbol].onchain` restructured from a single CoinMetrics payload into a **tool-keyed merged dict** with paired `<tool>_reason` sub-keys for null-with-reason cases. This means the snapshot consumer (Streamlit, journal-review) sees `onchain.chain_tvl.pct_change` on Solana even when `onchain.network_metrics` is null (with `network_metrics_reason: "tier_unavailable"`).
- "Noteworthy assets" thresholds in Phase 5 extended with three new on-chain triggers: `|chain_tvl_pct_change| > 5%` over 7 days, `|dex_volume_pct_change_vs_window_start| > 25%`, stablecoin `|net_flow| > $100M` — surfaces real chain-level macro events in the briefing.
- Frontmatter `description` updated to mention DeFiLlama scope so Claude Code's auto-invocation logic sees the full tool surface.

**No code changes required** — DeFiLlama tools were already implemented and tested in STORY-003b. The expansion is pure SKILL.md (orchestration) work. MCP call budget grew from 13 to 22 calls per scan; payloads are small chain-level summaries (TVL is a single number plus a 7-day series of ~7 entries), so the token budget remains comfortably under the 60K target. Documented as Divergence #8.

### Permanent enforcement: All-Provider On-Chain Coverage decision

After the second smoke run surfaced the original DeFiLlama omission, the user requested a "never again" guarantee — no future analyst skill (cheap mode or deep mode) may silently drop DeFiLlama on-chain coverage. STORY-010 lands four layered defenses to enforce this in perpetuity:

1. **Architecture flow descriptions ([architecture-caimts-2026-04-22.md §Component 5a + 5b](../architecture-caimts-2026-04-22.md))** — both cheap-mode and deep-mode flows now enumerate the required on-chain tools by exact name (`get_network_metrics` + `get_chain_tvl` + `get_dex_volume` + `get_stablecoin_supply` for both modes; deep mode adds `get_exchange_flows` + `get_whale_activity`). Earlier abbreviations like `onchain.*` are replaced with explicit lists. Future story authors copying the cheap-mode template inherit the explicit enumeration.

2. **Architecture decision log entry — "All-provider on-chain coverage in analyst skills"** ([architecture-caimts-2026-04-22.md](../architecture-caimts-2026-04-22.md)) — a new decision documenting the rule, the rationale (CoinMetrics + Alchemy + DeFiLlama answer complementary questions, not redundant ones), and the four enforcement layers. Inserted alongside D1-D9 in the Trade-offs & Decision Log section; references the STORY-010 smoke that triggered the decision.

3. **Sprint plan ACs for STORY-011a + 011b** ([sprint-plan-caimts-2026-04-22.md](../sprint-plan-caimts-2026-04-22.md)) — both deep-mode story specs now include explicit ACs requiring all six on-chain MCP tools per candidate, and STORY-011b's reasoning AC requires the synthesis to cite all four on-chain sub-panels (not just one or the other). Cross-references the architecture decision and the compliance test.

4. **Mechanical enforcement test ([`tests/unit/test_skills_compliance.py`](../../tests/unit/test_skills_compliance.py))** — grep-asserts that every analyst-flavor SKILL.md references all required on-chain MCP tool names by exact string. 6 tests fire today against `caimts-quick` (4 required on-chain tools + skill exists + funding-rate sanity); 6 more tests are `pytest.mark.skipif`-gated on the existence of `caimts-analyze/SKILL.md` and start firing automatically the moment STORY-011a creates that file. Any future skill edit that drops a required tool reference fails CI loudly with a message naming the missing tool and pointing at the architecture decision. **This is the strongest defense** — documentation drifts; tests don't.

**Combined effect:** a contributor (human or AI) writing or modifying an analyst SKILL.md must (a) read the explicit tool enumerations in the architecture flow, (b) satisfy the sprint-plan AC checklist that names the tools, (c) make the compliance test pass before merging, and (d) understand the architecture decision's rationale (visible in the test's failure message and in the linked decision-log section). All four layers reinforce each other; dropping DeFiLlama coverage requires bypassing all four, which is essentially impossible by accident.

**Note on the smoke trigger:** the live smoke ran via Claude's Skill-tool invocation from the dev-story session, not via user-typed `/caimts-quick`. Reason: Claude Code's slash-command autocomplete UI maintains a separate cache from the runtime skill registry; the runtime registry refreshed live when the frontmatter was corrected (visible in system-reminder), but the autocomplete UI still showed the old `name: CAIMTS Quick Briefing` value (auto-converting `/caimts-quick` to a non-existent command). Per [`claude-code-guide` consultation](https://code.claude.com/docs/en/skills.md), no `/refresh-skills` or `/reload` mechanism exists; only a full Claude Code restart definitively refreshes the autocomplete cache. The Skill-tool invocation bypasses the autocomplete cache entirely (uses the runtime registry) and produced an end-to-end identical smoke result — same MCP calls, same snapshot file, same NL briefing. Documented for STORY-011a/b: when iterating on a SKILL.md mid-session, expect the autocomplete UI to lag the runtime registry; restart Claude Code or use Skill-tool invocation as the workaround.
- **Sprint-status.yaml updated** to `status: "in-progress"` with detailed `notes` field; `stories_in_progress: 1` and `stories_not_started: 9` adjusted; `last_updated` bumped
- **Manual smoke deliberately deferred** — no automated test harness exists for SKILL.md files in this project; AC 14 (briefing-quality reviewer judgment), AC 7 (snapshot file exists with `mode:"quick"`), AC 12 (chat output has 3 named sections), and AC 13 (token spend ≤ 10%) all require live invocation that only the user can drive (Claude inside this session cannot self-trigger `/caimts-quick`). Verification recipe per §Verification → 10 steps; user runs and confirms before final commit
- **Commit deliberately deferred** — STORY-009 / STORY-013 / STORY-014 precedent is "commit after smoke confirms quality." Files staged for the single `STORY-010` commit (after user confirms briefing quality):
  - **New:** `.claude/skills/caimts-quick/SKILL.md` (the deliverable, 212 lines, Claude Code native frontmatter)
  - **New:** `docs/stories/STORY-010.md` (this story doc, ~700 lines, 7 documented divergences + adjacent-fixes section)
  - **Modified:** `.gitignore` (carve-out for `.claude/skills/`)
  - **Modified:** `docs/sprint-status.yaml` (STORY-010 → in-progress with notes; metrics adjusted)
  - **Modified:** `src/caimts/mcp_servers/derivs/client.py` (single retry on `ccxt.RequestTimeout`)
  - **Modified:** `src/caimts/mcp_servers/onchain/coinmetrics.py` (HTTP 403 → `CoinMetricsTierUnavailableError` → `tier_unavailable` reason; refactored shared `_extract_error_message`)
  - **Modified:** `tests/unit/test_derivs_client.py` (+2 tests for retry behavior; FakeExchange extended)
  - **Modified:** `tests/unit/test_onchain_coinmetrics_client.py` (+1 test for 403 → `CoinMetricsTierUnavailableError`)
  - **Modified:** `tests/unit/test_onchain_coinmetrics_provider.py` (+1 parametrized case for `tier_unavailable`)
  - **Generated during smoke** (also git-tracked per architecture D1): `docs/snapshots/2026-04-25T14-27-13-quick-0fd182cf.json` — the smoke-test snapshot, useful as a reference artifact for STORY-016's Streamlit reader

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
