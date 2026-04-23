# Product Requirements Document: CAIMTS - Crypto AI MCP Trading System

**Date:** 2026-04-22
**Author:** domtu
**Version:** 1.0
**Project Type:** api
**Project Level:** 2 (Medium — 5–15 stories)
**Status:** Draft

---

## Document Overview

This Product Requirements Document (PRD) defines the functional and non-functional requirements for CAIMTS. It serves as the source of truth for what will be built and provides traceability from requirements through implementation.

**Related Documents:**
- Product Brief: `docs/product-brief-caimts-2026-04-21.md`

---

## Executive Summary

CAIMTS is an **on-demand**, AI-assisted crypto swing-trading signal generator. It is not a standalone app but rather a suite of MCP (Model Context Protocol) servers plus a Claude Code skill: when the user invokes the analyst skill in Claude Code, the system queries live market data (price/TA, on-chain, derivatives, news/social sentiment), has Claude reason across all sources, and returns high-conviction swing-trade signals in the chat session. Every run writes durable artifacts — a signal journal entry and a market-snapshot data file — to a local archive. A separate on-demand Streamlit dashboard provides interactive visual review over the archive. Validation is via live forward-testing (backtesting is intentionally excluded); go-live uses a tiered gate (40 trades at quarter-size, 100 trades at full size, ongoing rolling monitor).

---

## Product Goals

### Business Objectives

- Ship a working multi-source swing-trade signal engine that synthesizes TA, on-chain, derivatives, and news/sentiment in one pass
- Achieve the tiered forward-test go-live gate: ≥55% over 40 paper trades (soft gate → quarter size), ≥55% over 100 cumulative trades (full gate → normal size), ongoing rolling 50-trade window ≥52%
- Build a signal journal that enables pattern analysis and iterative improvement
- Eliminate the need for manual chart-watching across multiple tools/tabs
- Build on modular MCP architecture so the system can grow (more data sources, exchanges, auto-execution later)

### Success Metrics

- **Signal volume:** 2–3 high-conviction signals per analysis run
- **Soft go-live gate:** ≥55% win rate over first 40 forward-test trades → quarter position size
- **Full-confidence gate:** ≥55% over 100 cumulative trades → normal position size
- **Ongoing:** rolling 50-trade win rate ≥52%
- **Time per run:** full analysis completes in minutes, not hours of manual research
- **Signal quality:** user agrees with AI's reasoning on >80% of signals
- **Journal completeness:** 100% of signals logged with reasoning + outcomes captured within 1 week of trade window close

---

## Functional Requirements

Functional Requirements (FRs) define **what** the system does — specific features and behaviors.

Each requirement includes:
- **ID**: Unique identifier (FR-001, FR-002, etc.)
- **Priority**: Must Have / Should Have / Could Have (MoSCoW)
- **Description**: What the system should do
- **Acceptance Criteria**: How to verify it's complete

---

### FR-001: TA/Price MCP Server

**Priority:** Must Have

**Description:**
A Python MCP server that exposes tools for querying Binance spot + perpetual market data. Provides OHLCV candles across multiple timeframes (1h, 4h, 1d, 1w), plus computed technical indicators (RSI, MACD, EMA/SMA, Bollinger Bands, ATR) on demand.

**Acceptance Criteria:**
- [ ] MCP server registered and discoverable by Claude Code
- [ ] Tool: `get_ohlcv(symbol, timeframe, limit)` returns candle data
- [ ] Tool: `get_indicators(symbol, timeframe, indicators[])` returns computed TA values
- [ ] Tool: `get_market_summary(symbol)` returns spot price, 24h change, volume, market cap
- [ ] Server respects Binance free-tier rate limits (weight-based)
- [ ] Server fails gracefully on network/API errors with structured error responses

**Dependencies:** None

---

### FR-002: On-Chain MCP Server

**Priority:** Must Have

**Description:**
A Python MCP server that exposes tools for querying on-chain metrics from free-tier sources (Santiment free API, CoinGecko, other public sources). Provides whale flows, exchange in/outflows, active addresses, and network activity.

**Acceptance Criteria:**
- [ ] MCP server registered and discoverable by Claude Code
- [ ] Tool: `get_exchange_flows(symbol, window)` returns inflow/outflow deltas
- [ ] Tool: `get_whale_activity(symbol, threshold)` returns large transaction summary
- [ ] Tool: `get_network_metrics(symbol)` returns active addresses, tx count, etc.
- [ ] Data-source abstraction allows adding paid sources later without changing tool signatures
- [ ] Server respects free-tier rate limits and caches responses within a run
- [ ] Server returns `null` + reason code when a metric is unavailable for an asset (many alts lack coverage)

**Dependencies:** None

---

### FR-003: Derivatives MCP Server

**Priority:** Must Have

**Description:**
A Python MCP server that exposes tools for querying Binance derivatives market data. Provides funding rates, open interest, liquidation data, and long/short ratios.

**Acceptance Criteria:**
- [ ] MCP server registered and discoverable by Claude Code
- [ ] Tool: `get_funding_rate(symbol, history?)` returns current + historical funding
- [ ] Tool: `get_open_interest(symbol, timeframe)` returns OI time series
- [ ] Tool: `get_liquidations(symbol, window)` returns recent liquidation summary
- [ ] Tool: `get_long_short_ratio(symbol)` returns top-trader and global ratios
- [ ] Server respects Binance Futures rate limits

**Dependencies:** None

---

### FR-004: News & Sentiment MCP Server

**Priority:** Must Have

