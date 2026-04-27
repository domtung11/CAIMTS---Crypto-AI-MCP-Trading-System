# Sprint Plan: CAIMTS - Crypto AI MCP Trading System

**Date:** 2026-04-23
**Scrum Master:** domtu (self)
**Project Level:** 2 (Medium — 5–15 stories, scaled up to 22 due to dual-mode + full scope)
**Total Stories:** 22
**Total Points:** 84
**Planned Sprints:** 10
**Sprint Length:** 2 weeks
**Sprint 1 start:** 2026-04-23 ICT (HCMC)
**Team:** Solo, spare-time (~10 hrs/week productive time)

---

## Executive Summary

This plan decomposes CAIMTS's 5 epics into 22 implementable stories across 10 two-week sprints. The path is ordered by dependency: data layer (MCP servers) → analyst infrastructure → persistence → skills → review interfaces → validation. First end-to-end runnable output (cheap mode) hits at Sprint 5; deep-mode orchestration lands Sprint 6; first signals emitted Sprint 7. The full MVP (including Streamlit dashboard + journal review) lands at Sprint 10, at which point forward-testing can begin.

**Key Metrics:**
- Total Stories: 22
- Total Points: 84 (~170–210 work hours at 1 pt ≈ 2–2.5 hrs solo)
- Sprints: 10 × 2 weeks = 20 weeks (~4.7 months)
- Spare-time cadence: ~8–10 points/sprint
- Target MVP-ready-for-forward-test: ~Sprint 10 (week 20, ~2026-09-10)

---

## Capacity Assumptions

- **Team:** 1 developer (solo)
- **Cadence:** spare-time, ~10 hrs/week
- **Sprint length:** 2 weeks → ~20 hrs/sprint productive time
- **Conversion:** 1 story point ≈ 2–2.5 hours at this project's complexity (solo dev, unfamiliar-in-parts tech stack: MCP SDK, Streamlit, ccxt abstraction)
- **Velocity target:** 8–10 points per sprint
- **Buffer:** Conservative sizing — better to finish early and pull in a story than run over

Points-to-velocity math is squishy for a spare-time personal project. Use as a planning anchor; adjust after Sprint 1's actuals.

---

## Story Inventory

### EPIC-001: Data Foundation (MCP Layer)

---

#### STORY-001: Project Scaffolding + Common Module

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 3 points

**User Story:**
As a developer, I want the project skeleton set up so that I can build MCP servers and other components on a stable foundation.

**Acceptance Criteria:**
- [ ] `pyproject.toml` created with uv; Python 3.11+ floor
- [ ] `.gitignore` covers `.env`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `uv.lock` NOT ignored
- [ ] `.env.example` committed with placeholders for SANTIMENT, REDDIT creds
- [ ] Directory tree matches architecture doc's Code Organization section
- [ ] `caimts.common.models` has initial Signal, Snapshot, AssetSnapshot pydantic v2 models
- [ ] `caimts.common.config` can load `config/watchlist.yaml`
- [ ] `caimts.common.rate_limit` has a working TokenBucket class with unit tests
- [ ] `caimts.common.atomic_io` has atomic write helpers with unit tests
- [ ] `caimts.common.progress` has plain-text progress emitter
- [ ] `pytest` + `ruff` + `mypy` configured and passing on empty src

**Technical Notes:**
- Use `src/` layout (`src/caimts/`)
- Pydantic v2, pin in pyproject.toml
- No MCP server code yet — pure foundation

**Dependencies:** None (first story)

---

#### STORY-002: TA/Price MCP Server

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As an analyst (Claude), I want a TA MCP server so that I can query Binance prices and technical indicators during analysis runs.

**Acceptance Criteria:**
- [ ] Server launches via stdio and registers with Claude Code via `.mcp.json`
- [ ] Tool `get_ohlcv(symbol, timeframe, limit)` returns normalized candle data (JSON-safe)
- [ ] Tool `get_indicators(symbol, timeframe, indicators[])` computes via pandas-ta and returns values
- [ ] Tool `get_market_summary(symbol)` returns spot price, 24h change, volume, market cap
- [ ] Tool `get_orderbook_depth(symbol, depth)` returns current orderbook snapshot
- [ ] ccxt-based (Binance spot endpoints) so exchange swap is cheap later
- [ ] Per-call token-bucket rate limiting (Binance public weight limits)
- [ ] Within-run response caching (60s TTL)
- [ ] Fixture-based unit tests; integration test (network-gated) hitting Binance

**Technical Notes:**
- Live at `src/caimts/mcp_servers/ta/server.py`
- Timeframes supported: {4h, 1d, 1w} minimum (extensible)
- Indicator set: RSI, MACD, EMA/SMA, Bollinger Bands, ATR

**Dependencies:** STORY-001

---

#### STORY-003: On-Chain MCP Server

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As an analyst, I want an on-chain MCP server so that I can incorporate whale flows and network metrics into my reasoning.

