# Product Brief: CAIMTS - Crypto AI MCP Trading System

**Date:** 2026-04-21
**Author:** domtu
**Version:** 1.0
**Project Type:** api
**Project Level:** 2 (Medium — 5–15 stories)

---

## Executive Summary

CAIMTS is an **on-demand**, AI-assisted crypto swing-trading signal generator that synthesizes price/TA, on-chain, derivatives, and news/social sentiment data through MCP (Model Context Protocol) servers into actionable trade signals. Built for a single retail trader (personal use), it is invoked from within Claude Code when the user chooses to analyze the market — no daemon, no scheduler, no always-on infrastructure. Each analysis run (a) queries live data through MCP servers, (b) has Claude reason across all sources and return high-conviction swing-trade signals directly in the chat, (c) writes structured entries to a signal journal, and (d) persists a full market-snapshot data file to a local archive. A separate **Streamlit review dashboard** — launched on-demand when the user wants to review — reads the archive to provide interactive visualization, cross-run comparison, and Python-backed ad-hoc analysis. The trader reviews reasoning and executes manually. Validation is done via **live forward-testing (paper trading)** — backtesting is intentionally excluded because it's not meaningful for an LLM-driven multi-dimensional pipeline (see "Out of Scope" for rationale).

---

## Problem Statement

### The Problem

The user can't synthesize TA + on-chain + news + derivatives data fast enough manually. Previous trading systems relied purely on technical analysis, missing critical dimensions (whale flows, funding rates, sentiment shifts, narrative changes) that frequently invalidate or confirm TA setups. Without a holistic multi-source view, signals are either too late, too noisy, or miss setups entirely because no single human can watch all data streams in real time.

### Why Now?

- LLMs are now capable enough to reason over heterogeneous data streams and produce coherent trade theses
- MCP (Model Context Protocol) provides a clean, standardized way to plug data sources into AI agents
- Free-tier APIs (Binance, CoinGecko, Santiment free, Reddit, etc.) cover enough surface area to build a serious signal engine without paid-data commitments
- The user already has a TA foundation — adding the missing dimensions is an incremental upgrade, not a rewrite

### Impact if Unsolved

- Continued reliance on pure-TA signals, leaving high-quality multi-dimensional setups on the table
- Emotionally-driven or FOMO-driven trade decisions due to incomplete context
- Wasted time manually scrolling X, checking Glassnode, watching funding — work that could be collapsed into a single prompt

---

## Target Audience

### Primary Users

- **The user (single retail swing trader)** — builds and operates the system for personal trading. Medium-to-high tech savvy (comfortable with Python, APIs, self-hosting). Existing trader with TA background looking to expand into multi-source analysis.

### Secondary Users

None. This is explicitly a personal-use system. No multi-tenant, no friends/team access, no commercial rollout.

### User Needs

- **Synthesis** — a single invocation that ingests TA, on-chain, derivatives, and news/sentiment and reasons about them together
- **Signal quality over quantity** — 2–3 high-conviction signals per analysis run beats 20 noisy ones
- **Validation via forward-testing** — paper-trade signals live and measure real outcomes before committing capital (backtesting is intentionally excluded)
- **On-demand, not always-on** — no background daemon or push notifications. User opens Claude Code, runs a prompt, gets signals. Zero idle resource use.

---

## Solution Overview

### Proposed Solution

CAIMTS is delivered as **a suite of MCP servers plus a Claude Code skill**, not a standalone app. The MCP servers (Python processes) expose tools for querying each data domain: price/TA, on-chain, derivatives, and news/sentiment. The Claude Code skill defines the analyst logic: when the user invokes it (e.g., "/caimts-analyze" or a natural-language trigger), Claude Code — playing the role of the AI analyst — queries each MCP server for fresh data on the watchlist, synthesizes across sources, and returns structured swing-trade signals in the chat, with reasoning, entry/exit/stop suggestions, and confidence scores.

Two durable artifacts are produced on every run: (1) a **signal journal** entry per generated signal — a structured, append-only log that captures full reasoning, cited data inputs, confidence, entry/stop/target, and (later) the realized outcome; and (2) a **market-snapshot data file** (JSON/Parquet) — a structured archive of every data point the analyst saw at scan time: watchlist state, TA indicators per asset, on-chain/derivatives readings, sentiment/news items. Both artifacts are the durable history.