**Description:**
A Python MCP server that exposes tools for querying free-tier news and sentiment data. Sources: crypto news RSS feeds, Reddit API (r/cryptocurrency, r/bitcoin, asset-specific subs), free sentiment feeds where available.

**Acceptance Criteria:**
- [ ] MCP server registered and discoverable by Claude Code
- [ ] Tool: `get_recent_news(symbol, hours)` returns recent news items with source, timestamp, headline, URL
- [ ] Tool: `get_social_sentiment(symbol, window)` returns directional sentiment score + sample posts
- [ ] Tool: `get_trending_topics(window)` returns market-wide narratives/trends
- [ ] Server deduplicates repeated news items
- [ ] Server respects Reddit/RSS rate limits

**Dependencies:** None

---

### FR-005: Watchlist Configuration

**Priority:** Must Have

**Description:**
A user-editable configuration file defines the asset universe CAIMTS scans. Defaults to top 20–50 majors by market cap; user can manually add/remove. Used by the analyst skill to determine which assets to analyze per run.

**Acceptance Criteria:**
- [ ] Config file at `config/watchlist.yaml` (or similar)
- [ ] Supports top-N-by-marketcap preset (e.g. `top: 30`)
- [ ] Supports explicit include/exclude lists
- [ ] Changes take effect on next analysis run without restart (file is re-read each run)
- [ ] Analyst skill reads watchlist at the start of every run

**Dependencies:** None

---

### FR-006: Deep-Mode Analyst Skill

**Priority:** Must Have

**Description:**
A Claude Code skill (`/caimts-analyze`) that orchestrates the full multi-source analysis flow: load watchlist → pre-screen → query all MCP servers for candidates → synthesize across sources via LLM reasoning → produce structured signals → write artifacts → render in chat. This is the **deep mode** of the dual-mode design (see FR-018). Only deep-mode runs emit signals to the journal.

**Acceptance Criteria:**
- [ ] Skill is installed at `~/.claude/skills/caimts-analyst/SKILL.md` (or project-scoped at `.claude/skills/`)
- [ ] Invocation via natural language ("analyze markets") OR slash command
- [ ] Skill loads watchlist from config file
- [ ] Skill invokes all four MCP servers (TA, on-chain, derivatives, news) for relevant assets
- [ ] Skill triggers Claude to perform multi-source reasoning and emit signals per FR-007
- [ ] Skill writes signal journal entries (FR-011) and market-snapshot file (FR-012) before returning
- [ ] Skill returns signals in chat using structured markdown (FR-009)
- [ ] Skill handles partial-data gracefully (e.g., no on-chain data for some alts → reason from remaining sources, flag the gap)

**Dependencies:** FR-001, FR-002, FR-003, FR-004, FR-005, FR-007, FR-009, FR-011, FR-012

---

### FR-007: Multi-Source Reasoning

**Priority:** Must Have

**Description:**
The analyst reasons across all four data sources in a single pass and produces signals only when convergent evidence supports them. The reasoning must cite specific data points from each source it relies on.

**Acceptance Criteria:**
- [ ] Reasoning output cites at least 2 data sources per signal (e.g., "TA shows breakout AND funding is neutral AND exchange outflows positive")
- [ ] Confidence score is derived from breadth of supporting evidence (more sources agreeing → higher confidence)
- [ ] Signals are produced only when confidence clears a threshold — **default 0.70** (configurable); zero-signal runs are acceptable
- [ ] Reasoning is structured: per-source assessment → synthesis → conclusion with entry/stop/target
- [ ] Output handles data gaps explicitly ("On-chain data unavailable for SYM — signal based on TA + derivs + news only")

**Dependencies:** FR-006

---

### FR-008: Structured Signal Schema

**Priority:** Must Have

**Description:**
Every signal emitted by the system conforms to a fixed structured schema to enable journaling, validation, and downstream analysis.

**Acceptance Criteria:**
- [ ] Schema includes: `signal_id`, `timestamp`, `symbol`, `direction` (long or short — both emitted; shorts tagged as requiring futures execution since user trades spot manually), `timeframe`, `entry_zone`, `stop_loss`, `take_profit_targets[]`, `confidence` (0–1), `reasoning_by_source` (dict keyed by TA/on-chain/derivs/news), `synthesis`, `data_sources_used[]`, `data_gaps[]`, `execution_venue` (spot | futures-required)
- [ ] Schema documented in `docs/schemas/signal.schema.json` (JSON Schema)
- [ ] Analyst skill always produces signals matching this schema
- [ ] Schema is versioned; schema version included in each signal entry

**Dependencies:** None (prerequisite for FR-007, FR-011)

---

### FR-009: In-Chat Signal Delivery

**Priority:** Must Have

**Description:**
The analyst skill renders signals as structured markdown in the Claude Code chat session. No push channels (no Telegram, no email, no desktop notifications).

**Acceptance Criteria:**
- [ ] Each signal rendered as a markdown section with: symbol header, direction badge, confidence, entry/stop/target, per-source reasoning bullets, synthesis paragraph, data gaps
- [ ] Zero-signal runs display a summary ("Scanned 30 assets, no high-conviction setups this run. Noteworthy mentions: [3 near-misses]")
- [ ] Run summary at top/bottom: number of signals, timestamp, watchlist size, time taken
- [ ] Artifact paths shown: "Signals written to `docs/journal/...`; snapshot at `docs/snapshots/...`"

**Dependencies:** FR-006, FR-007

---

### FR-010: Two-Pass Pre-Screening

**Priority:** Should Have