**Acceptance Criteria:**
- [ ] Tool `get_exchange_flows(symbol, window)` returns inflow/outflow deltas or null + reason
- [ ] Tool `get_whale_activity(symbol, threshold)` returns large-tx summary or null
- [ ] Tool `get_network_metrics(symbol)` returns active addresses / tx counts or null
- [ ] Santiment free-tier client with API key from env
- [ ] `OnChainProvider` abstract interface — paid providers pluggable later without changing tool signatures
- [ ] Null-with-reason return pattern tested (many alts lack coverage)
- [ ] Rate-limit compliant

**Technical Notes:**
- `src/caimts/mcp_servers/onchain/server.py`
- Consider a fallback to CoinGecko metrics for no-Santiment-coverage assets

**Dependencies:** STORY-001

---

#### STORY-004: Derivatives MCP Server

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 3 points

**User Story:**
As an analyst, I want a derivatives MCP server so that I can factor funding rates, OI, and liquidations into my reasoning.

**Acceptance Criteria:**
- [ ] Tool `get_funding_rate(symbol, history_limit)` returns current + historical funding
- [ ] Tool `get_open_interest(symbol, timeframe)` returns OI time series
- [ ] Tool `get_liquidations(symbol, window)` returns recent liquidation summary
- [ ] Tool `get_long_short_ratio(symbol)` returns top-trader + global ratios
- [ ] ccxt-based (Binance Futures endpoints)
- [ ] Rate-limit compliant

**Technical Notes:**
- `src/caimts/mcp_servers/derivs/server.py`
- Simpler than on-chain — ccxt wraps most of this cleanly

**Dependencies:** STORY-001

---

#### STORY-005: News & Sentiment MCP Server

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As an analyst, I want a news/sentiment MCP server so that I can factor narrative shifts into my reasoning.

**Acceptance Criteria:**
- [ ] Tool `get_recent_news(symbol, hours)` returns {source, timestamp, headline, url, summary}
- [ ] Tool `get_social_sentiment(symbol, window)` returns {score, sample_count, sample_posts}
- [ ] Tool `get_trending_topics(window)` returns market-wide narratives
- [ ] RSS feed polling with local dedup (content-hash based)
- [ ] Reddit API OAuth2 client with env-var creds
- [ ] Rate-limit compliant (Reddit 60/min, RSS cached aggressively)

**Technical Notes:**
- `src/caimts/mcp_servers/news/server.py`
- Use `feedparser` for RSS
- Subreddits configurable via `config/news.yaml`: defaults to r/cryptocurrency, r/bitcoin

**Dependencies:** STORY-001

---

#### STORY-006: Watchlist Configuration

**Epic:** EPIC-001 · **Priority:** Must Have · **Estimate:** 2 points

**User Story:**
As a user, I want a YAML-configurable watchlist so that I can control which assets CAIMTS scans.

**Acceptance Criteria:**
- [ ] `config/watchlist.yaml` schema supports: `top: N` preset (pulls top-N by market cap), `include: [...]`, `exclude: [...]`
- [ ] `caimts.common.config.load_watchlist()` returns resolved symbol list + version hash
- [ ] Re-read on every analyst invocation (no restart needed for changes)
- [ ] Unit-tested against fixture watchlist configs

**Technical Notes:**
- Pydantic model for validation
- Version hash = stable hash of resolved symbol list (for snapshot metadata)

**Dependencies:** STORY-001

---

### EPIC-002: Signal Engine (Dual-Mode)

---

#### STORY-007: Signal Schema & Models

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 2 points

**User Story:**
As a developer, I want fully-defined pydantic models for Signal and Snapshot so that all write paths validate against one source of truth.

**Acceptance Criteria:**
- [ ] `caimts.common.models.Signal` per architecture schema (all fields, including `execution_venue`, `outcome_*`)
- [ ] `caimts.common.models.Snapshot` per architecture schema (including `mode` field + `market_pulse_summary`)
- [ ] `caimts.common.models.AssetSnapshot` with {ta, onchain, derivatives, news_sentiment} as nullable
- [ ] `caimts.common.models.SignalOutcome` for close-signal flow
- [ ] `caimts.common.models.GateStatus` for tiered-gate computation
- [ ] JSON Schema generated + written to `docs/schemas/signal.schema.json` and `docs/schemas/snapshot.schema.json`
- [ ] Round-trip serialization tests (dict → model → JSON → model → dict)

**Technical Notes:**
- schema_version = "1.0" embedded in both top-level models
- Direction enum: {"long", "short"}; execution_venue enum: {"spot", "futures-required"}

**Dependencies:** STORY-001

---

#### STORY-008: Pre-screen Ranking Logic

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 3 points

**User Story:**
As the analyst system, I want a deterministic pre-screen that narrows the watchlist to the N most promising candidates so that deep-mode LLM analysis stays in budget.

