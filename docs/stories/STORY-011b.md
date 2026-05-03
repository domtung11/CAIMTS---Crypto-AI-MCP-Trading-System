# STORY-011b: Deep-Mode Synthesis + Signal Emission

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 5
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-29
**Completed:** 2026-05-03
**Sprint:** 7 (2026-07-16 → 2026-07-30)

---

## User Story

As **a CAIMTS user and developer**
I want **the `/caimts-analyze` deep-mode skill to reason across all 4 data sources per candidate, emit high-conviction swing-trade signals, validate and journal them, and render them in structured chat markdown**
So that **the deep-mode scan produces actionable trading signals backed by multi-source reasoning, not just a data archive**.

---

## Description

### Background

STORY-011 was originally a single 10-point story, deliberately split into 011a (orchestration pipeline) + 011b (synthesis + signal emission) during sprint planning. 011a validated the plumbing first; 011b layers on the hardest prompt-engineering work — multi-source reasoning, confidence derivation, signal construction, and chat rendering.

STORY-011b extends `.claude/skills/caimts-analyze/SKILL.md` from v1 (orchestration-only, no signals) to v2 (full synthesis + signal emission). It is the **prompt-engineering core** of the CAIMTS system — the quality of its reasoning instructions directly determines signal quality.

### Scope