**Description:**
To manage LLM token cost, the analyst skill runs a cheap pre-screen across the full watchlist first (simple numeric filters — e.g., price momentum, volume spike, funding anomaly) to narrow to a candidate set, then invokes full multi-source reasoning only on candidates.

**Acceptance Criteria:**
- [ ] Pre-screen defined as a deterministic Python filter (no LLM) using TA/derivs MCP data
- [ ] Pre-screen outputs a ranked candidate list — **default top 12** (configurable)
- [ ] Full analysis runs only on candidates
- [ ] Non-candidates still appear in the snapshot archive with their pre-screen scores
- [ ] User can override pre-screen via config (e.g., `force_include: [BTC, ETH]`)

**Dependencies:** FR-001, FR-003, FR-006

---

### FR-011: Signal Journal

**Priority:** Must Have

**Description:**
Every signal is written to an append-only journal. Journal entries capture the full signal, plus post-close fields for outcome tracking.

**Acceptance Criteria:**
- [ ] Journal stored as JSONL at `docs/journal/signals.jsonl` (one entry per line)
- [ ] Each entry includes full signal per FR-008 schema, plus: `status` (open/closed/cancelled), `outcome` (win/loss/timeout/manual-close — null until closed), `outcome_pnl_pct`, `outcome_notes` (free-text post-mortem)
- [ ] Writes are append-only for new signals. Outcome updates use **in-place edit** of existing entries (the journal file is tracked in git, so commit history provides a cheap audit trail)
- [ ] Journal is human-readable and machine-parseable
- [ ] Journal entries are written atomically (no partial writes on crash)

**Dependencies:** FR-008

---

### FR-012: Market-Snapshot Archive

**Priority:** Must Have

**Description:**
Every analysis run persists the full market-data snapshot the analyst saw to a timestamped structured file. This is the durable, viewer-agnostic history used by the Streamlit dashboard and any future viewer.

**Acceptance Criteria:**
- [ ] Snapshot written to `docs/snapshots/{YYYY-MM-DDTHH-MM}.json` as JSON (human-readable, tool-agnostic; migration to Parquet is a future consideration if file sizes become problematic)
- [ ] Includes: watchlist state, pre-screen scores, per-asset TA data (prices, indicators across timeframes), per-asset on-chain metrics, per-asset derivatives data, news items + sentiment scores, run metadata (timestamp, watchlist version, MCP server versions)
- [ ] Schema documented in `docs/schemas/snapshot.schema.json`
- [ ] Schema versioned; each snapshot includes its schema version
- [ ] Written before chat response returns (artifact-first principle)
- [ ] File is self-describing enough that a future viewer can be written against it without other context

**Dependencies:** None

---

### FR-013: Outcome Capture

**Priority:** Must Have

**Description:**
A mechanism for the user to mark trade outcomes in the journal: win/loss/timeout/manual-close, realized PnL, and optional post-mortem notes. Drives forward-test win-rate calculation.

**Acceptance Criteria:**
- [ ] Slash command or skill (e.g., `/caimts-close-signal SIGNAL-ID`) prompts user for outcome details
- [ ] Alternatively: user can edit the journal directly (JSONL is human-editable)
- [ ] Outcome-capture interface is designed to allow an automated implementation to slot in later (e.g., pull closing price from Binance at scheduled checkpoints). MVP ships with manual-only capture; architecture must leave the seam for future auto-capture without refactoring journal schema or skill surface.
- [ ] Closed signals feed into win-rate metrics
- [ ] Unclosed signals older than their timeframe trigger a "needs outcome" prompt when user runs `/caimts-review` or similar

**Dependencies:** FR-011

---

### FR-014: Streamlit Review Dashboard

**Priority:** Must Have

**Description:**
A local Streamlit app that provides interactive visual review over the snapshot archive + signal journal. Launched on-demand only; does NOT run persistently.

**Acceptance Criteria:**
- [ ] Launched via `streamlit run caimts_dashboard.py` or slash command (e.g., `/caimts-review`)
- [ ] Reads snapshot files from `docs/snapshots/` and journal from `docs/journal/`
- [ ] Provides the following views:
  - **Latest scan view** — watchlist heatmap, per-asset TA charts, on-chain/derivatives panels, sentiment/news timeline
  - **Asset deep-dive** — select any asset, see all data dimensions side by side
  - **Scan history** — list of all past scans, filter by date/symbol
  - **Cross-run comparison** — load two+ snapshots, compare side-by-side
  - **Journal view** — all signals with outcomes, filterable by symbol/status/confidence
- [ ] Python-backed ad-hoc queries: user can recompute indicators on the fly or pull fresh prices
- [ ] Closes cleanly when user stops the process
- [ ] Does NOT auto-start with analysis runs

**Dependencies:** FR-011, FR-012

---

### FR-015: Journal Review Skill

**Priority:** Should Have

**Description:**
A Claude Code companion skill (e.g., `/caimts-journal-review`) that analyzes the journal in natural language and surfaces patterns: winners vs losers by reasoning style, by data source contribution, by asset, by confidence bucket. Complements the Streamlit visual review.

**Acceptance Criteria:**
- [ ] Skill invoked via slash command (e.g. `/caimts-journal-review` or `/caimts-review-journal [window]`)
- [ ] Skill reads `docs/journal/signals.jsonl`
- [ ] Outputs natural-language analysis: overall win rate, per-asset win rate, per-confidence-bucket win rate, reasoning patterns in winners vs losers, suggested prompt/criteria adjustments
- [ ] Supports windowed analysis: last N signals, last M days, specific asset
- [ ] Outputs can be written back to `docs/journal/review-{date}.md` for history