**Acceptance Criteria:**
- [ ] `caimts.mcp_servers.analyst.prescreen.rank(watchlist, top_n)` returns list[{symbol, score, reason}]
- [ ] Scoring uses: price momentum (multi-timeframe), volume spike flag, funding-rate anomaly, 24h% deviation
- [ ] Top-N default = 12 (configurable via `config/analyst.yaml`)
- [ ] Pure deterministic Python (no LLM)
- [ ] Returns scores for ALL watchlist members (snapshot uses this even for non-candidates)
- [ ] Unit-tested against fixtures representing bullish, bearish, and neutral watchlists

**Technical Notes:**
- Calls TA + Derivs MCP servers internally (stub with fixtures for tests)
- Lives in `src/caimts/mcp_servers/analyst/prescreen.py`

**Dependencies:** STORY-002, STORY-004, STORY-007

---

#### STORY-009: Analyst MCP Server

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As Claude (from a skill file), I want analyst-side helpers exposed as MCP tools so that all my side effects go through one uniform interface.

**Acceptance Criteria:**
- [ ] Tool `prescreen_rank(watchlist?, top_n?)` → list[{symbol, score, reason}]
- [ ] Tool `validate_signal(signal_dict)` → {ok, errors}
- [ ] Tool `write_signal(signal_dict)` → {signal_id}
- [ ] Tool `write_snapshot(snapshot_dict)` → {path}
- [ ] Tool `get_watchlist()` → {symbols, version, updated_at}
- [ ] write_signal fails loudly if validation fails — no silent drops
- [ ] write_snapshot and write_signal both use atomic I/O (from common.atomic_io)
- [ ] Server listed in `.mcp.json`

**Technical Notes:**
- `src/caimts/mcp_servers/analyst/server.py`
- This is the 5th MCP server per Q2 architecture decision

**Dependencies:** STORY-007, STORY-008, STORY-013, STORY-014

---

#### STORY-010: Cheap-Mode Skill (`/caimts-quick`)

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a user, I want a `/caimts-quick` skill so that I can get a daily market pulse briefing without spending a large chunk of my Max 5x session.

**Acceptance Criteria:**
- [ ] Skill markdown file at `.claude/skills/caimts-quick/SKILL.md`
- [ ] Flow: load watchlist → full pre-screen → TA summary + indicators for all → optional light derivs/on-chain on top-5-10 → Claude produces NL briefing → write quick snapshot
- [ ] Briefing covers: overall posture, noteworthy assets, anomalies
- [ ] Writes snapshot with `mode: "quick"`; null sub-panels for sources not fetched
- [ ] Does NOT emit signals, does NOT write journal entries
- [ ] Token spend stays ≤ 10% of Max 5x session (NFR-005)
- [ ] Skill emits progress lines per NFR-001