A separate **Streamlit review dashboard** sits on top of these data files. It is launched on-demand (via a slash command or shortcut) when the user wants to review the market: the scan does not start the dashboard. When launched, it reads the archive and provides interactive exploration — the user can switch assets dynamically, filter signals, compare scans across history, and (because it's Python-native) call into analysis code live to pull fresh prices or recompute indicators. Killed when the user is done. The **data-viewer separation is deliberate**: if Streamlit becomes unmaintainable years later, the JSON/Parquet archive is untouched and a new viewer can be rebuilt against it.

Journal + snapshot archive + on-demand dashboard together enable post-mortems ("what was the market state when the AI made this call?"), cross-run comparison ("have I seen this setup before?"), and validation. Nothing runs when the user isn't actively using it.

### Key Features

- **MCP data servers** — modular Python MCP servers for each data domain, pluggable so paid/alternative sources can be swapped in later
- **Claude Code analyst skill** — a skill (or slash command) that orchestrates the end-to-end analysis run when invoked
- **Multi-source AI reasoning** — the LLM (Claude) reasons over TA + on-chain + derivatives + news in a single pass to produce signals
- **Swing-trade focus** — holds from days to weeks; not intraday/scalping
- **Asset coverage** — top 20–50 majors by market cap (configurable watchlist)
- **Signal journal** — structured, append-only log of every generated signal: full reasoning, cited data per source, confidence, entry/stop/target, timestamp. When a trade window closes, outcome is recorded (win/loss/timeout/manual-close) and optional post-mortem notes. Serves three purposes: (1) forward-test validation, (2) pattern analysis (which reasoning shapes predict winners?), (3) prompt/criteria refinement feedback loop.
- **Market-snapshot archive (per run)** — each analysis run persists the full market state to disk as a structured data file (JSON and/or Parquet, e.g., `docs/snapshots/2026-04-22T14-30.json`). Captures watchlist state, per-asset TA indicators, on-chain/derivatives readings, sentiment scores, and news items — everything the analyst saw. Durable history: viewer-agnostic, future-proof.
- **Streamlit review dashboard (on-demand)** — a local Streamlit app launched manually when the user wants to review (e.g., via `streamlit run` or a slash command). Reads the snapshot archive + signal journal to provide: (a) **watchlist heatmap** across all scanned assets; (b) **per-asset TA charts** with user-switchable indicators and timeframes; (c) **on-chain & derivatives panels**; (d) **sentiment & news timeline**; (e) **cross-run comparison** — load any past scan and compare against the latest or against each other; (f) **Python-backed ad-hoc queries** — pull fresh prices, recompute indicators, run custom filters live. Killed when the user is done. Does NOT auto-start with a scan.
- **Journal review skill** — a companion skill that analyzes the journal on demand (e.g., "review my last 20 signals") to surface patterns: which data sources contributed to winners vs losers, which reasoning styles overfit, which asset classes perform
- **In-chat signal delivery** — signals returned as structured markdown in the Claude Code session; no push channels (no Telegram, no email, no desktop notifications)
- **Signal-only execution** — no auto-trading; user manually executes approved signals
- **Zero idle footprint** — no daemon, no scheduler, no background processes. MCP servers only run while Claude Code is using them.

### Value Proposition

Transforms the user from a single-dimension TA trader into a multi-dimensional analyst without the cognitive load and without infrastructure overhead. One prompt in Claude Code replaces a half-hour of scrolling Binance + Santiment + funding-rate dashboards + X. The AI does the synthesis; the user keeps the final trade decision. Because every run persists both a structured journal entry AND a full market-snapshot data file, the user can launch the Streamlit dashboard any time to interactively review the current scan, compare it against history, and run ad-hoc analysis — the system builds its own post-mortem material over time. Measured outcome: when the user does decide to check the market, they get 2–3 high-conviction signals per run instead of missing them in the noise, and have the interactive historical context to learn from each trade.

---

## Business Objectives

### Goals

- Ship a working signal engine that produces multi-source swing-trade signals
- Achieve the tiered forward-test go-live gate (see Success Criteria): ≥55% over 40 paper trades for soft go-live at reduced size, ≥55% over 100 trades for full-confidence scale-up
- Build a signal journal that enables pattern analysis and iterative improvement of signal quality over time
- Eliminate the need for manual chart-watching across multiple tools/tabs
- Build on a modular MCP architecture so the system can grow (more data sources, more exchanges, auto-execution later)

### Success Metrics

- **Signal volume:** 2–3 high-conviction signals per analysis run (not 0, not 20)
- **Soft go-live gate:** ≥ 55% win rate over the first 40 forward-test (paper) trades → begin trading real capital at **reduced position sizes (e.g., quarter size)**
- **Full-confidence gate:** ≥ 55% win rate over 100 cumulative trades (paper + live) → scale to normal position sizes
- **Ongoing monitoring:** Rolling 50-trade win rate stays above 52%. If it drops below, pause trading and investigate via journal.
- **Time per run:** A full analysis completes in minutes, not hours of manual research
- **Signal quality:** User agrees with AI's reasoning on > 80% of signals reviewed
- **Journal completeness:** 100% of generated signals logged with reasoning + outcomes captured within 1 week of trade window close

### Business Value

Personal-use project — "business value" = the user's trading performance and time saved. No monetization, no user acquisition, no commercial KPIs. The return is (a) better trade selection than pure TA, (b) reclaimed hours previously spent on multi-tab research, (c) a reusable MCP framework that can power future trading projects.

---

## Scope

### In Scope

- Python MCP servers for each data domain: price/TA (Binance), on-chain (free Santiment / free Glassnode alternatives), derivatives (Binance funding/OI), news & social (Reddit, crypto news RSS, free sentiment feeds)
- A Claude Code skill (or slash command) that orchestrates the on-demand analysis run
- Swing-trade signals only (timeframe: days to weeks)
- Top 20–50 majors asset universe (configurable watchlist)
- **Signal journal** — structured, append-only log of generated signals with reasoning, cited data inputs, entry/stop/target, and (post-close) outcomes. Schema designed for both validation and pattern analysis.
- **Market-snapshot archive** — per-scan structured data file (JSON/Parquet) capturing the full set of data the analyst saw. Viewer-agnostic and durable — the canonical history.
- **Streamlit review dashboard** — on-demand local Python/Streamlit app that reads the snapshot archive + journal to provide interactive visualization: watchlist heatmap, per-asset TA charts, on-chain/derivatives panels, sentiment/news timeline, cross-run comparison, and live Python-backed ad-hoc analysis. Launched manually when reviewing, killed when done.
- **Journal review skill** — on-demand companion skill (in Claude Code) to analyze the journal and surface patterns in natural language (winners vs losers by reasoning style, by data source contribution, by asset, by confidence bucket). Complements the Streamlit visual review.
- In-chat signal output (structured markdown in the Claude Code session)
- Local deployment on Windows PC
- Free data sources only
- Signal-only output (no trade execution)

### Out of Scope

- **Backtesting engine.** Intentionally excluded. Backtesting is meaningful for deterministic TA-rule strategies, but not for an LLM-driven multi-dimensional pipeline: (a) historical on-chain and sentiment data coverage is sparse on free tiers, so replays would validate a different system than the one running live; (b) sentiment models and LLMs evolve — re-running today's model on 2022 Reddit posts doesn't represent either era honestly; (c) LLM reasoning is non-deterministic, so "replays" don't cleanly reproduce the live behavior. Validation is done through live forward-testing instead.
- Background daemons, schedulers, cron jobs, or any continuously-running process
- Push notifications (Telegram bot, Discord webhook, email alerts, desktop notifications)
- **Always-on web apps or dashboards.** The Streamlit review dashboard is in scope but explicitly **on-demand only** — the user launches it manually when reviewing and kills it when done. It does NOT start automatically with scans, it does NOT run persistently in the background, and the analyst skill produces its durable artifacts (journal + snapshot) whether Streamlit is running or not.
- Auto-execution / live trading integration
- Intraday / scalping signals
- Multi-user support, authentication, multi-tenancy
- Cloud / remote deployment
- Commercial / SaaS features (billing, onboarding, support)
- Paid data subscriptions (Nansen, Glassnode Pro, CryptoQuant, etc.)
- Multiple exchanges for data ingestion (Binance only in v1)
- Mobile app
- Portfolio management / tax reporting

### Future Considerations

- Auto-execution with configurable risk limits (position size, confidence threshold, daily loss cap)
- Additional data exchanges (Bybit for better derivs, Coinbase for US-regulated spot)
- Intraday signal mode for shorter-timeframe plays
- Paid data integration (once signal quality is proven and edge is identified)
- Scheduled / server-side operation (only if the on-demand model proves insufficient)
- Additional MCP servers (macro data, DeFi TVL, perp DEX data like Hyperliquid)

---

## Key Stakeholders

- **domtu (User / Builder / Operator)** — High influence. Sole stakeholder. Defines requirements, builds the system, operates it, uses the signals.

---

## Constraints and Assumptions

### Constraints

- **Budget:** Free data/API sources only in v1
- **Language:** Python backend (chosen for ecosystem fit: pandas, ccxt, TA libraries, MCP Python SDK)
- **Runtime model:** On-demand only — no daemons, no schedulers, no always-on infrastructure
- **UI:** Claude Code chat for the interactive signal-generation flow; a Streamlit dashboard (launched on-demand, killed when done) for visual market-state review and cross-run exploration. No always-on web app, no push channels.
- **Deployment:** Local Windows PC only
- **Execution:** Signal-only (no auto-trade); user executes manually
- **Team:** Solo builder, spare-time schedule
- **Data:** Binance is the sole exchange data source for v1

### Assumptions

- Binance public API remains stable and free for the data volumes needed
- Free on-chain and sentiment sources (Santiment free tier, Reddit API, public RSS) provide enough signal to meaningfully improve on pure TA
- MCP server pattern is mature enough to build production-quality servers (standard specs exist for reading/writing)
- Claude Code is the user's primary interface — they're comfortable invoking CAIMTS from a CC session rather than a purpose-built UI
- The user's on-demand check cadence (a few times per week) is sufficient for swing trades; no signals are lost by not running 24/7
- Statistical rigor (200–400+ trades) is not achievable at personal-project timescales. A tiered gate (40 soft / 100 full / ongoing rolling) with **position-size as the shock absorber** is accepted as the pragmatic compromise: reduced size absorbs the statistical uncertainty during early live trading, not a larger sample size.
- Claude Code's LLM token cost for a full analysis run stays within reasonable personal budget

---

## Success Criteria

- **Analysis run works end-to-end** — user invokes the skill in Claude Code, MCP servers pull fresh data, AI analyst reasons across sources, signals are returned in the chat
- **Tiered validation gate** (the "it's working" moment AND the only validation gate before risking real capital):
  - **Soft go-live gate:** ≥ 55% over first 40 forward-test trades → begin live trading at **quarter position size**
  - **Full-confidence gate:** ≥ 55% over 100 cumulative trades (paper + live combined) → scale to normal position size
  - **Ongoing:** Rolling 50-trade win rate stays ≥ 52%. Drop below → pause & investigate via journal.

  **Why tiered (honest math):** At 40 trades, a 55% observed rate has a 95% confidence interval of roughly [39%, 70%] — statistically indistinguishable from no edge. At 100 trades → [45%, 65%]. At 400 trades → [50%, 60%] (finally clears 50% with 95% confidence). But 400 trades at 2–3 signals/run is 2+ years of forward-testing, impractical for a personal project. The tiered gate accepts that **statistical rigor isn't achievable at personal-project timescales**, so instead we use **position-size as a shock absorber**: reduced size until more data accumulates, normal size once we've seen 100 trades, and ongoing rolling monitoring as the real long-run check.
- **Signal journal captures every signal with full reasoning** — enables retrospective review and iterative improvement
- **Market-snapshot archive written per run** — durable JSON/Parquet files persist the full market state regardless of whether Streamlit is running
- **On-demand Streamlit dashboard works** — user can launch, interactively review any past or current snapshot, compare across scans, and run ad-hoc Python-backed queries; dashboard shuts down cleanly when done
- **2–3 high-quality signals per run** when market conditions warrant (silence when there's nothing good — no forced signals)
- **User replaces multi-tab manual research with a single CAIMTS invocation**
- **User agrees with AI's reasoning** on > 80% of reviewed signals (sanity check that the AI isn't hallucinating or producing shallow analysis)

---

## Timeline and Milestones

### Target Launch

**No fixed deadline — build it right.** Priority is signal quality, not speed. Soft go-live gate: ≥55% over 40 paper trades at quarter size. Full-confidence gate: ≥55% over 100 cumulative trades at normal size.

### Key Milestones

- **M1 — MCP Foundation:** MCP servers for price/TA and on-chain working, queryable from Claude Code
- **M2 — Analyst Skill v1:** Claude Code skill / slash command produces structured signals from TA + on-chain inputs when invoked
- **M3 — Multi-source Complete:** Derivatives and news/sentiment MCP servers added; analyst skill synthesizes all four dimensions in a single run
- **M4 — Journal + Snapshot Data Layer:** Append-only signal journal schema defined; per-run market-snapshot file (JSON/Parquet) captures full analyst inputs; outcome-capture flow working. The durable data layer for everything downstream.
- **M5 — Streamlit Review Dashboard:** On-demand local Streamlit app that reads the snapshot + journal archive. Interactive watchlist heatmap, per-asset TA charts, on-chain/derivatives panels, sentiment/news timeline, cross-run comparison, and live Python-backed queries. Launched manually; closes cleanly.
- **M6 — Journal Review Skill:** Claude Code companion skill that analyzes the journal in natural language (winners/losers by reasoning, data source, asset, confidence). Complements the Streamlit visual review.
- **M7 — Forward Test 40 Trades (Soft Gate):** Paper-trade 40 signals end-to-end; iterate on prompts using journal insights and dashboard post-mortems
- **M8 — Soft Go-Live:** If 40-trade win rate ≥ 55%, begin live trading at **quarter position size**
- **M9 — Full-Confidence Gate (100 trades):** Once 100 cumulative trades logged (paper + live) and rolling win rate ≥ 55%, scale to **normal position size**
- **M10 — Ongoing Monitoring:** Rolling 50-trade win rate monitored indefinitely; drop below 52% triggers pause + journal review

---

## Risks and Mitigation

- **Risk:** Signal quality below 55% threshold — system produces no real edge over pure TA
  - **Likelihood:** Medium
  - **Mitigation:** No capital at risk until soft gate hits (40 trades @ ≥55%). Use journal-review skill to identify which reasoning patterns and data sources correlate with winners vs losers, then iterate on the analyst prompt. Don't call it a failure without at least two iteration cycles informed by journal insights.

- **Risk:** 40-trade sample is statistically inconclusive (CI at 55% observed ≈ [39%, 70%] — indistinguishable from no edge)
  - **Likelihood:** High — this is a mathematical fact, not a speculation
  - **Mitigation:** The tiered gate. Quarter position sizes during trades 40–100 limit exposure to ~25% of notional risk while the sample grows. At 100 trades the CI tightens enough to justify normal size. Rolling 50-trade monitoring catches regime breakdown going forward.

- **Risk:** Rolling-window monitoring fires false alarms during normal variance (50-trade window drops below 52% due to luck, pauses a system that's actually fine)
  - **Likelihood:** Medium
  - **Mitigation:** A pause doesn't mean "kill the system" — it means "stop, review the journal, and decide." If journal review shows the losses are random variance rather than a pattern (e.g., a new market regime, a data-source going stale), resume trading. The pause is a forcing function to check in, not a veto.

- **Risk:** Free data sources insufficient — need paid data (Glassnode, Nansen) to get real edge
  - **Likelihood:** Medium
  - **Mitigation:** Design MCP data layer as pluggable so paid sources can be swapped in without rewriting signal engine; if free sources fail, user accepts a small budget as a phase-2 decision


- **Risk:** Binance API changes, rate limits, or regional access issues
  - **Likelihood:** Low–Medium
  - **Mitigation:** Abstract the exchange interface (via ccxt or custom layer) so another exchange can be dropped in; don't hardcode Binance assumptions in signal logic

- **Risk:** AI hallucinates or produces shallow reasoning that looks convincing but is wrong
  - **Likelihood:** Medium–High
  - **Mitigation:** Structured output format with required fields (entry, stop, target, reasoning per data source, cited data points); user reviews every signal before execution; the signal journal + journal-review skill surface which reasoning patterns correlate with losing trades, driving iterative prompt improvements

- **Risk:** On-demand model means user forgets to check and misses signals
  - **Likelihood:** Medium
  - **Mitigation:** Swing trades have days-long windows — a signal missed on Monday is often still actionable Wednesday. User can build a personal habit (e.g., "run CAIMTS every morning with coffee"). If this becomes a real problem, fall back to a scheduled/server-side mode in a future phase.

- **Risk:** LLM token cost per full analysis run is high (many assets × many data sources)
  - **Likelihood:** Medium
  - **Mitigation:** Two-pass architecture — cheap pre-screen narrows the watchlist to candidates, then full analysis only runs on those. Cache MCP data responses within a run. Measure $/run explicitly and optimize if it drifts.

- **Risk:** Streamlit app rots over time — Python/library upgrades break the dashboard, leaving the user unable to visually review history
  - **Likelihood:** Medium (multi-year horizon)
  - **Mitigation:** **Strict data/viewer separation.** The snapshot archive and journal are plain JSON/Parquet — viewer-agnostic and durable. If Streamlit breaks, the history is intact and a replacement viewer can be built against the same files. Pin Streamlit + dependency versions via uv/pip-tools lockfile so the app stays runnable as long as the locked environment exists. Optionally, a minimal fallback CLI that can render basic plots from the archive (out of scope for v1, future consideration).

---

## Next Steps

1. Create Product Requirements Document (PRD) — `/bmad:prd`
2. Conduct user research (optional) — `/bmad:research`
3. Create UX design (if UI-heavy) — `/bmad:create-ux-design`

---

**This document was created using BMAD Method v6 — Phase 1 (Analysis)**

*To continue: Run `/bmad:workflow-status` to see your progress and next recommended workflow.*