**In scope:**
- `.claude/skills/caimts-analyze/SKILL.md` — rewritten from orchestration-only v1 to full synthesis v2 (~380 lines). Phases 1-5 (data gathering + preliminary assembly) retained; Phases 6-8 added (multi-source reasoning, signal emission, final snapshot with signal IDs). Frontmatter description updated. "DO NOT EMIT SIGNALS" boundary block replaced with multi-source synthesis + signal emission instruction block. Chat output section added (FR-009 structured signal markdown + zero-signal "noteworthy mentions" fallback).
- `src/caimts/snapshots/assembler.py` — `assemble_snapshot_dict()` extended with optional `signals_generated: list[str] | None = None` parameter (backward-compat: defaults to `[]` when not passed per 011a's empty-list discipline). 011b callers pass the list of `signal_id` strings returned by `mcp__analyst__write_signal`.
- `tests/unit/test_assembler.py` — 3 new tests: `test_signals_generated_defaults_to_empty_list`, `test_signals_generated_populated_by_caller`, `test_signals_generated_explicit_none`. Round-trip test updated to verify `signals_generated` persistence through `Snapshot` pydantic model.

**Out of scope:**
- Token-spend instrumentation (`run_metadata.token_spend_estimate_pct` still `null`)
- Single-asset `/caimts-analyze --symbol BTC` argument mode
- Confidence scoring helper (calibration from forward-test data)
- Signal auto-closure / outcome capture (STORY-015)
- Streamlit consumption of signals (STORY-016-018)
- Journal review skill (STORY-019)

### User Flow

1. User types `/caimts-analyze` in Claude Code chat
2. Claude loads `.claude/skills/caimts-analyze/SKILL.md` and executes the full 8-phase pipeline:
   - Phases 1-4: Data gathering (same as 011a — watchlist, prescreen, trending, per-candidate fan-out)
   - Phase 5: Assemble per-asset data dicts (same as 011a, via assembler module)
   - **Phase 6: Multi-source reasoning per candidate** (NEW) — Claude examines the assembled data across all 4 sources for each candidate, determines direction + confidence, derives entry/stop/targets, and builds signal dicts for candidates clearing ≥ 0.70 threshold
   - **Phase 7: Signal validation + journal write** (NEW) — each signal validated via `mcp__analyst__validate_signal`, then written via `mcp__analyst__write_signal`; signal IDs tracked for snapshot
   - **Phase 8: Final snapshot assembly + write** (UPDATED) — assembler called with `signals_generated=[signal_ids]` parameter
3. Chat output renders signals as structured markdown (FR-009) or zero-signal summary with "noteworthy mentions"

---

## Acceptance Criteria

- [x] **SKILL.md v2 written** — `.claude/skills/caimts-analyze/SKILL.md` extended from orchestration-only v1 (~300 lines) to synthesis v2 (~380 lines). Phases 6-8 added: multi-source reasoning per candidate (the synthesis core), signal construction + validation + journal write, final snapshot with signal IDs. Frontmatter description updated — no longer says "v1 is orchestration-only."
- [x] **"DO NOT EMIT SIGNALS" boundary removed** — replaced with "MULTI-SOURCE SYNTHESIS + SIGNAL EMISSION" block that enforces: reason across all 4 sources per candidate, cite specific data points, on-chain reasoning must reference all 4 sub-panels (CoinMetrics + 3x DeFiLlama), confidence threshold ≥ 0.70, both long and short considered, validation-before-write discipline.
- [x] **Multi-source reasoning instructions** (Phase 6) — detailed per-source analysis steps (TA: RSI/MACD/EMA/SMA/BB/ATR interpretation; on-chain: ALL 4 sub-panels cited; derivs: funding/oi/ls-ratio contrarianism; news: sentiment + catalyst headlines). Confidence derivation guidelines (0.90+ rare, 0.70-0.79 emit-able, 0.55-0.69 noteworthy, <0.55 skip). Entry/stop/target derivation from TA data with ATR awareness.
- [x] **On-chain reasoning cites all 4 sub-panels** — `reasoning_by_source.onchain` MUST reference CoinMetrics network_metrics + DeFiLlama chain_tvl + DEX volume + stablecoin_supply. Null-with-reason sub-panels noted as explicit data gaps.
- [x] **Signal dict construction documented** — exact `Signal` schema dict template with field-by-field notes: `execution_venue` = "spot" for longs / "futures-required" for shorts, `reasoning_by_source` keyed by ta/onchain/derivs/news with narrative length guidance, `synthesis` as 3-5 sentence trade thesis weaving all sources.
- [x] **Confidence ≥ 0.70 threshold enforced** — Phase 6 instructions explicitly state "Only emit signals when confidence ≥ 0.70."
- [x] **Both long and short considered** — Phase 6 instructions: "consider both long AND short setups for every candidate."
- [x] **Validation-before-write enforced** — Phase 7: `mcp__analyst__validate_signal` before `mcp__analyst__write_signal` for each signal.
- [x] **Zero-signal "noteworthy mentions" output** — Chat output section includes the zero-signal template with candidates at ~0.55-0.69 confidence and one-line summaries of what was close.
- [x] **Structured signal chat output** (FR-009) — Per-signal markdown template: symbol header, direction badge, confidence, entry/stop/targets, per-source reasoning blocks, synthesis paragraph, data gaps. Summary footer with duration and artifact paths.
- [x] **Token budget guidance preserved** — ≤ 40% of Max 5x session noted in title/tagline.
- [x] **`signals_generated` assembler parameter** — `assemble_snapshot_dict()` accepts optional `signals_generated: list[str] | None = None`. Defaults to `[]` for 011a backward-compat. 011b callers pass the list of signal IDs from Phase 7.
- [x] **Assembler tests updated** — 3 new tests for the `signals_generated` parameter (default empty, populated, explicit None). Round-trip test updated to verify persistence through `Snapshot` model. 26/26 assembler tests pass (was 23).
- [x] **Progress emissions updated** — New phases: `synthesis:<symbol>` (per candidate), `signals` (validation + write complete). Total ≤ 20 emissions per scan (was ≤ 6 in v1).
- [x] **On-chain compliance tests still pass** — The SKILL.md retains all 4 `mcp__onchain__<tool>` references. The compliance test at `tests/unit/test_skills_compliance.py:134` continues to enforce All-Provider On-Chain Coverage.

---

## Technical Notes

### Components

- **Modified:** `.claude/skills/caimts-analyze/SKILL.md` — primary deliverable. Rewritten from v1 (orchestration-only, ~300 lines) to v2 (synthesis + signal emission, ~380 lines).
- **Modified:** `src/caimts/snapshots/assembler.py` — `assemble_snapshot_dict()` signature extended with `signals_generated` parameter (backward-compat via `None` default → `[]`).
- **Modified:** `tests/unit/test_assembler.py` — 3 new tests + round-trip test update.
- **Modified:** `docs/sprint-status.yaml` — STORY-011b marked done.
- **New:** `docs/stories/STORY-011b.md` — this file.

### SKILL.md Structure (v2)

1. Title + tagline (now includes signal emission in the one-liner)
2. "MULTI-SOURCE SYNTHESIS + SIGNAL EMISSION" boundary block (replaces v1's "DO NOT EMIT SIGNALS")
3. Outputs section — describes both signal-emitting and zero-signal chat output formats
4. Progress emission — now includes `synthesis:<symbol>` and `signals` phases
5. Phase 1-4: Data gathering (preserved from v1 with minor clarity edits)
6. Phase 5: Assemble per-asset dicts (preserved from v1)
7. **Phase 6: Multi-source reasoning per candidate** (NEW — the synthesis core)
   - 6a: TA analysis with 5 indicator-class interpretation guidelines
   - 6b: On-chain analysis with explicit sub-panel citation requirements
   - 6c: Derivatives analysis with contrarian signal patterns
   - 6d: News/sentiment analysis
   - Direction + confidence derivation logic
   - Entry/stop/target derivation from TA data
   - Signal dict construction template with field-by-field notes
   - Zero-signal determination
8. **Phase 7: Signal validation + journal write** (NEW)
9. **Phase 8: Final snapshot assembly + write** (UPDATED — now passes signal IDs)
10. Chat output — structured signal markdown + zero-signal fallback (FR-009)
11. "SYNTHESIS COMPLETE" stop block (replaces v1's "STOP HERE" without signal language)

### Prompt Engineering Design Decisions

**Confidence derivation is qualitative, not formulaic.** The skill gives Claude interpretive guidelines per source and a qualitative confidence ladder (0.90+ / 0.80-0.89 / 0.70-0.79 / 0.55-0.69 / <0.55) rather than a formula. This is intentional: numeric signal-weighting formulas (e.g., "RSI < 30 = +0.2, funding < 0 = +0.15") would need calibration from forward-test data, which doesn't exist yet. The qualitative ladder lets Claude exercise judgment now and provides the structured signal corpus that STORY-020/021 can later calibrate against.

**On-chain sub-panel citation is mechanically enforced in the skill body** (not just in compliance tests). The `reasoning_by_source.onchain` field description explicitly requires citing all four sub-panels. The compliance test at `tests/unit/test_skills_compliance.py` enforces MCP tool name presence in the SKILL.md body, but the prompt-level enforcement (citing data in reasoning, not just calling the tool) is what makes signal quality high.

**Both long and short.** The skill body says "consider both long AND short setups for every candidate — don't bias toward longs" and sets `execution_venue: "futures-required"` for shorts per the FR-008 schema. This is critical because the crypto market's strongest setups are often shorts (crowded-long funding flips, overbought RSI on dying narratives).

**ATR-aware entries and stops.** The entry zone width and stop distance guidance uses ATR as the volatility ruler. This keeps stops proportional across asset volatility levels (BTC at 2% daily ATR vs. a small-cap alt at 8%).

### Sprint-plan / Architecture / Code Divergence

1. **`signals_generated` is now a parameter, not hardcoded `[]`** — `assemble_snapshot_dict()` previously hardcoded `"signals_generated": []`. The `Snapshot` model was always typed `list[str]` with `default_factory=list`, so both `[]` (011a) and non-empty lists (011b) were always schema-valid. The code change simply exposes the parameter so 011b callers can pass signal IDs.
2. **Assembler backward-compat** — The parameter is `signals_generated: list[str] | None = None` (not `list[str] = []`). Mutable defaults are an anti-pattern in Python; `None` → `[]` conversion is explicit in the function body. All existing callers (011a's `_assemble_and_write.py` pattern) pass no argument and get `[]`.
3. **Phase 5 (assemble) now precedes Phase 6 (reasoning), not Phase 8 (write)** — In v1 the assembler was called at the very end in Phase 5. In v2, the assembler is called in Phase 5 (after data gathering, before reasoning) so Claude has structured per-asset dicts to reason against. Phase 8 calls it again at the end with signal IDs. This is a two-assembly pattern: Phase 5 pre-assembles `per_asset` for reasoning; Phase 8 assembles the full snapshot dict including `signals_generated`.
4. **No Python synthesis module** — This story is purely a prompt-engineering deliverable. No `caimts.synthesis` module, no `caimts.reasoning` module. The reasoning is done by Claude in the chat session using the instructions in SKILL.md. A Python reasoning module would be a different architecture entirely (and would need to call an LLM API itself, which is outside the project's scope).
5. **Token-spend instrumentation still deferred** — `run_metadata.token_spend_estimate_pct` remains `null`. The synthesis phase adds significant output tokens (signal narratives in chat), making real measurement even more critical. Deferred to a future story that adds the token-counter helper.

### Security / Secret Handling

- **No new secrets.** The skill body references no API keys or credentials. All data access is through MCP tools that handle authentication server-side.
- **Signal rendering includes per-source reasoning narratives and synthesis text** — these are Claude-generated text, not user-private data. The journal stores them with no PII or credential exposure.

---

## Dependencies

**Prerequisite Stories (all done):**
- STORY-001-005: MCP servers (TA, on-chain, derivs, news)
- STORY-006: Watchlist configuration
- STORY-007: Signal schema & models
- STORY-008: Pre-screen ranking
- STORY-009: Analyst MCP server (`validate_signal`, `write_signal`)
- STORY-010: Cheap-mode skill (pattern template)
- STORY-011a: Deep-mode orchestration + snapshot assembly (the plumbing this story builds on)
- STORY-012: Progress logging helper
- STORY-013: Signal journal (writer ready to receive signals)
- STORY-014: Market-snapshot archive

**Blocks:** Nothing. This story completes EPIC-002 (Signal Engine) and Sprint 7.

---

## Verification

### Manual Smoke Test

1. Invoke `/caimts-analyze` on the live watchlist
2. Verify signals rendered in chat as structured markdown per FR-009
3. Verify `docs/journal/signals.jsonl` contains the signal entries
4. Verify `docs/snapshots/{ts}-deep-{8hex}.json` exists with `signals_generated` populated
5. Verify no signal below confidence 0.70 was emitted
6. Verify signal validation errors (if any) were surfaced

### Automated Tests

```bash
uv run pytest tests/unit/test_assembler.py -q          # 26 tests
uv run pytest tests/unit/test_skills_compliance.py -q   # on-chain coverage enforcement
uv run pytest -q                                        # full suite: 634 tests
```