**Technical Notes:**
- Prompt engineering focus — calibrate "useful briefing" length & depth
- Skill must instruct Claude to stop at briefing (don't escalate to full analysis)

**Dependencies:** STORY-009, STORY-014 (write_snapshot)

---

#### STORY-011a: Deep-Mode Orchestration + Snapshot Assembly

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a developer, I want the deep-mode skill's orchestration and snapshot pipeline working — without signal emission yet — so that I can verify the plumbing end-to-end before layering on the hardest prompt-engineering work.

**Acceptance Criteria:**
- [ ] Skill markdown at `.claude/skills/caimts-analyze/SKILL.md` (v1, orchestration-only)
- [ ] Flow: load watchlist → pre-screen top-12 → parallel MCP fan-out across TA/on-chain/derivs/news → assemble full `AssetSnapshot` per candidate → write `mode="deep"` snapshot via `analyst.write_snapshot`
- [ ] **Per the All-Provider On-Chain Coverage decision (architecture decision log + STORY-010 §Implementation Notes), the per-candidate on-chain fan-out MUST call ALL six on-chain MCP tools by name**: `mcp__onchain__get_network_metrics` (CoinMetrics) + `mcp__onchain__get_exchange_flows` + `mcp__onchain__get_whale_activity` (Alchemy) + `mcp__onchain__get_chain_tvl` + `mcp__onchain__get_dex_volume` + `mcp__onchain__get_stablecoin_supply` (DeFiLlama). DeFiLlama tools are NEVER optional — null-with-reason is a data-gap signal, not a justification for omission. `per_asset[symbol].onchain` MUST be a tool-keyed merged dict with paired `<tool>_reason` sub-keys, matching STORY-010's snapshot schema. Compliance enforced by `tests/unit/test_skills_compliance.py`.
- [ ] Progress emitted per major phase (pre-screen done, per-MCP-call status, per-candidate assembly)
- [ ] Duration observable; typical run completes within NFR-001's 30-min budget
- [ ] Token spend tracked and reported in `run_metadata.token_spend_estimate_pct`
- [ ] Does NOT yet emit signals or write to journal — produces snapshot only
- [ ] Data-gap handling: missing on-chain/derivs for an asset → recorded as null in AssetSnapshot with reason, not a failure
- [ ] Smoke test: manually verify the snapshot JSON contains all 4 data sources populated for at least the top 3 candidates, AND that every top-3 candidate's `per_asset[*].onchain` dict contains the four required DeFiLlama-or-CoinMetrics sub-keys (`network_metrics`, `chain_tvl`, `dex_volume`, `stablecoin_supply`) plus their paired `<tool>_reason` fields

**Technical Notes:**
- First half of the most complex story — focus on reliability and correctness of the data pipeline
- Deferring signal emission to 011b means you can verify the 4-source data fan-out works before tackling the reasoning prompt
- Use STORY-010 (cheap-mode skill) as a pattern template

**Dependencies:** All MCP servers (STORY-002..005, STORY-009), STORY-014

---

#### STORY-011b: Deep-Mode Synthesis + Signal Emission

**Epic:** EPIC-002 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a user, I want `/caimts-analyze` to produce 2–3 high-conviction swing-trade signals grounded in multi-source reasoning so that I can make better trading decisions than pure TA allows.

**Acceptance Criteria:**
- [ ] Skill markdown at `.claude/skills/caimts-analyze/SKILL.md` extended: after snapshot assembly (11a), Claude reasons across all 4 sources per candidate
- [ ] **On-chain reasoning must reference all four sub-panels** (CoinMetrics network metrics + DeFiLlama chain TVL + DEX volume + stablecoin supply) per the All-Provider On-Chain Coverage decision. Synthesis must explicitly cite chain-level DeFi macro state (TVL trends, DEX volume shifts, stablecoin flows) alongside network-activity metrics — not just one or the other. Skipping DeFiLlama signals in the synthesis is a defect.
- [ ] Signal output conforms to `Signal` schema (FR-008): includes `reasoning_by_source` dict (keyed by ta/onchain/derivs/news), `synthesis`, cited `data_sources_used`, and `data_gaps`
- [ ] Both long + short signals emitted; shorts tagged `execution_venue: "futures-required"`
- [ ] Signals only emitted when confidence ≥ 0.70 (config-tunable per D3)
- [ ] Each signal validated via `analyst.validate_signal` before `analyst.write_signal`
- [ ] Zero-signal runs render a clear "nothing qualified this run — noteworthy mentions: [...]" summary
- [ ] Signals rendered in chat as structured markdown per FR-009 (symbol, direction, confidence, entry/stop/target, per-source reasoning, synthesis, gaps)
- [ ] Token spend across full run (11a + 11b combined) ≤ 40% of Max 5x session; warning at 60%
- [ ] End-to-end smoke test: invoke `/caimts-analyze` on live watchlist, get signals in chat, verify journal + snapshot written, verify token spend reported

**Technical Notes:**
- This is the prompt-engineering core. Expect iteration during forward-test.
- Output format carefully designed to force multi-source citation (defeats shallow single-source reasoning)
- Confidence scoring guidance embedded in the skill prompt — Claude derives it from breadth of supporting evidence, not arbitrary

**Dependencies:** STORY-011a, STORY-013 (journal writer ready to receive signals)

---

#### STORY-012: Progress Logging Helper

**Epic:** EPIC-002 · **Priority:** Should Have · **Estimate:** 2 points

**User Story:**
As a user watching a 30-min scan, I want structured progress output so that I know it's working and where it is in the flow.

**Acceptance Criteria:**
- [ ] `caimts.common.progress.emit(phase, detail)` prints plain-text progress lines to stdout
- [ ] Format: `[CAIMTS {phase}] {detail}` — e.g., `[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT`
- [ ] Skill files instructed to call progress between major phases
- [ ] Unit-tested for format stability

**Technical Notes:**
- Plain text only per Q7 decision
- Keep dead simple — no tqdm, no Rich, just print

**Dependencies:** STORY-001

---

### EPIC-003: Persistence Layer

---

#### STORY-013: Signal Journal

**Epic:** EPIC-003 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As the analyst system, I want a durable, append-only signal journal with in-place outcome updates so that every signal and its result is recorded for later analysis.

**Acceptance Criteria:**
- [ ] `caimts.journal.writer.append_signal(signal)` atomically appends to `docs/journal/signals.jsonl` with fsync
- [ ] `caimts.journal.writer.update_outcome(signal_id, outcome)` in-place edits the matching line (read → modify → atomic replace)
- [ ] `caimts.journal.reader.iter_signals()` streams all signals
- [ ] `caimts.journal.reader.find_by_id(signal_id)`
- [ ] `caimts.journal.reader.window(n_last=None, since=None, symbol=None)` filtered views
- [ ] Atomic guarantees: crash mid-write leaves no partial lines
- [ ] Validates against Signal model on append
- [ ] Unit tests + integration test simulating crash mid-write

**Technical Notes:**
- In-place edits rely on git for audit trail per D1
- Writer uses `caimts.common.atomic_io`
- Consider light file lock to handle rare concurrent access (different skill instances)

**Dependencies:** STORY-001, STORY-007

---

#### STORY-014: Market-Snapshot Archive

**Epic:** EPIC-003 · **Priority:** Must Have · **Estimate:** 3 points

**User Story:**
As the analyst system, I want every scan to persist its full market-state snapshot so that future viewers can reconstruct the context.

**Acceptance Criteria:**
- [ ] `caimts.snapshots.writer.write(snapshot)` atomic write to `docs/snapshots/{timestamp}-{mode}.json`
- [ ] `caimts.snapshots.reader.list(limit=None, since=None, mode=None)` lists available
- [ ] `caimts.snapshots.reader.load(path)` loads by path
- [ ] `caimts.snapshots.reader.load_latest(mode=None)` convenience
- [ ] Filename includes mode: `2026-04-22T14-30-deep.json` / `-quick.json`
- [ ] Validates against Snapshot model before write
- [ ] Unit tests for write/read round-trip

**Technical Notes:**
- Uses `caimts.common.atomic_io` for the write
- Schema version embedded in every file

**Dependencies:** STORY-001, STORY-007

---

#### STORY-015: Outcome Capture Skill (`/caimts-close-signal`)

**Epic:** EPIC-003 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a user, after my trade closes, I want `/caimts-close-signal SIG-{id}` to record the outcome so that my journal's win rate and gate status stay accurate.

**Acceptance Criteria:**
- [ ] Skill at `.claude/skills/caimts-close-signal/SKILL.md` accepts signal ID arg
- [ ] `caimts.outcomes.base.OutcomeChecker` protocol defined
- [ ] `caimts.outcomes.manual.ManualOutcomeChecker` prompts user for outcome (win/loss/timeout/manual-close), PnL %, notes
- [ ] Skill finds the signal in journal, invokes checker, writes outcome via journal.writer.update_outcome
- [ ] Skill reminds user to `git commit` after (manual workflow per Q8)
- [ ] Architecture supports a future `ScheduledPriceOutcomeChecker` drop-in (protocol satisfied)

**Technical Notes:**
- Protocol design important — seam quality determines future auto-outcome effort
- Skill produces git-friendly commit message suggestion: `chore(journal): close SIG-{id} as {outcome}`

**Dependencies:** STORY-013

---

### EPIC-004: Review Interfaces

---

#### STORY-016: Streamlit — Latest Scan View

**Epic:** EPIC-004 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a user launching the Streamlit dashboard, I want a "Latest Scan" page showing the watchlist heatmap and per-asset panels so that I can visually explore the most recent analysis.

**Acceptance Criteria:**
- [ ] Streamlit app entry at `src/caimts/dashboard/app.py`; runnable via `uv run streamlit run src/caimts/dashboard/app.py`
- [ ] Multi-page Streamlit structure in place (pages in `src/caimts/dashboard/views/`)
- [ ] Latest-scan page: reads latest snapshot via reader; renders watchlist heatmap (Plotly) with signal strength + direction
- [ ] Per-asset mini-panels: price chart (candles + RSI + MACD) for signal-generating assets
- [ ] Handles both mode=quick and mode=deep snapshots (quick shows a simpler view)
- [ ] Streamlit launcher skill: `.claude/skills/caimts-launch-dashboard/SKILL.md` runs the command

**Technical Notes:**
- Use `@st.cache_data(ttl=60)` on snapshot loads
- Plotly for all charts per architecture

**Dependencies:** STORY-014

---

#### STORY-017: Streamlit — Asset Deep-Dive & Journal View

**Epic:** EPIC-004 · **Priority:** Must Have · **Estimate:** 5 points

**User Story:**
As a user, I want to select any asset from any snapshot and see all data dimensions side-by-side, plus a journal view with outcomes, so that I can run post-mortems.

**Acceptance Criteria:**
- [ ] "Asset Deep-Dive" page: select snapshot + asset → show TA / on-chain / derivs / news panels stacked
- [ ] "Journal" page: paginated list of all signals with outcomes; filter by symbol, status, confidence, direction
- [ ] Clicking a journal row opens the originating snapshot at the right asset
- [ ] Fresh-price overlay option: re-fetch current price via ccxt to compare against signal entry zone
- [ ] Handles no-data cases cleanly ("No signals yet" etc.)

**Technical Notes:**
- Journal view calls `journal.reader.window(...)`
- Fresh-price overlay is the Python-backed ad-hoc query use case from Q2 reasoning

**Dependencies:** STORY-016, STORY-013

---

#### STORY-018: Streamlit — Cross-Run Comparison

**Epic:** EPIC-004 · **Priority:** Should Have · **Estimate:** 3 points

**User Story:**
As a user, I want to load two or more past snapshots side-by-side so that I can compare market states (e.g., "what did the market look like before vs after this move?").

**Acceptance Criteria:**
- [ ] "Cross-Run Compare" page: multi-select from snapshot history
- [ ] Selected snapshots rendered side-by-side (watchlist heatmaps stacked/tiled)
- [ ] Per-asset overlay: if same asset appears in multiple, chart overlays align timestamps

**Technical Notes:**
- Use `st.columns()` for side-by-side; `st.session_state` for snapshot selection persistence across page navigation

**Dependencies:** STORY-016

---

#### STORY-019: Journal Review Skill (`/caimts-journal-review`)

**Epic:** EPIC-004 · **Priority:** Should Have · **Estimate:** 3 points

**User Story:**
As a user, I want `/caimts-journal-review` to analyze my journal in natural language so that I can spot patterns in winners vs losers without a dashboard open.

**Acceptance Criteria:**
- [ ] Skill at `.claude/skills/caimts-journal-review/SKILL.md`
- [ ] Accepts scope args: "last 20", "last 30 days", "asset BTC", "all"
- [ ] Reads journal, computes: overall win rate, per-symbol win rate, per-confidence-bucket win rate
- [ ] Claude analyzes reasoning patterns in winners vs losers
- [ ] Output rendered in chat + optionally appended to `docs/journal/review-{date}.md`

**Technical Notes:**
- Skill calls journal reader directly (no new tools needed beyond what exists)
- Budget should stay under ~15% session

**Dependencies:** STORY-013, STORY-020

---

### EPIC-005: Validation & Monitoring

---

#### STORY-020: Forward-Test Gate Computation

**Epic:** EPIC-005 · **Priority:** Must Have · **Estimate:** 3 points

**User Story:**
As a user, I want the system to tell me which tiered gate I've hit (below-soft / soft-gate / full-gate) so that I know what position size is currently warranted.

**Acceptance Criteria:**
- [ ] `caimts.validation.gates.compute_status(journal)` returns `GateStatus` with: stage enum, trade_count, win_count, win_rate, recommended_position_size
- [ ] Thresholds: soft gate = 40 trades @ ≥55% → quarter size; full gate = 100 cumulative @ ≥55% → full size
- [ ] Computation is pure (no state, no IO beyond journal read)
- [ ] Handles < 40 trades case (stage = "accumulating")
- [ ] Unit-tested with fixture journals at various states

**Technical Notes:**
- Purely functional over journal reader output
- Exposed in journal-review skill + Streamlit gate-status page

**Dependencies:** STORY-013

---

#### STORY-021: Rolling Win-Rate Monitor

**Epic:** EPIC-005 · **Priority:** Should Have · **Estimate:** 2 points

**User Story:**
As a user, I want a warning when my rolling 50-trade win rate drops below 52% so that I pause and investigate before losses compound.

**Acceptance Criteria:**
- [ ] `caimts.validation.gates.rolling_win_rate(journal, window=50)` returns float or None if < window trades
- [ ] `caimts.validation.gates.warning_if_below_threshold(rolling_rate, threshold=0.52)` returns Warning dict or None
- [ ] Journal review skill surfaces the warning
- [ ] Streamlit gate-status page renders the warning prominently
- [ ] Unit-tested

**Technical Notes:**
- Warning is advisory only — does NOT block signal generation (user judgement required)

**Dependencies:** STORY-020

---

## Sprint Allocation

### Sprint 1 (Weeks 1–2, 2026-04-23 → 2026-05-07) · 10 points · Goal: Project foundation + first MCP server working end-to-end

| Story | Pts | Priority |
|---|---|---|
| STORY-001: Scaffolding + common module | 3 | Must |
| STORY-007: Signal schema & models | 2 | Must |
| STORY-002: TA/Price MCP server | 5 | Must |

**Deliverable:** `uv sync` works on a clean clone; TA MCP server registered in `.mcp.json` and Claude can call `get_ohlcv` end-to-end.

**Risks:** MCP Python SDK learning curve — budget more time for STORY-002 than the points suggest if this is first exposure.

---

### Sprint 2 (Weeks 3–4, 2026-05-07 → 2026-05-21) · 10 points · Goal: Remaining ccxt-based MCP servers + watchlist config

| Story | Pts | Priority |
|---|---|---|
| STORY-004: Derivatives MCP server | 3 | Must |
| STORY-006: Watchlist configuration | 2 | Must |
| STORY-003: On-chain MCP server | 5 | Must |

**Deliverable:** Three MCP servers live; watchlist driving analysis scope.

**Risks:** Santiment free-tier quota tighter than assumed → may need to cache more aggressively or scope test runs.

---

### Sprint 3 (Weeks 5–6, 2026-05-21 → 2026-06-04) · 10 points · Goal: Complete data layer + analyst helpers ready

| Story | Pts | Priority |
|---|---|---|
| STORY-005: News & sentiment MCP | 5 | Must |
| STORY-008: Pre-screen ranking logic | 3 | Must |
| STORY-012: Progress logging helper | 2 | Should |

**Deliverable:** All 4 data MCPs operational; pre-screen working against fixture + real watchlist.

**Risks:** Reddit OAuth setup takes longer than expected.

---

### Sprint 4 (Weeks 7–8, 2026-06-04 → 2026-06-18) · 10 points · Goal: Analyst infrastructure + durable journal

| Story | Pts | Priority |
|---|---|---|
| STORY-009: Analyst MCP server | 5 | Must |
| STORY-013: Signal journal | 5 | Must |

**Deliverable:** Analyst-side tools callable; journal atomically append + update working.

**Risks:** Atomic file-write semantics subtler than they look — pay attention to Windows fsync behavior.

---

### Sprint 5 (Weeks 9–10, 2026-06-18 → 2026-07-02) · 8 points · Goal: First end-to-end runnable skill (cheap mode)

| Story | Pts | Priority |
|---|---|---|
| STORY-014: Market-snapshot archive | 3 | Must |
| STORY-010: Cheap-mode skill (`/caimts-quick`) | 5 | Must |

**Deliverable:** `/caimts-quick` produces a useful daily briefing end-to-end; snapshot archived.

**Risks:** First real prompt-engineering work — briefing quality will need iteration. Accept 1–2 iteration cycles.

---

### Sprint 6 (Weeks 11–12, 2026-07-02 → 2026-07-16) · 5 points · Goal: Deep-mode orchestration pipeline

| Story | Pts | Priority |
|---|---|---|
| STORY-011a: Deep-mode orchestration + snapshot assembly | 5 | Must |

**Deliverable:** `/caimts-analyze` executes the full data-gathering flow and produces a complete `mode="deep"` snapshot with all 4 sources populated. No signals yet.

**Risks:** MCP parallel fan-out may hit rate-limit edges under simultaneous load from 4 servers. Plan for a defensive retry layer if hit.

**Why single-story sprint:** Deliberately focused — the deep-mode skill is the crown jewel and 011a is the half where plumbing correctness matters most. Ship light, verify thoroughly.

---

### Sprint 7 (Weeks 13–14, 2026-07-16 → 2026-07-30) · 5 points · Goal: Deep-mode synthesis + first signals emitted

| Story | Pts | Priority |
|---|---|---|
| STORY-011b: Deep-mode synthesis + signal emission | 5 | Must |

**Deliverable:** `/caimts-analyze` emits structured signals end-to-end with reasoning. First forward-test–eligible scan.

**Risks:** Prompt-engineering iteration risk. The "70% confidence" calibration, zero-signal UX, multi-source citation enforcement are all new territory. Plan for 2–3 iteration cycles within this sprint and accept v1 that needs tuning in Phase 5.

**Why single-story sprint:** Same focus rationale as Sprint 6. Combined 6+7 are the 10-pt "deep-mode skill" work with a natural checkpoint between orchestration and reasoning.

---

### Sprint 8 (Weeks 15–16, 2026-07-30 → 2026-08-13) · 10 points · Goal: Outcome capture + validation gates

| Story | Pts | Priority |
|---|---|---|
| STORY-015: Outcome capture skill | 5 | Must |
| STORY-020: Forward-test gate computation | 3 | Must |
| STORY-021: Rolling win-rate monitor | 2 | Should |

**Deliverable:** Full close-signal flow + gate status computation + rolling monitor warning. Forward-test validation substrate complete.

**Risks:** Low — straightforward Python over existing journal.

---

### Sprint 9 (Weeks 17–18, 2026-08-13 → 2026-08-27) · 10 points · Goal: Streamlit dashboard main views

| Story | Pts | Priority |
|---|---|---|
| STORY-016: Streamlit latest scan view | 5 | Must |
| STORY-017: Streamlit asset deep-dive + journal | 5 | Must |

**Deliverable:** Dashboard usable for daily post-mortem work.

**Risks:** Streamlit multi-page + state-sharing idiosyncrasies. Plan for one iteration after first use.

---

### Sprint 10 (Weeks 19–20, 2026-08-27 → 2026-09-10) · 6 points · Goal: Review surfaces complete — MVP ready for forward-test

| Story | Pts | Priority |
|---|---|---|
| STORY-018: Streamlit cross-run comparison | 3 | Should |
| STORY-019: Journal review skill | 3 | Should |

**Deliverable:** All 22 stories done. MVP complete. Forward-testing (M6 per brief) begins.

**Risks:** Low. Deliberately lighter sprint to leave 4 pts of buffer for polish, bug-fixing, and Phase 5 prep.

---

## Epic Traceability

| Epic ID | Epic Name | Stories | Total Points | Sprints |
|---|---|---|---|---|
| EPIC-001 | Data Foundation (MCP Layer) | STORY-001, 002, 003, 004, 005, 006 | 23 | 1–3 |
| EPIC-002 | Signal Engine (Dual-Mode) | STORY-007, 008, 009, 010, 011a, 011b, 012 | 27 | 1, 3–7 |
| EPIC-003 | Persistence Layer | STORY-013, 014, 015 | 13 | 4, 5, 8 |
| EPIC-004 | Review Interfaces | STORY-016, 017, 018, 019 | 16 | 9–10 |
| EPIC-005 | Validation & Monitoring | STORY-020, 021 | 5 | 8 |

**Total:** 22 stories · 84 points · 10 sprints

---

## Requirements Coverage (FR → Story)

| FR | FR Name | Story | Sprint |
|---|---|---|---|
| FR-001 | TA/Price MCP Server | STORY-002 | 1 |
| FR-002 | On-Chain MCP Server | STORY-003 | 2 |
| FR-003 | Derivatives MCP Server | STORY-004 | 2 |
| FR-004 | News & Sentiment MCP Server | STORY-005 | 3 |
| FR-005 | Watchlist Configuration | STORY-006 | 2 |
| FR-006 | Deep-Mode Analyst Skill | STORY-011a, 011b | 6, 7 |
| FR-007 | Multi-Source Reasoning | STORY-011b | 7 |
| FR-008 | Structured Signal Schema | STORY-007 | 1 |
| FR-009 | In-Chat Signal Delivery | STORY-010, 011b | 5, 7 |
| FR-010 | Two-Pass Pre-Screening | STORY-008 | 3 |
| FR-011 | Signal Journal | STORY-013 | 4 |
| FR-012 | Market-Snapshot Archive | STORY-014, STORY-011a | 5, 6 |
| FR-013 | Outcome Capture | STORY-015 | 8 |
| FR-014 | Streamlit Review Dashboard | STORY-016, 017, 018 | 9–10 |
| FR-015 | Journal Review Skill | STORY-019 | 10 |
| FR-016 | Forward-Test Tracking | STORY-020 | 8 |
| FR-017 | Rolling Win-Rate Monitor | STORY-021 | 8 |
| FR-018 | Dual-Mode Analysis | STORY-010, 011a, 011b | 5, 6, 7 |

All 18 FRs covered. No orphans.

---

## Risks and Mitigation

**High:**
- **STORY-011b (Deep-mode synthesis) prompt-engineering risk** — 5 points, but prompt quality determines signal quality. *Mitigation:* The split into 011a + 011b means 011a validates the plumbing first, so 011b focuses purely on reasoning quality. Expect 2–3 iteration cycles within Sprint 7. Ship v1 that works end-to-end even if imperfect; tune during Phase 5 forward-test.
- **MCP SDK learning curve (Sprint 1)** — First exposure to the official `mcp` Python SDK. *Mitigation:* Budget Sprint 1 pessimistically; it's fine to slip by a sprint at the start.

**Medium:**
- **Spare-time velocity variability** — 10 pts/sprint assumes ~10 hrs/week; real personal-project weeks swing between 4 and 20 hours. *Mitigation:* Re-estimate after Sprint 1 actuals.
- **Streamlit idiosyncrasies (Sprint 8)** — Multi-page state, cache invalidation. *Mitigation:* Budget a half-sprint buffer if needed.
- **Free-tier API quota on on-chain data (Sprint 2)** — Santiment free tier may not cover the full watchlist. *Mitigation:* Null-fallback pattern (FR-002) already handles this; may need to document known coverage gaps.

**Low:**
- **ccxt version drift** — Pin tight via uv.lock.
- **Windows fsync behavior** — Integration-test with simulated crash (Sprint 4).

---

## Dependencies

**External services needed by Sprint #:**
- Sprint 1: None (Binance public API — no key required)
- Sprint 2: Santiment API key (register early in Sprint 1)
- Sprint 3: Reddit OAuth2 app credentials (register in Sprint 2)

**Internal dependencies:** Cleanly linear — every story's dependencies point backward in sprint order.

---

## Definition of Done

For a story to be considered complete:
- [ ] Code committed to main branch
- [ ] Unit tests written and passing (≥70% coverage on core modules per NFR-010)
- [ ] Integration tests written where applicable (marked `@pytest.mark.network`)
- [ ] `ruff check` passes; `mypy` clean on affected modules
- [ ] Acceptance criteria all checked off
- [ ] For skills: manually smoke-tested in Claude Code
- [ ] For MCP servers: at least one end-to-end call verified
- [ ] Relevant docs updated (README, CLAUDE.md)
- [ ] `uv.lock` committed if deps changed

---

## Next Steps

**Immediate:** Begin Sprint 1

Run `/bmad:create-story STORY-001` to generate a detailed story document for the first story, OR run `/bmad:dev-story STORY-001` to start implementing immediately.

**Recommended:** Start with `/bmad:dev-story STORY-001` — the scaffolding story is concrete enough that the detailed-story pass doesn't add much value. Reserve `/bmad:create-story` for complex stories — STORY-011b (the prompt-engineering heart) is the clearest candidate.

**Sprint cadence:**
- Sprint length: 2 weeks
- Capacity target: 8–10 points per sprint
- Re-estimate after Sprint 1 completes (will inform whether the 9-sprint target is realistic)

---

**This plan was created using BMAD Method v6 — Phase 4 (Implementation Planning)**

*To continue: Run `/bmad:workflow-status` to see your progress, or `/bmad:dev-story STORY-001` to start implementing.*