**Dependencies:** FR-011, FR-013

---

### FR-016: Forward-Test Tracking

**Priority:** Must Have

**Description:**
System tracks the tiered forward-test validation gate: paper-trade count, running win rate, soft-gate status (40 trades @ ≥55%), full-confidence-gate status (100 cumulative @ ≥55%). Surfaces current stage to the user.

**Acceptance Criteria:**
- [ ] Derived from the journal — no separate source of truth
- [ ] Computed on-demand (no background process)
- [ ] User can query status via journal review skill or Streamlit dashboard
- [ ] Output shows: count closed, current win rate, gate status (below soft / soft-gate hit / above soft / full-confidence hit), recommended position size (paper / quarter / normal)
- [ ] Position-size recommendation is advisory, not enforced (signal-only system — user executes manually anyway)

**Dependencies:** FR-011, FR-013

---

### FR-018: Dual-Mode Analysis (Cheap Mode + Deep Mode)

**Priority:** Must Have

**Description:**
CAIMTS exposes two analysis skills, reflecting different cost/depth trade-offs and use cases:

- **Cheap mode (`/caimts-quick`)** — daily pulse check. Runs the deterministic pre-screen across the full watchlist, queries the TA MCP server for basic context (price, 24h change, RSI, trend) plus optionally a light touch of derivatives/on-chain data (e.g., funding-rate anomalies, notable exchange flows — skill's choice within budget), and renders a concise natural-language summary in chat ("BTC and ETH showing strength; SOL breaking out near resistance; funding flipping positive on AVAX; watchlist otherwise quiet"). **Emits NO signals. Writes NO journal entries. Writes a lightweight snapshot tagged `mode: "quick"`.** Target token cost: ≤ 10% of Claude Max 5x session budget — gives the skill real room to produce a useful daily briefing rather than a minimal summary.

- **Deep mode (`/caimts-analyze`)** — periodic deep dive. Runs the full multi-source flow per FR-006: pre-screen → all 4 MCP servers on candidates → LLM multi-source synthesis → emit signals → write full snapshot + journal entries. Snapshot tagged `mode: "deep"`. Target token cost: ≤ 40% of Claude Max 5x session budget — generous headspace for deep reasoning, not just data volume. The extra budget (vs the previous 30% target) goes into richer per-candidate context (more history, more timeframes, more news items) and longer synthesis chains of thought.

The user decides when to invoke each: cheap mode for the "is anything interesting?" daily question, deep mode when cheap mode flags something worth investigating or on a scheduled weekly-ish deep dive.

**Acceptance Criteria:**
- [ ] Two distinct skills exist: `/caimts-quick` and `/caimts-analyze`
- [ ] Cheap mode run completes in < 3 minutes (vs deep mode's 30 min budget)
- [ ] Cheap mode produces natural-language market summary, does NOT emit structured signals
- [ ] Deep mode runs exactly the flow defined by FR-006
- [ ] Snapshots from both modes share the same schema, differing only in `mode` field and which optional sections are populated (cheap mode leaves `per_asset.onchain`, `per_asset.derivatives`, `per_asset.news_sentiment` as null)
- [ ] Journal only contains deep-mode signal entries (cheap mode never writes signals)
- [ ] Both modes write to the same `docs/snapshots/` directory; filename includes mode: `{timestamp}-{mode}.json`

**Dependencies:** FR-001 (TA MCP — used by both modes), FR-006 (deep mode impl), FR-010 (pre-screen — used by both modes), FR-011 (journal — only written by deep mode), FR-012 (snapshot schema — extended with mode field)

---

### FR-017: Rolling Win-Rate Monitor

**Priority:** Should Have

**Description:**
Ongoing monitor that computes the rolling 50-trade win rate. When the rolling window drops below 52%, surface a warning prompting user review (pause live trading and investigate via journal).

**Acceptance Criteria:**
- [ ] Computed on-demand from journal
- [ ] Surfaced in journal review skill output and Streamlit dashboard
- [ ] Warning message when rolling window < 52%: "⚠ Rolling 50-trade win rate: X% (below 52% threshold). Recommended: pause live trading, review journal for pattern breakdown."
- [ ] Warning is advisory — system does not block signal generation (user judgement required)

**Dependencies:** FR-016

---

## Non-Functional Requirements

Non-Functional Requirements (NFRs) define **how** the system performs — quality attributes and constraints.

---

### NFR-001: Analysis Run Performance

**Priority:** Must Have

**Description:**
A full analysis run (pre-screen → full analysis → signal + artifact generation) should complete in under 30 minutes. Speed is explicitly **not** the design priority — the user invokes on-demand and can walk away while it runs. Thoroughness and signal quality matter more than sub-minute responsiveness.

**Acceptance Criteria:**
- [ ] Target: 95th percentile run completes in < 30 minutes for a 30-asset watchlist
- [ ] Hard ceiling: run completes in < 60 minutes or fails with timeout + partial results written to the snapshot archive
- [ ] Progress is observable — user can see which MCP server / which asset is currently being processed (not a silent black box)

**Rationale:**
User workflow is "open PC, invoke scan, walk away, come back" — not real-time. Given the no-daemon on-demand model, it's acceptable for a scan to take a coffee-break amount of time if that means deeper per-asset analysis or more thorough multi-source reasoning. The 30-minute target leaves the architecture room to make quality-over-speed trade-offs (e.g., larger LLM context, more TA timeframes per asset, richer sentiment aggregation) without optimization pressure. Still bounded though — 30 min is the "go make coffee" line, 60 min is the "something is broken" line.

---

### NFR-002: Artifact Durability

**Priority:** Must Have

**Description:**
Signal journal entries and market-snapshot files must be written durably before the chat response is returned. No signals reach the user without a corresponding archive entry.

**Acceptance Criteria:**
- [ ] Atomic writes (temp file + rename) for snapshot files
- [ ] Journal writes use flush + fsync before chat response
- [ ] On write failure, analyst skill aborts and reports the error in chat — does NOT deliver signals silently without archive

**Rationale:**
The journal + snapshot archive IS the validation substrate. Signals without archive entries are unverifiable and invalidate forward-test statistics.

---

### NFR-003: Data/Viewer Separation

**Priority:** Must Have

**Description:**
The snapshot and journal schemas must be viewer-agnostic and self-documenting so that the Streamlit dashboard (or any future viewer) can be replaced without data loss.

**Acceptance Criteria:**
- [ ] Snapshot and journal files are plain JSON/JSONL/Parquet, human-readable where practical
- [ ] Schemas versioned and documented via JSON Schema files in `docs/schemas/`
- [ ] No schema field requires Streamlit-specific knowledge to interpret
- [ ] A reader could be built in any language against the schemas without running CAIMTS code

**Rationale:**
Streamlit may rot over multi-year horizons due to Python/library drift. The durable data layer protects the history investment.

---

### NFR-004: API Key & Secret Handling

**Priority:** Must Have

**Description:**
API keys (where required — e.g., Santiment, Reddit) are loaded from environment variables or a local `.env` file. Never logged, never written to journal/snapshot files, never committed to git.

**Acceptance Criteria:**
- [ ] `.env.example` file documents required variables; real `.env` gitignored
- [ ] MCP servers read keys from env at startup
- [ ] Structured logging scrubs known secret-bearing fields
- [ ] Journal/snapshot writers never include key material

**Rationale:**
Even a personal project should not leak credentials into artifacts that may later be shared or version-controlled.

---

### NFR-005: LLM Token Budget (Claude Max Session)

**Priority:** Must Have

**Description:**
The user is on the Claude Max 5x plan, which grants a fixed token allowance per 5-hour session. CAIMTS scans must fit comfortably within this envelope so the user retains headroom for other Claude Code work.

**Acceptance Criteria:**
- [ ] **Deep-mode scan** target: consumes ≤ **40%** of Claude Max 5x session token budget per run (i.e., user could run 2 deep scans per 5-hour session with 20% headroom for other work)
- [ ] **Cheap-mode scan** target: consumes ≤ **10%** of session budget per run (user could run ~5–6 quick checks in a session with headroom, enough to produce a useful daily briefing)
- [ ] Each run reports estimated token consumption in chat (as % of Max 5x session budget) and writes it to `run_metadata.token_spend_estimate_pct` in the snapshot
- [ ] Two-pass pre-screening (FR-010) used in deep mode to stay within budget
- [ ] If a deep-mode run exceeds 60% of session budget (1.5× target), surface a warning to user

**Rationale:**
Claude Max is a fixed-allowance plan, not per-token pricing. The real constraint is "does a scan blow up my session budget and block other work." The percentage framing directly captures that. With 1 deep scan/day + 2 cheap pulses/day as the planned cadence, daily usage is ~60% of one 5-hour session. Across a 24-hour day (~4.8 sessions worth of budget on Max 5x), daily CAIMTS usage is ~12% of total daily tokens — leaving plenty for unrelated Claude Code work. The 40% per-deep-scan target (vs a tighter 30%) is intentional: it gives Claude headspace for deep reasoning, not just more data volume.

---

### NFR-006: Platform & Runtime

**Priority:** Must Have

**Description:**
Runs on Windows 10/11 with Python 3.11+. No OS-specific shortcuts that would break portability later (Linux-on-WSL / macOS is a future-compatibility goal, not MVP).

**Acceptance Criteria:**
- [ ] All paths use `pathlib` (no raw backslash/forward-slash assumptions)
- [ ] Process spawning uses `subprocess` with `shell=False`
- [ ] Encoding specified explicitly on file I/O (UTF-8)
- [ ] No dependencies that require C-extensions unavailable on Windows

**Rationale:**
User's primary environment is Windows. Future-proofing for Linux/Mac keeps the door open for cloud deployment in later phases.

---

### NFR-007: Zero Idle Footprint

**Priority:** Must Have

**Description:**
When the user is not actively running CAIMTS, no CAIMTS processes run. No background daemons, no schedulers, no persistent services.

**Acceptance Criteria:**
- [ ] Analyst skill runs MCP servers on-demand per run, then they exit (or stay up only while Claude Code session is using them — per MCP lifecycle norms)
- [ ] Streamlit dashboard runs only while user has it open; killable with Ctrl+C; no auto-restart hooks
- [ ] No cron jobs, no systemd units, no startup items, no Windows Scheduled Tasks installed
- [ ] `ps` / Task Manager shows no CAIMTS-related processes between sessions

**Rationale:**
Core design principle from the product brief — user explicitly does not want an always-on system.

---

### NFR-008: Dependency Pinning

**Priority:** Must Have

**Description:**
Python dependencies are pinned via lockfile (uv or pip-tools). Reproducible installs across time and machines.

**Acceptance Criteria:**
- [ ] `pyproject.toml` declares dependency ranges
- [ ] Lockfile (`uv.lock` or `requirements.lock`) pins exact versions
- [ ] Setup instructions: clone → `uv sync` (or `pip-sync`) → run
- [ ] Streamlit version explicitly pinned to reduce rot risk (NFR-003 data-layer separation is the true long-term mitigation)

**Rationale:**
Streamlit + MCP + TA libraries all have fast-moving APIs. Without pinning, a fresh install six months later may not run.

---

### NFR-009: Rate-Limit Compliance

**Priority:** Must Have

**Description:**
MCP servers must respect free-tier rate limits of all external APIs (Binance weight-based limits, Reddit per-minute, Santiment free-tier daily quota, etc.). Exceeding limits must not crash the run — instead, return partial data with explicit "rate-limited" flags.

**Acceptance Criteria:**
- [ ] Each MCP server documents the external-API limits it operates under
- [ ] Per-server rate-limiter (token bucket or similar) enforces limits
- [ ] Rate-limit hits return structured warnings, not exceptions
- [ ] Analyst skill handles partial data per FR-007

**Rationale:**
Free-tier API ban/throttle = user unable to use the system. Defensive posture required.

---

### NFR-010: Testability

**Priority:** Should Have

**Description:**
Core logic (signal schema, journal writes, pre-screen filters, snapshot schema) is unit-testable without hitting external APIs. MCP servers have integration tests gated on network access.

**Acceptance Criteria:**
- [ ] Unit test suite runs offline (`pytest` with no network)
- [ ] Fixtures include sample MCP responses for deterministic testing
- [ ] Integration tests marked with `@pytest.mark.network`; skipped by default
- [ ] Core signal-generation logic covered > 70% by unit tests

**Rationale:**
Prompt and criteria will iterate during forward-test. Tests provide a safety net against regressions during refactors.

---

## Epics

Epics are logical groupings of related functionality that will be broken down into user stories during sprint planning (Phase 4).

---

### EPIC-001: Data Foundation (MCP Layer)

**Description:**
Four modular Python MCP servers plus watchlist configuration form the data layer. Each MCP server is independently testable and swappable; paid data sources can be substituted later without touching the signal engine.

**Functional Requirements:**
- FR-001 (TA/Price MCP Server)
- FR-002 (On-Chain MCP Server)
- FR-003 (Derivatives MCP Server)
- FR-004 (News & Sentiment MCP Server)
- FR-005 (Watchlist Configuration)

**Story Count Estimate:** 5–7 stories

**Priority:** Must Have

**Business Value:**
Without this layer, nothing downstream is possible. This is the foundation of the entire multi-source analysis proposition.

---

### EPIC-002: Signal Engine (Dual-Mode)

**Description:**
The analyst skills (quick + deep) and their reasoning logic. Orchestrates MCP queries, invokes Claude for multi-source synthesis in deep mode, emits structured signals, and renders output in chat.

**Functional Requirements:**
- FR-006 (Deep-Mode Analyst Skill)
- FR-007 (Multi-Source Reasoning)
- FR-008 (Structured Signal Schema)
- FR-009 (In-Chat Signal Delivery)
- FR-010 (Two-Pass Pre-Screening)
- FR-018 (Dual-Mode Analysis — Cheap + Deep)

**Story Count Estimate:** 5–7 stories

**Priority:** Must Have

**Business Value:**
The core "it" of the system — what the user invokes and what produces the signals they trade on. Dual-mode directly addresses the session-budget constraint: most days the user runs cheap mode (pulse check) and only invokes deep mode when something warrants it.

---

### EPIC-003: Persistence Layer

**Description:**
The durable data artifacts: signal journal + market-snapshot archive + outcome capture. Everything else (dashboards, reviews, validation gates) reads from here. Schemas are versioned and viewer-agnostic.

**Functional Requirements:**
- FR-011 (Signal Journal)
- FR-012 (Market-Snapshot Archive)
- FR-013 (Outcome Capture)

**Story Count Estimate:** 3–5 stories

**Priority:** Must Have

**Business Value:**
Foundation for validation, pattern analysis, and post-mortems. Also the insurance policy against viewer rot — if Streamlit breaks later, the data is safe.

---

### EPIC-004: Review Interfaces

**Description:**
The two review surfaces over the persistence layer: the Streamlit dashboard (visual, on-demand) and the journal review skill (natural-language, in-chat). Complementary, not redundant.

**Functional Requirements:**
- FR-014 (Streamlit Review Dashboard)
- FR-015 (Journal Review Skill)

**Story Count Estimate:** 3–4 stories

**Priority:** Must Have for FR-014, Should Have for FR-015

**Business Value:**
Closes the learning loop. Without review surfaces, the journal + snapshot are write-only data that can't drive improvement.

---

### EPIC-005: Validation & Monitoring

**Description:**
The tiered forward-test gate logic and the ongoing rolling win-rate monitor. Computed from journal; no separate source of truth. Drives the go-live decision and ongoing regime-change detection.

**Functional Requirements:**
- FR-016 (Forward-Test Tracking)
- FR-017 (Rolling Win-Rate Monitor)

**Story Count Estimate:** 2–3 stories

**Priority:** Must Have for FR-016, Should Have for FR-017

**Business Value:**
The objective discipline that prevents premature go-live and catches regime breakdown after go-live. Without this, "≥55% over 40" is just a number in a doc.

---

## User Stories (High-Level)

Detailed user stories will be created during sprint planning (Phase 4). Preliminary examples per epic:

**EPIC-001 (Data Foundation):**
- As a trader, I want a TA MCP server so that Claude can query Binance prices and indicators during analysis.
- As a trader, I want a configurable watchlist so that I can focus analysis on the 30 coins I actually care about.

**EPIC-002 (Signal Engine):**
- As a trader, I want to invoke an analyst skill in Claude Code so that I can get signals without opening multiple tools.
- As a trader, I want signals to cite which data sources support them so that I can judge conviction at a glance.

**EPIC-003 (Persistence Layer):**
- As a trader, I want every signal automatically logged to a journal so that I can track outcomes and learn from history.
- As a trader, I want every scan's market state archived so that I can reconstruct the context of past trades.

**EPIC-004 (Review Interfaces):**
- As a trader, I want a Streamlit dashboard I can launch after a scan so that I can visually explore the market snapshot.
- As a trader, I want to ask Claude "review my last 20 signals" so that I can spot patterns in winners vs losers.

**EPIC-005 (Validation & Monitoring):**
- As a trader, I want the system to tell me which position-size tier I'm qualified for so that I don't over-allocate before the data warrants it.
- As a trader, I want a warning when my rolling 50-trade win rate drops below 52% so that I pause and investigate before losses compound.

---

## User Personas

- **domtu (sole user/operator/builder)** — Medium-to-high tech savvy retail crypto trader. Comfortable with Python, APIs, Windows self-hosting. Existing TA-based trading background; wants to add multi-dimensional analysis. Primary interface: Claude Code + a browser tab for the Streamlit dashboard.

---

## User Flows

### UF-1: Standard Analysis Run (Most Common)
1. User opens PC, launches Claude Code in the CAIMTS project directory
2. User invokes the analyst skill (slash command or natural-language prompt)
3. System loads watchlist, queries all four MCP servers for each asset
4. Pre-screen narrows to candidates
5. Claude performs full multi-source reasoning on candidates
6. System writes signal journal entries + market snapshot to disk
7. Signals rendered in chat as structured markdown
8. User reviews signals, manually executes chosen ones on exchange
9. User closes Claude Code — nothing keeps running

### UF-2: Visual Review / Post-Mortem
1. User launches Streamlit dashboard (`streamlit run ...` or slash command)
2. Browser opens localhost dashboard
3. User explores: latest scan heatmap → drill into an asset → check its TA / on-chain / news panels
4. User loads a past scan from history and compares side-by-side with latest
5. User closes browser tab, Ctrl+C the Streamlit process
6. Nothing keeps running

### UF-3: Closing a Trade (Outcome Capture)
1. User's manually-placed trade hits TP or SL on exchange
2. User invokes `/caimts-close-signal SIG-{id}` in Claude Code
3. System prompts for outcome, PnL %, notes
4. Journal updated with outcome fields
5. On next analysis run or `/caimts-journal-review`, win-rate metrics reflect the closed trade

### UF-4: Journal Review
1. User invokes `/caimts-journal-review` (or scoped: `last 20 signals` / `asset BTC`)
2. System reads journal, computes patterns (win rates, reasoning-pattern analysis)
3. Output rendered in chat; optionally written to `docs/journal/review-{date}.md`
4. User applies insights (prompt tuning, criteria adjustments) in next iteration

---

## Dependencies

### Internal Dependencies

- Claude Code installed and configured (primary runtime host)
- BMAD v6 skills installed (for project workflow, separate from CAIMTS itself)
- Python 3.11+ installed
- `uv` (or `pip-tools`) for dependency management
- Git for version control

### External Dependencies

- **Binance public API** — TA + derivatives data. No API key required for public endpoints used.
- **Santiment free tier** — on-chain metrics. Requires API key (rate-limited).
- **CoinGecko API** — market-cap ranking for watchlist. No key required.
- **Reddit API** — social sentiment. Requires app registration (OAuth2).
- **Crypto news RSS feeds** — news. Free.
- **Claude API** (via Claude Code) — LLM reasoning. Cost per run tracked.
- **MCP Python SDK** — for building servers.
- **Streamlit** — for review dashboard.
- **Python TA/data libraries** — pandas, ta-lib or pandas-ta, ccxt (likely), plotly (for Streamlit charts).

---

## Assumptions

- Binance public API remains stable, free, and accessible from the user's region
- Free on-chain and sentiment sources (Santiment free tier, Reddit, RSS) provide enough signal to meaningfully improve on pure TA
- MCP Python SDK is stable enough to build production-quality servers
- Claude Code is the user's primary interface — they're comfortable invoking CAIMTS from a CC session rather than a purpose-built UI
- User's on-demand check cadence (a few times per week) is sufficient for swing trades; no signals are "lost" by not running 24/7
- Statistical rigor (200–400+ trades) is not achievable at personal-project timescales; tiered position-size gate (40 / 100 / ongoing) is the accepted pragmatic compromise
- Claude's LLM token cost per analysis run stays within the NFR-005 budget
- Streamlit's library ecosystem is stable enough for a 1–2 year useful life; data/viewer separation (NFR-003) covers the long tail

---

## Out of Scope

- **Backtesting engine** — intentionally excluded. Backtesting is meaningful for deterministic TA-rule strategies, but not for an LLM-driven multi-dimensional pipeline (sparse historical data, model drift, non-deterministic reasoning). Validation is done through live forward-testing instead.
- **Background daemons, schedulers, cron jobs, or any continuously-running process**
- **Push notifications** — Telegram, Discord, email, desktop notifications
- **Always-on web apps or persistent dashboards** — the Streamlit review dashboard is explicitly on-demand only
- **Auto-execution / live trading integration** — signal-only in v1; user executes manually
- **Intraday / scalping signals** — swing only (days to weeks)
- **Multi-user support, authentication, multi-tenancy**
- **Cloud / remote deployment**
- **Commercial / SaaS features** (billing, onboarding, support)
- **Paid data subscriptions** (Nansen, Glassnode Pro, CryptoQuant) — data sources are free-tier only in v1
- **Multiple exchanges for data ingestion** — Binance only in v1
- **Mobile app**
- **Portfolio management / tax reporting**

---

## Resolved Design Decisions

All Phase 2 open questions were resolved during PRD review. For each decision, the driving rationale is captured alongside to inform Phase 3 architecture.

- **D1 (FR-011 — Journal mutation model):** **In-place edit.** Outcome fields on the existing journal entry get filled in on close. The journal directory is tracked in git, so commits form the audit trail — zero extra code. Keeps the journal to a single JSONL file.
- **D2 (FR-013 — Automated outcome capture):** **Leave architectural room.** MVP ships with manual-only capture via `/caimts-close-signal`. Architecture must design the outcome-capture seam so an automated implementation (scheduled Binance price check at TP/SL levels) can slot in later without refactoring the journal schema or skill surface.
- **D3 (FR-007 — Confidence threshold default):** **0.70** — balanced default. Tunable via config for forward-test iteration.
- **D4 (FR-010 — Pre-screen candidate count):** **Top 12** by default. Balances LLM cost against coverage. Config-overridable.
- **D5 (NFR-003 / FR-012 — Snapshot format):** **JSON for MVP.** Human-readable, trivially inspectable, no library dependency. Parquet migration is a future consideration if file sizes become painful (unlikely at ~500KB–2MB per scan for a 30-asset watchlist).
- **D6 (FR-008 — Signal direction):** **Emit both long and short signals.** Shorts are tagged with `execution_venue: "futures-required"` in the schema so the user can filter or act accordingly. Spot-long signals tagged `execution_venue: "spot"`.

---

## Approval & Sign-off

### Stakeholders

- **domtu (User / Builder / Operator)** — sole stakeholder. Defines requirements, builds the system, operates it, uses the signals.

### Approval Status

- [ ] Product Owner (self)
- [x] Engineering Lead (self)
- [ ] Design Lead (N/A — no design phase for this project)
- [ ] QA Lead (self, during dev/forward-test)

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-04-22 | domtu | Initial PRD |

---

## Next Steps

### Phase 3: Architecture

Run `/bmad:architecture` to create system architecture based on these requirements.

The architecture will address:
- All 18 functional requirements (FRs)
- All 10 non-functional requirements (NFRs)
- Technical stack decisions (MCP SDK choice, TA library, etc.)
- Data models and schemas (signal, snapshot, journal) — implementing the decisions D1–D6 above
- System components and their interfaces
- Concrete design for the outcome-capture seam (per D2) so future auto-capture can drop in cleanly

### Phase 4: Sprint Planning

After architecture is complete, run `/bmad:sprint-planning` to:
- Break 5 epics into detailed user stories
- Estimate story complexity
- Plan implementation order (likely: EPIC-001 → EPIC-002 → EPIC-003 → EPIC-004 → EPIC-005)
- Begin implementation with `/bmad:dev-story`

---

**This document was created using BMAD Method v6 — Phase 2 (Planning)**

*To continue: Run `/bmad:workflow-status` to see your progress and next recommended workflow.*

---

## Appendix A: Requirements Traceability Matrix

| Epic ID | Epic Name | Functional Requirements | Story Count (Est.) |
|---------|-----------|-------------------------|-------------------|
| EPIC-001 | Data Foundation (MCP Layer) | FR-001, FR-002, FR-003, FR-004, FR-005 | 5–7 |
| EPIC-002 | Signal Engine (Dual-Mode) | FR-006, FR-007, FR-008, FR-009, FR-010, FR-018 | 5–7 |
| EPIC-003 | Persistence Layer | FR-011, FR-012, FR-013 | 3–5 |
| EPIC-004 | Review Interfaces | FR-014, FR-015 | 3–4 |
| EPIC-005 | Validation & Monitoring | FR-016, FR-017 | 2–3 |

**Total estimated stories:** 18–26 (consistent with Level 2: 5–15 target, slightly above — acceptable given the scope, including dual-mode addition)

---

## Appendix B: Prioritization Details

**Functional Requirements:**
- **Must Have (15):** FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, FR-008, FR-009, FR-011, FR-012, FR-013, FR-014, FR-016, FR-018
- **Should Have (3):** FR-010, FR-015, FR-017
- **Could Have (0):** None in v1 scope — Could Haves are deferred to Future Considerations in the brief

**Non-Functional Requirements:**
- **Must Have (9):** NFR-001, NFR-002, NFR-003, NFR-004, NFR-005, NFR-006, NFR-007, NFR-008, NFR-009
- **Should Have (1):** NFR-010

**Rationale for prioritization:**
The three "Should Have" FRs (FR-010, FR-015, FR-017) are all enhancements to Must-Have capabilities:
- FR-010 (two-pass pre-screening) is a cost optimization — MVP works without it, but LLM cost risk increases
- FR-015 (journal review skill) can be manually done via Streamlit/reading the journal — skill automates and accelerates
- FR-017 (rolling monitor) is advisory — the tiered gate (FR-016) is the must-have validation logic

No "Won't Have (v1)" entries — the Out of Scope section serves that role comprehensively.
