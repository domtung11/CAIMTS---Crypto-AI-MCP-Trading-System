# System Architecture: CAIMTS - Crypto AI MCP Trading System

**Date:** 2026-04-22
**Architect:** domtu
**Version:** 1.0
**Project Type:** api
**Project Level:** 2 (Medium — 5–15 stories)
**Status:** Draft

---

## Document Overview

This document defines the technical architecture for CAIMTS, satisfying all 18 FRs and 10 NFRs from the PRD. Unlike a typical web-app architecture doc, CAIMTS is a **single-user, local, on-demand Python toolkit driven by Claude Code**. Sections dealing with multi-tenancy, HA, auth, load balancing, CDNs, and horizontal scaling are intentionally truncated or marked N/A — they don't apply to this system and over-engineering them would violate the "build it right, keep it simple" constraint from the brief.

**Related Documents:**
- Product Requirements Document: `docs/prd-caimts-2026-04-22.md`
- Product Brief: `docs/product-brief-caimts-2026-04-21.md`

---

## Executive Summary

CAIMTS is built as a **Python monorepo** delivering two runtime surfaces:

1. **Claude Code integration surface** — skill markdown files + MCP servers registered via `.mcp.json`. The analyst is **dual-mode**:
   - **Cheap mode (`/caimts-quick`)** — deterministic pre-screen + TA + optional lightweight data touch (funding/flows) + useful LLM briefing. Daily pulse check. No signals emitted. Target ≤ 10% Claude Max 5x session budget.
   - **Deep mode (`/caimts-analyze`)** — full multi-source LLM reasoning producing structured signals. Periodic deep dive. Target ≤ 40% session budget — generous headspace for deep reasoning.

   When invoked, Claude Code launches the relevant MCP servers as subprocesses, Claude reasons across the data they return, emits structured output, and writes durable artifacts to disk. MCP servers exit when Claude Code ends the session.

2. **Streamlit review surface** — a local Streamlit app launched manually by the user. Reads the durable artifacts (signal journal + snapshot archive) and provides interactive visualization, cross-run comparison, and Python-backed ad-hoc queries.

The two surfaces are fully decoupled — they never communicate directly. The **durable artifacts (JSONL journal + JSON snapshots) are the integration contract**. This is the core architectural principle: the write path and read path share data, not code. If the Streamlit app breaks years later, the data is safe and a new viewer can be built against the same files.

**Stack:** Python 3.11+ (3.11 floor), uv (package manager), official `mcp` SDK (stdio transport), `ccxt` (exchange abstraction), `pandas-ta` (indicators), `httpx` (HTTP), `pydantic v2` (schemas), `streamlit` + `plotly` (dashboard), `pytest` (tests), `ruff` + `mypy` (quality).

**Pattern:** Modular Monorepo. One Python package (`caimts`) with submodules for each concern. One repo, one lockfile, one test suite. No microservices, no distributed systems concerns.

---

## Architectural Drivers

These requirements drove the most significant architectural decisions:

1. **NFR-003 (Data/Viewer Separation)** → Durable schemas are the integration contract. JSON/JSONL on disk. Pydantic models validate at write time; readers are schema-tolerant.

2. **NFR-007 (Zero Idle Footprint)** → No background processes. MCP servers launched on-demand by Claude Code. Streamlit launched manually. No daemons, no schedulers, no service installs.

3. **NFR-001 (30-min Run Budget)** → Thoroughness over speed. Parallel MCP calls where cheap (different servers query different APIs); sequential where it yields better reasoning (same asset across sources). Progress logging required so user isn't watching a silent black box.

4. **NFR-002 (Artifact Durability)** → Atomic writes (temp file + rename) for snapshots. `flush + fsync` before returning signals. Abort-and-report on write failure — no silent signal delivery without archive.

5. **NFR-005 ($2/run LLM budget)** → Two-pass architecture. Cheap deterministic pre-screen in Python narrows the candidate list. Full LLM analysis only on top 12 candidates by default.

6. **NFR-009 (Rate-limit Compliance)** → Per-server token-bucket rate limiters. MCP tools return structured `rate_limited` warnings, never exceptions. Analyst skill continues with partial data.

7. **NFR-005 (Claude Max session budget)** → Dual-mode analysis (cheap + deep per FR-018). Cheap mode for daily pulse, deep mode for weekly dives. Both contribute to bounded session-budget consumption.

Drivers intentionally **not** prioritized (single-user, local system):
- Availability / HA
- Horizontal scalability
- Auth / authz
- Multi-region / DR
- CDN / load balancing

---

## System Overview

### High-Level Architecture

CAIMTS is a **modular monorepo** with two independent runtime surfaces connected by a durable data layer:

```
┌────────────────────────────────────────────────────────────────────────┐
│                           USER (in Claude Code)                         │
│                                                                          │
│   1. Invokes /caimts-analyze        2. (later) Invokes /caimts-review    │
│          │                                         │                      │
└──────────┼─────────────────────────────────────────┼──────────────────┘
           │                                         │
           ▼                                         ▼
┌──────────────────────────────┐        ┌──────────────────────────────┐
│   CLAUDE CODE (LLM runtime)   │        │    STREAMLIT APP (local)     │
│                               │        │                               │
│   • Reads SKILL.md            │        │    • Reads journal + snapshots│
│   • Calls MCP tools           │        │    • Renders interactive views│
│   • Synthesizes signals       │        │    • Runs ad-hoc queries      │
│   • Writes artifacts          │        │    • Killed when done         │
└──────┬───────────────┬────────┘        └──────────────┬────────────────┘
       │               │                                 │
       │ (MCP stdio)   │  (Python lib calls)             │ (File I/O)
       ▼               ▼                                 ▼
┌──────────────────────────────────────────────────────────────────────┐
│                          MCP SERVERS (subprocess)                      │
│   ┌─────────┐  ┌─────────┐  ┌──────────┐  ┌─────────┐                 │
│   │ ta/     │  │ onchain/│  │ derivs/  │  │ news/   │                 │
│   │ (ccxt)  │  │(santi.) │  │ (ccxt)   │  │(RSS/Red)│                 │
│   └─────────┘  └─────────┘  └──────────┘  └─────────┘                 │
│                                                                        │
│                          ┌─────────────────┐                           │
│                          │ analyst/        │ (pre-screen, validation)  │
│                          └─────────────────┘                           │
│                                                                        │
│                          ┌─────────────────┐                           │
│                          │ journal/,       │ (readers + writers)       │
│                          │ snapshots/      │                           │
│                          └─────────────────┘                           │
└──────────────────────┬──────────────────────┬─────────────────────────┘
                       │                      │
                       ▼                      ▼
              ┌──────────────────────────────────────┐
              │       DURABLE DATA LAYER (disk)       │
              │                                       │
              │  docs/journal/signals.jsonl           │
              │  docs/snapshots/{timestamp}.json      │
              │  docs/schemas/*.schema.json           │
              └──────────────────────────────────────┘
```

### Architectural Pattern

**Pattern:** Modular Monorepo (single Python package, multiple domain submodules) with a **Shared-Nothing Data Contract**.

**Rationale:**
- **Monorepo**: Single Level-2 project, single developer, tight coupling is fine. Avoids over-engineering.
- **Modular submodules**: Clear separation (MCP servers, analyst logic, journal, snapshots, dashboard) keeps the code navigable and lets each concern be tested independently.
- **Shared-Nothing Data Contract**: The Claude-Code write path and the Streamlit read path share only the on-disk JSON files — never Python code or in-memory state. This is the insurance policy against viewer rot (NFR-003).

**Explicitly NOT chosen:**
- **Microservices**: Unjustified for single-user local system.
- **Event-driven**: No events to drive; everything is on-demand.
- **Layered n-tier**: Too web-app-centric. MCP tool surface doesn't map to controller/service/repository layers cleanly.

---

## Technology Stack

### Language & Runtime

**Choice:** Python 3.11+ (3.11 as the floor)

**Rationale:** Brief and PRD mandate Python. 3.11 required for modern MCP SDK and pydantic v2 performance. 3.11 floor keeps flexibility — 3.12 works fine but isn't a hard requirement.

**Trade-offs:** Locks out 3.10 users (fine, single user controls environment).

### Package Manager

**Choice:** `uv` (per user decision)

**Rationale:** Fast installs, built-in lockfile (`uv.lock`), no separate venv tool needed, single binary, good Windows support. Aligns with NFR-008 (Dependency Pinning) cleanly.

**Trade-offs:** Newer tool; community examples still sometimes assume pip/poetry. Acceptable.

### Data & HTTP

- **`pydantic v2`** — signal/snapshot/journal schemas, JSON Schema generation, validation
- **`httpx`** — HTTP client for MCP server externals (supports sync and async if needed)
- **`tenacity`** — retry/backoff for flaky API calls

### Market Data

**Choice:** `ccxt` (per user preference from brief)

**Rationale:** Abstracts Binance behind a standard exchange interface; swapping in Bybit/Coinbase later becomes trivial. User explicitly called this out as a risk mitigation.

**Trade-offs:** ccxt occasionally lags behind native SDKs on new endpoints. Acceptable for free-tier public data.

### Technical Analysis

**Choice:** `pandas-ta` (per user decision)

**Rationale:** Pure Python, no C-extension install pain on Windows. Comprehensive indicator coverage. Runs on pandas DataFrames (natural fit with ccxt OHLCV output).

**Trade-offs:** ~10× slower than TA-Lib at computing indicators. Irrelevant given the 30-min run budget.

### LLM / MCP

- **Official `mcp` Python SDK (Anthropic)** — for MCP server implementation
- **Transport:** stdio (default for local MCP; Claude Code spawns servers as subprocesses)
- **LLM:** Claude (via Claude Code) — not invoked directly from Python; the analyst skill is driven by Claude Code itself

### Dashboard

- **`streamlit`** — main framework (user choice)
- **`plotly`** — charting (rich interactivity, good Streamlit integration)
- **`pandas`** — data manipulation for dashboard queries

### Quality & Testing

- **`pytest`** + **`pytest-asyncio`** — unit + integration tests
- **`ruff`** — lint + format (replaces black/isort/flake8)
- **`mypy`** — static type checking on core modules
- **`pytest-cov`** — coverage reporting

### Third-Party Services (External APIs)

| Service | Purpose | Auth | Rate Limit |
|---|---|---|---|
| Binance public API | TA, derivs, market data (via ccxt) | None (public endpoints) | Weight-based, generous for public |
| Santiment free tier | On-chain metrics | API key (env var) | Low daily quota, per-endpoint |
| CoinGecko | Market cap ranking for watchlist | None (free tier) | ~30 calls/min |
| Reddit | Social sentiment | OAuth2 app creds (env vars) | 60 calls/min authenticated |
| Crypto RSS feeds | News | None | N/A — cache locally |

### Development & Deployment

- **Version control:** Git (local + optional GitHub remote)
- **CI/CD:** **None in v1.** Personal project, runs on one machine. Future: GitHub Actions for tests on push if the repo goes public.
- **Packaging:** uv + pyproject.toml; runs via `uv run` or activated venv
- **Deployment:** N/A — runs locally on user's Windows PC

---

## System Components

### Component 1: TA/Price MCP Server (`caimts.mcp_servers.ta`)

**Purpose:** Expose Binance price + indicator data as MCP tools.

**Responsibilities:**
- Fetch OHLCV data from Binance via ccxt
- Compute TA indicators via pandas-ta on-the-fly
- Respect Binance public-API rate limits (token-bucket)
- Cache responses within a single run (TTL ~60s)

**MCP Tools Exposed:**
- `get_ohlcv(symbol, timeframe, limit)` — returns pandas DataFrame serialized to JSON
- `get_indicators(symbol, timeframe, indicators[])` — returns computed TA values
- `get_market_summary(symbol)` — spot price, 24h change, volume
- `get_orderbook_depth(symbol, depth)` — current orderbook snapshot

**Dependencies:** `ccxt`, `pandas-ta`, `pydantic` (for tool input/output models), `caimts.common.rate_limit`

**FRs Addressed:** FR-001

---

### Component 2: On-Chain MCP Server (`caimts.mcp_servers.onchain`)

**Purpose:** Expose on-chain metrics from free-tier Santiment + fallback sources as MCP tools.

**Responsibilities:**
- Query Santiment free-tier API
- Fall back to free alternatives where Santiment has no coverage (e.g., public Glassnode free endpoints)
- Return `null` + structured reason when a metric is unavailable for an asset (not an error)
- Data-source abstraction via `OnChainProvider` interface — paid providers can be added later without changing tool signatures

**MCP Tools Exposed:**
- `get_exchange_flows(symbol, window)`
- `get_whale_activity(symbol, threshold)`
- `get_network_metrics(symbol)`

**Dependencies:** `httpx`, `pydantic`, `caimts.common.rate_limit`, `SANTIMENT_API_KEY` env var

**FRs Addressed:** FR-002

---

### Component 3: Derivatives MCP Server (`caimts.mcp_servers.derivs`)

**Purpose:** Expose Binance Futures derivatives data as MCP tools.

**Responsibilities:**
- Fetch funding rates, OI, liquidations, long/short ratios via ccxt (Binance futures endpoints)
- Historical funding rate time series
- Respect Binance Futures rate limits

**MCP Tools Exposed:**
- `get_funding_rate(symbol, history_limit)`
- `get_open_interest(symbol, timeframe)`
- `get_liquidations(symbol, window)`
- `get_long_short_ratio(symbol)`

**Dependencies:** `ccxt`, `pydantic`, `caimts.common.rate_limit`

**FRs Addressed:** FR-003

---

### Component 4: News & Sentiment MCP Server (`caimts.mcp_servers.news`)

**Purpose:** Expose news and social sentiment from free-tier sources as MCP tools.

**Responsibilities:**
- Poll configured RSS feeds for crypto news
- Query Reddit API (r/cryptocurrency, r/bitcoin, per-asset subs where relevant)
- Deduplicate repeated items (content-hash based)
- Respect Reddit rate limits (60/min) and cache RSS aggressively

**MCP Tools Exposed:**
- `get_recent_news(symbol, hours)` — list of {source, timestamp, headline, URL, summary}
- `get_social_sentiment(symbol, window)` — {score: -1..+1, sample_count, sample_posts}
- `get_trending_topics(window)` — market-wide narratives

**Dependencies:** `httpx`, `feedparser` (or equivalent), `pydantic`, Reddit OAuth creds (env vars)

**FRs Addressed:** FR-004

---

### Component 5: Dual-Mode Analyst Skills + Analyst MCP Server (`.claude/skills/caimts-{quick,analyze}/SKILL.md` + `caimts.mcp_servers.analyst`)

**Purpose:** Orchestrate on-demand analysis — two modes (quick + deep) with different cost/depth profiles.

**Note:** Per user decision Q2, the analyst's Python helpers (pre-screen, write_signal, write_snapshot) are exposed as a **5th MCP server** rather than invoked via Bash. This keeps all Claude-driven side effects going through the uniform MCP tool surface.

**Two skill files:**

#### 5a. Cheap-mode skill: `.claude/skills/caimts-quick/SKILL.md` (trigger: `/caimts-quick`)

**Flow:**
- Load watchlist
- Call `analyst.prescreen_rank(watchlist, top_n=all)` → full ranked list with scores
- Call `ta.get_market_summary` + `ta.get_indicators` for each asset (basic RSI, trend, momentum)
- Top-N enrichment within budget:
  - Funding-rate flip check via `derivs.get_funding_rate` on top-5 by prescreen score
  - **MANDATORY on-chain pulse via ALL on-chain providers in the on-chain MCP server** for top-3 by prescreen score: CoinMetrics `onchain.get_network_metrics` AND DeFiLlama `onchain.get_chain_tvl` + `onchain.get_dex_volume` + `onchain.get_stablecoin_supply`. Per the All-Provider On-Chain Coverage decision (see Decision Log) DeFiLlama is **never** optional — the four on-chain tools collectively answer the "what's happening on this chain today?" question and must all fire when the on-chain enrichment phase runs. Per-tool null-with-reason responses are normal data-gap signals (e.g., `tier_unavailable`, `not_a_defi_chain`) and do not justify omitting the tool from the orchestration.
- Claude produces a useful natural-language market briefing covering: overall posture, assets worth watching, anomalies (funding flips, flow spikes, TVL trends, DEX-volume shifts, stablecoin flows)
- Write lightweight snapshot via `analyst.write_snapshot(mode="quick", ...)` — which sub-panels are populated depends on what the skill fetched; `per_asset[symbol].onchain` (when not null) MUST be a tool-keyed merged dict containing `network_metrics`, `chain_tvl`, `dex_volume`, `stablecoin_supply` sub-keys (each with a paired `<tool>_reason`)
- No signals emitted, no journal writes

**Token budget:** ≤ 10% of Max 5x session (NFR-005). The larger-than-minimum budget is intentional — cheap mode is the daily driver and should produce a genuinely useful briefing, not just a bare-minimum heatmap.

#### 5b. Deep-mode skill: `.claude/skills/caimts-analyze/SKILL.md` (trigger: `/caimts-analyze`)

**Flow:**
- Load watchlist
- Call `analyst.prescreen_rank(watchlist, top_n=12)` → top 12 candidates
- For each candidate: parallel MCP calls — `ta.get_indicators`, **all on-chain providers (CoinMetrics + Alchemy + DeFiLlama — see All-Provider On-Chain Coverage decision)** including `onchain.get_network_metrics` + `onchain.get_exchange_flows` + `onchain.get_whale_activity` + `onchain.get_chain_tvl` + `onchain.get_dex_volume` + `onchain.get_stablecoin_supply`, `derivs.*`, `news.get_recent_news` + `news.get_social_sentiment`
- Claude reasons across all 4 sources per candidate, emits signals (confidence ≥ 0.70, both long and short with `execution_venue` tag)
- Validate signals → `analyst.write_signal` → `analyst.write_snapshot(mode="deep", ...)`
- Render in chat with progress logs (NFR-001)

**Token budget:** ≤ 40% of Max 5x session (NFR-005). The headroom (vs a tighter 30%) is spent on richer per-candidate context (deeper history, all 3 timeframes with full indicator sets, more news items, more on-chain detail) and longer synthesis chains of thought — not on scanning more candidates. Top-N stays at 12 by default.

#### 5c. Analyst MCP Server (`caimts.mcp_servers.analyst`)

Exposes analyst-side helper tools callable from both skills:

| Tool | Signature | Used by |
|---|---|---|
| `prescreen_rank` | `(watchlist, top_n) → list[{symbol, score, reason}]` | both modes |
| `write_signal` | `(signal_dict) → {signal_id}` | deep only |
| `write_snapshot` | `(snapshot_dict) → {path}` | both modes |
| `validate_signal` | `(signal_dict) → {ok, errors}` | deep only (called before write_signal) |
| `get_watchlist` | `() → {symbols, version, updated_at}` | both modes |

**Dependencies:** All other MCP servers (indirectly via skill orchestration), `caimts.common.models`, `caimts.journal`, `caimts.snapshots`

**FRs Addressed:** FR-005, FR-006, FR-007, FR-009, FR-010, FR-018

---

### Component 6: Journal Module (`caimts.journal`)

**Purpose:** Durable, append-only signal log with in-place outcome updates.

**Responsibilities:**
- `writer.append_signal(signal: Signal)` — atomic append to `docs/journal/signals.jsonl` (flush + fsync)
- `writer.update_outcome(signal_id, outcome)` — in-place edit of the matching line (read → replace → atomic rename)
- `reader.iter_signals()` — stream all signals
- `reader.find_by_id(signal_id)` — fetch a specific signal
- `reader.window(n_last | since_date | symbol_filter)` — filtered views

**Storage Format:** JSONL — one signal per line, schema per `docs/schemas/signal.schema.json`.

**Audit Trail:** In-place edits rely on git commit history (journal directory is committed). No separate audit file.

**Dependencies:** `caimts.common.models`, stdlib

**FRs Addressed:** FR-011, FR-013 (partial — provides the storage; outcome capture UI is in the skill)

---

### Component 7: Snapshot Module (`caimts.snapshots`)

**Purpose:** Durable, per-run market-state archive.

**Responsibilities:**
- `writer.write_snapshot(snapshot: Snapshot)` — atomic write to `docs/snapshots/{timestamp}.json` (temp + rename)
- `reader.list_snapshots(limit, since, symbol_filter)` — list available snapshots
- `reader.load(path)` — load snapshot by path
- `reader.load_latest()` — convenience
- Schema versioning — each snapshot includes `schema_version` field

**Storage Format:** JSON — self-describing, human-readable, parseable anywhere. Per decision D5.

**Dependencies:** `caimts.common.models`, stdlib

**FRs Addressed:** FR-012

---

### Component 8: Outcome Capture (`caimts.outcomes`)

**Purpose:** Record trade outcomes back to the journal. Designed with a seam for future automation (per decision D2).

**Interface:**
```python
class OutcomeChecker(Protocol):
    def check(self, signal: Signal) -> OutcomeResult | None:
        """Returns outcome if resolvable, None if still open."""
```

**MVP Implementation (`ManualOutcomeChecker`):** Prompts user for outcome via the `/caimts-close-signal` skill. Never auto-resolves.

**Future Implementation (out of v1 scope but architecture-ready):** `ScheduledPriceOutcomeChecker` would query Binance for current/historical price and auto-detect TP/SL hits. Drop-in replacement for the MVP checker.

**Consumer:** The `/caimts-close-signal` skill invokes the active checker, writes the resulting outcome via `journal.writer.update_outcome`.

**Dependencies:** `caimts.journal`, `caimts.common.models`

**FRs Addressed:** FR-013 (outcome capture UI + seam)

---

### Component 9: Journal Review Skill (`.claude/skills/caimts-journal-review/SKILL.md`)

**Purpose:** In-chat pattern analysis over the signal journal.

**Responsibilities (skill file):**
- Accept optional scope (e.g., "last 20", "last 30 days", "BTC only")
- Read journal via `caimts.journal.reader`
- Compute per-symbol, per-confidence-bucket win rates
- Analyze reasoning patterns in winners vs losers using Claude's natural-language analysis
- Output to chat; optionally append to `docs/journal/review-{date}.md`

**Dependencies:** `caimts.journal`, `caimts.validation` (for tiered-gate status)

**FRs Addressed:** FR-015

---

### Component 10: Validation Module (`caimts.validation`)

**Purpose:** Compute forward-test gate status and rolling win-rate monitor from the journal.

**Responsibilities:**
- `gates.compute_status(journal) -> GateStatus` — returns stage (below_soft / soft_gate_hit / full_gate_hit), win rates at each tier, recommended position size
- `gates.rolling_win_rate(journal, window=50) -> float | None` — None if fewer than window closed signals exist
- `gates.warning_if_below_threshold(rolling_rate) -> Warning | None` — fires at <52%

**Design:** Pure functions over a journal reader. No state. Computed on-demand.

**Dependencies:** `caimts.journal.reader`

**FRs Addressed:** FR-016, FR-017

---

### Component 11: Streamlit Review Dashboard (`caimts.dashboard`)

**Purpose:** Interactive visual review over the durable data layer.

**Responsibilities:**
- Entry point: `caimts/dashboard/app.py`, launched via `streamlit run src/caimts/dashboard/app.py` or slash command
- Reads snapshot + journal files via standard readers — no special backend
- Multi-page Streamlit app:
  - **Latest scan** (heatmap, per-asset drill-down)
  - **Asset deep-dive** (select any symbol, see all dimensions)
  - **Scan history** (browse past scans)
  - **Cross-run compare** (load 2+ snapshots side-by-side)
  - **Journal view** (signals with outcomes, filterable)
  - **Gate status** (current tier, win rates, warnings)
- Uses Plotly for all charts
- Supports ad-hoc queries: user can re-fetch fresh prices via the ccxt client or recompute indicators on the fly

**Lifecycle:** Launched manually. Killed with Ctrl+C. No auto-start, no auto-shutdown.

**Dependencies:** `streamlit`, `plotly`, `pandas`, `caimts.journal.reader`, `caimts.snapshots.reader`, `ccxt` (for live re-fetch)

**FRs Addressed:** FR-014

---

### Component 12: Common / Shared (`caimts.common`)

**Purpose:** Cross-cutting utilities shared by all other components.

**Contents:**
- `models.py` — pydantic models: `Signal`, `Snapshot`, `WatchlistItem`, `SignalOutcome`, `GateStatus`. Single source of truth for schemas.
- `config.py` — loaders for `config/watchlist.yaml` and `config/analyst.yaml`; env var loading
- `rate_limit.py` — shared token-bucket rate limiter
- `progress.py` — structured progress logging for NFR-001 observability
- `atomic_io.py` — atomic file-write helpers (temp + rename + fsync)

**Dependencies:** `pydantic`, `pyyaml`, stdlib

---

## Data Architecture

### Data Model

All data is **file-based, JSON-serializable, versioned**. No database.

#### Entity: Signal

Represents a single trade signal emitted by the analyst.

| Field | Type | Description |
|---|---|---|
| `schema_version` | string | "1.0" |
| `signal_id` | string | UUID v4 |
| `timestamp` | ISO datetime | When generated |
| `symbol` | string | e.g. "BTC/USDT" |
| `direction` | enum | "long" or "short" |
| `execution_venue` | enum | "spot" or "futures-required" |
| `timeframe` | string | "4h", "1d", etc. |
| `entry_zone` | {low, high} | Price range for entry |
| `stop_loss` | float | Price |
| `take_profit_targets` | list[float] | Ordered TP levels |
| `confidence` | float | 0.0–1.0 (default threshold 0.70) |
| `reasoning_by_source` | dict | keyed by "ta", "onchain", "derivs", "news" |
| `synthesis` | string | Multi-source conclusion |
| `data_sources_used` | list[string] | Sources that contributed |
| `data_gaps` | list[string] | Sources unavailable for this asset |
| `status` | enum | "open" / "closed" / "cancelled" |
| `outcome` | enum\|null | "win" / "loss" / "timeout" / "manual-close" / null |
| `outcome_pnl_pct` | float\|null | Realized PnL % |
| `outcome_notes` | string\|null | Post-mortem notes |
| `outcome_timestamp` | ISO datetime\|null | When closed |

#### Entity: Snapshot

Represents the full market state captured at a single scan.

| Field | Type | Description |
|---|---|---|
| `schema_version` | string | "1.0" |
| `scan_id` | string | UUID v4 |
| `mode` | enum | "quick" or "deep" (per FR-018) |
| `timestamp` | ISO datetime | When scan started |
| `duration_seconds` | float | How long the scan took |
| `watchlist` | list[string] | Symbols scanned |
| `watchlist_version` | string | Hash/version of the watchlist config used |
| `prescreen_scores` | dict[symbol, float] | Pre-screen rank for each |
| `candidates` | list[string] | Top-N sent to full analysis (empty list in quick mode — quick mode doesn't do full analysis) |
| `per_asset` | dict[symbol, AssetSnapshot] | Per-asset data payload (quick mode populates TA only; onchain/derivatives/news_sentiment are null) |
| `signals_generated` | list[string] | IDs of signals emitted (empty in quick mode) |
| `run_metadata` | dict | MCP server versions, Python version, token spend estimate (% of Max 5x session), rate-limit events |
| `market_pulse_summary` | string \| null | Natural-language market summary (quick mode only, null in deep mode) |

#### Entity: AssetSnapshot (nested)

Captured per asset in a snapshot.

| Field | Type | Notes |
|---|---|---|
| `ta` | dict | OHLCV + indicators across timeframes **{4h, 1d, 1w}** (per user decision Q4 — swing-trade core + macro context; quick mode populates RSI + trend only to save tokens) |
| `onchain` | dict\|null | Exchange flows, whale activity, network metrics (null if unavailable or if mode=quick) |
| `derivatives` | dict\|null | Funding rate, OI, liquidations, L/S ratio (null for spot-only assets or if mode=quick) |
| `news_sentiment` | dict\|null | Recent news items + sentiment score (null if mode=quick) |

### Database Design

**Chosen approach:** **File-based, no database.** Rationale:

- Single user, single machine → no concurrency needs
- Append-only journal fits JSONL naturally
- Snapshots are write-once-read-many — filesystem is a perfect match
- NFR-003 (data/viewer separation) is cleaner with plain files than with an embedded DB
- Git handles versioning (audit trail per D1)

**If the project grew** (e.g., multi-user, many years of history, complex cross-run queries), SQLite would be the natural next step. Not in v1 scope.

### Data Flow

**Write path (deep-mode scan):**

```
/caimts-analyze
  → analyst.prescreen_rank(watchlist, top_n=12)
  → [parallel] ta/onchain/derivs/news MCPs fetch data per candidate
  → assemble AssetSnapshot per candidate (mode="deep")
  → Claude reasons across sources, emits Signal objects
  → analyst.validate_signal (pydantic model)
  → analyst.write_signal (journal append, fsync) [per signal]
  → analyst.write_snapshot (atomic rename)
  → render signals in chat with progress logs
```

**Write path (cheap-mode scan, per FR-018):**

```
/caimts-quick
  → analyst.prescreen_rank(watchlist, top_n=all)
  → [parallel] ta.get_market_summary + ta.get_indicators per asset (RSI + trend + momentum)
  → [optional, top ~5–10] derivs.get_funding_rate OR onchain.get_exchange_flows
      (skill author's mix, within ≤10% session budget)
  → Claude produces useful market-pulse briefing (NL)
  → analyst.write_snapshot(mode="quick", summary=..., sub-panels populated per what was fetched)
  → render briefing in chat
  → NO journal writes, NO signals
```

**Read path (later, during review):**

```
Streamlit dashboard
  → snapshots.reader.list_snapshots / load
  → journal.reader.iter_signals / window
  → render Plotly charts
  → (optional) ccxt live re-fetch for fresh-price overlays
```

**Outcome-capture path:**

```
/caimts-close-signal SIG-{id}
  → OutcomeChecker.check (manual in MVP; future: scheduled)
  → journal.writer.update_outcome (in-place edit + fsync + git commit)
```

**Forward-test / monitoring path (on-demand):**

```
/caimts-journal-review  OR  Streamlit "Gate Status" page
  → journal.reader.iter_signals
  → validation.gates.compute_status
  → render
```

---

## API Design

**CAIMTS has no HTTP API.** It exposes two "interfaces" to the user:

### 1. Claude Code Skills (User-Facing Slash Commands)

Stored at `.claude/skills/{name}/SKILL.md`. Each skill is a markdown file telling Claude how to execute a user-facing command.

| Skill | Trigger | Purpose |
|---|---|---|
| `caimts-quick` | `/caimts-quick` or natural language ("quick market pulse") | **Cheap mode** — pre-screen + TA + optional light derivs/on-chain sampling + useful NL briefing. No signals emitted. ≤10% session budget. |
| `caimts-analyze` | `/caimts-analyze` or natural language ("deep analysis") | **Deep mode** — full multi-source reasoning, emits signals. ≤40% session budget. |
| `caimts-close-signal` | `/caimts-close-signal SIG-{id}` | Record outcome for a closed trade |
| `caimts-journal-review` | `/caimts-journal-review [window]` | Analyze journal patterns |
| `caimts-launch-dashboard` | `/caimts-dashboard` | Convenience wrapper that runs `uv run streamlit run ...` |

### 2. MCP Tool Surface (Invoked by Claude during skill execution)

Registered in `.mcp.json` at the project root. Claude Code launches each server as a stdio subprocess when needed.

| Server | Tool | Signature |
|---|---|---|
| **ta** | `get_ohlcv` | `(symbol, timeframe, limit) → DataFrame` |
| **ta** | `get_indicators` | `(symbol, timeframe, indicators[]) → dict` |
| **ta** | `get_market_summary` | `(symbol) → dict` |
| **ta** | `get_orderbook_depth` | `(symbol, depth) → dict` |
| **onchain** | `get_exchange_flows` | `(symbol, window) → dict \| null` |
| **onchain** | `get_whale_activity` | `(symbol, threshold) → dict \| null` |
| **onchain** | `get_network_metrics` | `(symbol) → dict \| null` |
| **derivs** | `get_funding_rate` | `(symbol, history_limit) → dict` |
| **derivs** | `get_open_interest` | `(symbol, timeframe) → dict` |
| **derivs** | `get_liquidations` | `(symbol, window) → dict` |
| **derivs** | `get_long_short_ratio` | `(symbol) → dict` |
| **news** | `get_recent_news` | `(symbol, hours) → list[dict]` |
| **news** | `get_social_sentiment` | `(symbol, window) → dict` |
| **news** | `get_trending_topics` | `(window) → list[dict]` |
| **analyst** | `prescreen_rank` | `(watchlist, top_n) → list[{symbol, score, reason}]` |
| **analyst** | `write_signal` | `(signal_dict) → {signal_id}` |
| **analyst** | `write_snapshot` | `(snapshot_dict) → {path}` |
| **analyst** | `validate_signal` | `(signal_dict) → {ok, errors}` |
| **analyst** | `get_watchlist` | `() → {symbols, version, updated_at}` |

**Design:** 5 MCP servers total (ta, onchain, derivs, news, analyst) — the analyst server exposes internal helpers as MCP tools so all Claude-driven side effects go through one uniform interface (per Q2 decision).

### Authentication & Authorization

**N/A.** Single-user local system. The only "secrets" are API keys for external services (Santiment, Reddit). These are loaded from environment variables per NFR-004; never hit any public interface.

---

## Non-Functional Requirements Coverage

### NFR-001: Analysis Run Performance

**Requirement:** p95 < 30 min; hard ceiling < 60 min; progress observable

**Architecture Solution:**
- Two-pass pre-screen (deterministic Python) narrows to 12 candidates before any LLM call
- MCP calls parallelized across servers where asset set overlaps
- Structured progress logging via `caimts.common.progress` — each major phase (pre-screen, per-MCP-server, per-candidate analysis, artifact write) emits a progress line

**Implementation Notes:** Use a simple progress callback protocol; skill file tells Claude to emit "Phase X/Y: {asset}" as it works. No need for formal progress bars — plain text is sufficient.

**Validation:** Track `duration_seconds` in each snapshot; review p95 after 20+ runs.

---

### NFR-002: Artifact Durability

**Requirement:** Journal + snapshot must be written durably before chat response; abort on write failure

**Architecture Solution:**
- `caimts.common.atomic_io` provides `atomic_write_json()` helper: write to `*.tmp` → fsync → rename
- Journal appends use `open(..., "a")` + `flush()` + `os.fsync(fd)`
- Analyst skill's flow: write artifacts → verify → render in chat. If writes fail, skill reports error and does NOT display signals

**Validation:** Unit tests for atomic write helpers; integration test that kills the process mid-write and verifies no partial files.

---

### NFR-003: Data/Viewer Separation

**Requirement:** Schemas must be viewer-agnostic; data survives viewer rot

**Architecture Solution:**
- All data is JSON or JSONL, human-readable, parseable without CAIMTS code
- Pydantic models generate JSON Schema files, committed at `docs/schemas/*.schema.json`
- Streamlit dashboard reads through the same `reader` modules that any future viewer would use
- No schema field requires Streamlit-specific knowledge

**Validation:** Manually inspect a snapshot and journal entry — are they self-explanatory? JSON Schema files are committed and referenced.

---

### NFR-004: API Key & Secret Handling

**Requirement:** Secrets from env only; never logged; never in artifacts

**Architecture Solution:**
- `.env` file (gitignored), `.env.example` committed
- `caimts.common.config` loads via `os.environ`
- Pydantic models' `Signal` and `Snapshot` schemas have no fields that could leak secrets
- MCP servers' error responses are structured (reason codes) — never raw exception strings that might contain secret-bearing URLs

**Validation:** Grep journal/snapshot output for common key patterns before committing (`SANTIMENT`, `REDDIT_SECRET`, etc.). `.gitignore` covers `.env`.

---

### NFR-005: LLM Token Budget (Claude Max Session)

**Requirement:** Deep-mode scan ≤ 40% of Max 5x session token budget; cheap-mode scan ≤ 10%; warn at 1.5× (60% for deep, 15% for cheap)

**Architecture Solution:**
- **Dual-mode design (FR-018)** — cheap mode is the default daily tool, deep mode reserved for when it's warranted
- **Two-pass pre-screen** in deep mode (deterministic Python) ensures LLM analysis runs on ≤12 candidates (configurable)
- `run_metadata.token_spend_estimate_pct` captured in each snapshot (% of Max 5x 5-hour session)
- Skill file emits warning if deep-mode estimate exceeds 60% of session budget (1.5× target)

**Implementation Notes:**
- Token spend tracking is estimate-based (Claude Code doesn't always surface exact cost per call). Use approximate per-call accounting — input tokens counted from skill prompt + tool response sizes, output tokens estimated from response length.
- Max 5x budget itself is approximate (~200–400 messages / ~500K–1M input tokens per 5-hour window based on Anthropic docs at time of writing). Use a conservative estimate of 600K input tokens as the session denominator unless Anthropic publishes a firmer number.

**Validation:** Review `token_spend_estimate_pct` across first 10 deep-mode runs; tune pre-screen top-N or timeframe set if consistently over budget.

---

### NFR-006: Platform & Runtime

**Requirement:** Windows 10/11, Python 3.11+, portable

**Architecture Solution:**
- `pathlib.Path` everywhere (no raw slashes)
- `open(..., encoding="utf-8")` explicit on all file I/O
- `subprocess` calls use `shell=False`, `args` as lists
- All dependencies are pure-Python or have pre-built Windows wheels (`pandas-ta`, `httpx`, `ccxt`, `streamlit`, `plotly` — all check out)

**Validation:** `uv sync` on a fresh Windows install → run tests → run a scan end-to-end.

---

### NFR-007: Zero Idle Footprint

**Requirement:** Nothing runs when user isn't using CAIMTS

**Architecture Solution:**
- MCP servers are stdio-based subprocesses — Claude Code spawns them on demand, terminates them at session end
- Streamlit dashboard launched manually with `streamlit run`; user kills with Ctrl+C
- No cron/systemd/scheduled-task installers
- No caching processes, no watchers, no daemons

**Validation:** After closing Claude Code and killing Streamlit, Task Manager shows no Python processes tagged with CAIMTS.

---

### NFR-008: Dependency Pinning

**Requirement:** Reproducible installs via lockfile

**Architecture Solution:**
- `uv.lock` committed to repo
- `pyproject.toml` declares ranges; lockfile pins exact versions
- Streamlit specifically pinned (per NFR-003 rot-mitigation)
- `uv sync` gives reproducible env

**Validation:** Clean-room install in a fresh directory works.

---

### NFR-009: Rate-Limit Compliance

**Requirement:** Respect external API limits; return structured warnings, not exceptions

**Architecture Solution:**
- `caimts.common.rate_limit.TokenBucket` per external service
- Each MCP server wraps its outbound calls with the bucket
- On limit-hit, tools return `{status: "rate_limited", retry_after: N, data: null}` instead of raising
- Analyst skill handles `status == "rate_limited"` as partial data (per FR-007 data-gap handling)

**Validation:** Unit tests on token-bucket behavior; integration test that intentionally exceeds a mock limit and verifies structured response.

---

### NFR-010: Testability

**Requirement:** Unit tests run offline; integration tests gated

**Architecture Solution:**
- `tests/unit/` — pure-function tests, MCP servers tested against fixtures
- `tests/integration/` — tests with `@pytest.mark.network` — skipped unless `--integration` flag
- `tests/fixtures/` — sample MCP responses (recorded during dev)
- Target coverage ≥ 70% on `caimts.mcp_servers.analyst` (prescreen + validation), `caimts.journal`, `caimts.snapshots`, `caimts.validation`, `caimts.common`

**Validation:** `pytest` runs offline; coverage reported in CI (future) or locally.

---

## Security Architecture

**Applicability:** Minimal — single-user local system with no public interface.

### Authentication / Authorization

N/A. The only "principals" are the user (on their own machine) and Claude Code (running on their behalf). No multi-user, no session management.

### Data Encryption

- **At rest:** Not encrypted. Journal + snapshots are in the user's home directory on their own disk. Adding encryption (e.g., BitLocker) is a user-level decision outside CAIMTS scope.
- **In transit:** All external APIs use HTTPS (enforced by default in `httpx`).

### Secret Management

Per NFR-004. `.env` file, gitignored, loaded at process start. No secrets in artifacts.

### Security Best Practices

- `subprocess(shell=False, args=list)` everywhere (no shell injection risk)
- All external JSON parsed via pydantic (validation before use)
- No user-input SQL (no SQL at all)
- No user-input file paths accepted (watchlist is YAML-validated)

---

## Scalability & Performance

### Scaling Strategy

**Horizontal / vertical scaling: N/A.** Single-user system on one machine.

**Capacity planning considers only:**
- Watchlist size (~30 assets) → sized for user's max reasonable watchlist
- Journal growth (~100 signals/year at 2–3/week) → ~10 years of history in a single JSONL < 10MB
- Snapshot growth (~1 MB per scan × 3 scans/day × 365 days ≈ 1 GB/year) → manageable on modern SSDs

### Performance Optimization

- Pre-screen eliminates ~60% of candidates before LLM touches them
- ccxt response caching (60-second TTL within a run) reduces redundant API calls
- Pandas-ta indicator computation vectorized over candles in one call
- Streamlit uses `@st.cache_data` for snapshot loads and computed aggregates

### Caching Strategy

- **Within-run cache:** MCP servers cache responses for the duration of a single run (invalidated when server exits)
- **Streamlit cache:** `@st.cache_data(ttl=60)` on snapshot loads
- **No cross-run cache:** Data is fresh on every scan; staleness would invalidate signals

### Load Balancing

N/A.

---

## Reliability & Availability

### High Availability Design

N/A. Single-user system. "Availability" = "the user's PC is on."

### Disaster Recovery

- Journal + snapshot files are in the project git repo → committed regularly
- Recommend: weekly push to a private GitHub remote as off-site backup (user-level, outside CAIMTS scope)
- No RPO/RTO targets — personal project

### Backup Strategy

- Git is the primary backup mechanism
- **Private GitHub remote** (per Q9) is the off-site backup target — setup documented in README
- Weekly `git push` recommended (not automated by CAIMTS — user's git workflow per Q8)
- `.gitignore` excludes `.env` but includes `docs/journal/` and `docs/snapshots/`

### Monitoring & Alerting

- **In-run monitoring:** Structured progress logs (NFR-001)
- **Post-run monitoring:** `run_metadata` in each snapshot captures rate-limit events, API errors, token spend
- **Alerting:** Warnings surface in chat — rolling win rate < 52% (FR-017), token spend > budget (NFR-005)
- No external monitoring tools (Datadog, Sentry) — single-user, local

---

## Integration Architecture

### External Integrations

All handled by the MCP servers — see Component 1–4.

### Internal Integrations

Via the durable data contract (journal + snapshot files). No internal RPC or messaging.

### Message / Event Architecture

N/A. Everything is on-demand, synchronous within a run.

---

## Development Architecture

### Code Organization

**Monorepo layout:**

```
CAIMTS---Crypto-AI-MCP-Trading-System/
├── .claude/
│   ├── settings.json                # Claude Code project settings
│   └── skills/
│       ├── caimts-quick/SKILL.md         # cheap mode (FR-018)
│       ├── caimts-analyze/SKILL.md       # deep mode (FR-006, FR-018)
│       ├── caimts-close-signal/SKILL.md
│       ├── caimts-journal-review/SKILL.md
│       └── caimts-launch-dashboard/SKILL.md
├── .mcp.json                        # Project-level MCP server registrations (per Q3)
├── bmad/                            # BMAD workflow state
│   ├── config.yaml
│   └── agent-overrides/
├── config/
│   ├── watchlist.yaml
│   ├── analyst.yaml
│   └── .env.example
├── docs/
│   ├── product-brief-caimts-*.md
│   ├── prd-caimts-*.md
│   ├── architecture-caimts-*.md
│   ├── bmm-workflow-status.yaml
│   ├── journal/
│   │   └── signals.jsonl
│   ├── snapshots/
│   │   └── {timestamp}.json
│   ├── schemas/
│   │   ├── signal.schema.json
│   │   └── snapshot.schema.json
│   └── stories/                     # Phase 4 outputs
├── src/
│   └── caimts/
│       ├── __init__.py
│       ├── common/
│       │   ├── models.py            # pydantic schemas
│       │   ├── config.py
│       │   ├── rate_limit.py
│       │   ├── progress.py
│       │   └── atomic_io.py
│       ├── mcp_servers/
│       │   ├── ta/
│       │   │   └── server.py
│       │   ├── onchain/
│       │   │   └── server.py
│       │   ├── derivs/
│       │   │   └── server.py
│       │   ├── news/
│       │   │   └── server.py
│       │   └── analyst/                  # 5th MCP server (per Q2)
│       │       ├── server.py             # exposes prescreen_rank, write_signal, write_snapshot, etc.
│       │       ├── prescreen.py
│       │       └── validation.py
│       ├── journal/
│       │   ├── writer.py
│       │   └── reader.py
│       ├── snapshots/
│       │   ├── writer.py
│       │   └── reader.py
│       ├── outcomes/
│       │   ├── base.py              # OutcomeChecker protocol
│       │   └── manual.py            # MVP impl
│       ├── validation/
│       │   └── gates.py
│       └── dashboard/
│           ├── app.py               # streamlit entry point
│           └── views/
│               ├── heatmap.py
│               ├── asset_view.py
│               ├── cross_run.py
│               ├── journal_view.py
│               └── gate_status.py
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── pyproject.toml
├── uv.lock
├── README.md
├── CLAUDE.md
└── .gitignore
```

### Module Structure

- **Single Python package:** `caimts` (under `src/` layout per modern Python conventions)
- **Submodules:** one per domain concern (MCP servers, analyst, journal, snapshots, outcomes, validation, dashboard, common)
- **No circular deps:** `common` has no internal deps; everything depends on `common`; `dashboard` depends on readers only; `analyst` depends on writers + readers + prescreen
- **MCP servers are independent entry points:** each has its own `server.py` with a `main()` that runs the MCP stdio loop

### Testing Strategy

- **Unit tests** (`tests/unit/`):
  - `test_models.py` — pydantic schema validation
  - `test_prescreen.py` — pre-screen ranking logic
  - `test_journal.py` — append + update-outcome + read
  - `test_snapshots.py` — atomic write + load
  - `test_gates.py` — gate computation from fixture journals
  - `test_rate_limit.py` — token bucket
  - `test_atomic_io.py` — atomic write correctness
- **Integration tests** (`tests/integration/`, marked `@pytest.mark.network`):
  - Each MCP server hits its real API with minimal queries
  - End-to-end: mock analyst run against a seeded watchlist (could use recorded fixtures)
- **Coverage target:** 70% on core (`analyst`, `journal`, `snapshots`, `validation`, `common`)
- **Not covered:** Streamlit views (manual testing), skill markdown files (tested via end-to-end)

### CI/CD Pipeline

**v1:** Manual — run `uv run pytest` before committing, `uv sync` to keep lockfile fresh.

**v2 (future):** GitHub Actions on push:
- `uv sync`
- `ruff check`
- `mypy src/`
- `pytest tests/unit` (no network)
- Integration tests only on explicit flag or nightly

---

## Deployment Architecture

### Environments

- **Dev = Prod.** Personal project, one environment, user's Windows PC.
- Future: if GitHub Actions added, CI runs headless on Linux for broader platform coverage.

### Deployment Strategy

**Install:**
```powershell
git clone <repo> caimts
cd caimts
uv sync                                           # installs deps, creates .venv
Copy-Item config/.env.example config/.env         # fill in API keys
```

**Set up private GitHub backup (per Q9):**
```powershell
gh repo create caimts --private --source=. --remote=origin --push
# OR manually: create private repo on github.com, then:
#   git remote add origin git@github.com:<user>/caimts.git
#   git push -u origin main
```

The README will document this and recommend a weekly `git push` workflow. No automated push — user's git discipline determines backup cadence (per Q8 decision to keep journaling commits manual).

**Run analysis:**
- Open Claude Code in the CAIMTS directory
- Invoke `/caimts-quick` (daily pulse) or `/caimts-analyze` (deep scan)
- Wait for output in chat

**Run dashboard:**
```powershell
uv run streamlit run src/caimts/dashboard/app.py
# OR via the skill: /caimts-dashboard
```

**Update:** `git pull`, `uv sync`.

### Infrastructure as Code

N/A. No infrastructure. The only "deployment artifacts" are the repo contents and `.env`.

---

## Requirements Traceability

### Functional Requirements Coverage

| FR ID | FR Name | Component(s) | Notes |
|---|---|---|---|
| FR-001 | TA/Price MCP Server | Component 1 (ta MCP) | ccxt-backed |
| FR-002 | On-Chain MCP Server | Component 2 (onchain MCP) | Santiment + fallbacks |
| FR-003 | Derivatives MCP Server | Component 3 (derivs MCP) | Binance futures via ccxt |
| FR-004 | News & Sentiment MCP Server | Component 4 (news MCP) | RSS + Reddit |
| FR-005 | Watchlist Configuration | Component 12 (common.config) | YAML file, re-read per run |
| FR-006 | Analyst Skill (Orchestrator) | Component 5 (analyst skill + module) | Markdown skill + Python helpers |
| FR-007 | Multi-Source Reasoning | Component 5 (analyst skill) | Driven by Claude; skill file defines flow |
| FR-008 | Structured Signal Schema | Component 12 (common.models) | pydantic `Signal` model |
| FR-009 | In-Chat Signal Delivery | Component 5 (analyst skill) | Markdown rendering in Claude Code |
| FR-010 | Two-Pass Pre-Screening | Component 5 (analyst.prescreen) | Deterministic Python |
| FR-011 | Signal Journal | Component 6 (journal) | JSONL, in-place updates |
| FR-012 | Market-Snapshot Archive | Component 7 (snapshots) | JSON per run |
| FR-013 | Outcome Capture | Components 5 + 8 (close-signal skill + outcomes module) | Manual MVP, seam for auto |
| FR-014 | Streamlit Review Dashboard | Component 11 (dashboard) | Multi-page Streamlit + Plotly |
| FR-015 | Journal Review Skill | Component 9 (journal-review skill) | Claude-driven NLP over journal |
| FR-016 | Forward-Test Tracking | Component 10 (validation.gates) | On-demand computation |
| FR-017 | Rolling Win-Rate Monitor | Component 10 (validation.gates) | Warning at <52% |
| FR-018 | Dual-Mode Analysis (Cheap + Deep) | Components 5a + 5b + 5c (two skills + analyst MCP) | Shared pre-screen, distinct flows |

### Non-Functional Requirements Coverage

| NFR ID | NFR Name | Solution | Validation |
|---|---|---|---|
| NFR-001 | Run Performance (30 min) | Pre-screen + parallel MCP + progress logging | Track `duration_seconds` in snapshots |
| NFR-002 | Artifact Durability | `atomic_io` helpers + fsync + abort-on-failure | Unit + integration tests |
| NFR-003 | Data/Viewer Separation | JSON/JSONL + JSON Schema files + reader abstraction | Schema files committed, manually inspected |
| NFR-004 | Secret Handling | `.env` + `os.environ` loading + scrubbed logs | Grep artifacts for key patterns |
| NFR-005 | Claude Max Session Budget (≤40% deep, ≤10% quick) | Dual-mode + two-pass + token % tracking + warning at 1.5× | Review `token_spend_estimate_pct` across runs |
| NFR-006 | Platform (Windows + 3.11+) | `pathlib`, UTF-8 explicit, pure-Python deps | Clean-room install test |
| NFR-007 | Zero Idle Footprint | MCP stdio + manual Streamlit | Task Manager check |
| NFR-008 | Dependency Pinning | `uv.lock` committed | Reproducible install |
| NFR-009 | Rate-Limit Compliance | `TokenBucket` + structured warnings | Unit tests + mock integration |
| NFR-010 | Testability | `pytest` + fixtures + network marker | Coverage reports ≥70% |

---

## Trade-offs & Decision Log

### Decision: Monorepo with single package vs multi-package

**Choice:** Single `caimts` package with submodules.

**Gained:** Simpler imports, one lockfile, one version, one test suite, easy refactoring.

**Lost:** Cannot publish individual MCP servers to PyPI. Not a goal for v1.

### Decision: File-based storage vs SQLite

**Choice:** File-based (JSON + JSONL).

**Gained:** Human-readable, viewer-agnostic (NFR-003), trivial backup (git), zero DB code.

**Lost:** Complex cross-run queries require loading all snapshots. At ~1000 snapshots over 3 years, total archive is ~1 GB — still feasible to load. If journal queries become painful, migrate to SQLite then; not in v1.

### Decision: Official Anthropic MCP SDK over third-party

**Choice:** Anthropic's `mcp` Python SDK.

**Gained:** First-party support, best compatibility with Claude Code, long-term maintenance.

**Lost:** API may still evolve. Acceptable — we'll re-lock when it stabilizes.

### Decision: ccxt over native python-binance

**Choice:** `ccxt` for all exchange data.

**Gained:** Multi-exchange abstraction — swapping Binance for Bybit / Coinbase / Kraken requires no signal-engine changes.

**Lost:** Occasionally lags behind exchange-native SDKs on new endpoints. Acceptable for public TA/derivs data.

### Decision: pandas-ta over TA-Lib

**Choice:** `pandas-ta`.

**Gained:** Zero-pain Windows install, pure-Python portable.

**Lost:** ~10× slower indicator computation. Irrelevant given 30-min run budget.

### Decision: JSON over Parquet for snapshots (per D5)

**Choice:** JSON.

**Gained:** Human-readable, inspectable with any tool, no lib dependency for readers.

**Lost:** Larger files (~2–5× vs Parquet), slower parse for large aggregates. At 1–2 MB per snapshot this is trivial.

### Decision: In-place journal edits with git audit (per D1)

**Choice:** In-place JSONL edit + git commit history as audit trail.

**Gained:** Simple journal format (one file, no joins), free audit trail if user commits regularly.

**Lost:** If user doesn't commit, there's no audit of outcome edits. Mitigation: CLAUDE.md recommends "commit after closing trades."

### Decision: Skill-driven orchestration vs pure-Python orchestrator

**Choice:** Skill markdown + Python helpers.

**Gained:** Leverages Claude's reasoning for the synthesis step (the whole point of the system). Skill file is easy to iterate without code changes.

**Lost:** Some logic (pre-screen, validation) must be factored into helpers callable from the skill. Slight complexity cost.

### Decision: Streamlit instead of static HTML (from brief)

**Choice:** Streamlit launched on-demand.

**Gained:** Rich interactivity, cross-run comparison, Python-backed ad-hoc queries.

**Lost:** Rot risk (library drift). Mitigated by data/viewer separation (NFR-003) — data is safe even if Streamlit breaks years later.

### Decision: Dual-mode analyst (cheap + deep) per Q1

**Choice:** Two analyst skills — `/caimts-quick` (TA + light derivs/on-chain touch, NL briefing, ≤10% session) and `/caimts-analyze` (full multi-source, emits signals, ≤40% session).

**Gained:** Much tighter fit to the user's Claude Max 5x session budget. Daily usage (cheap pulse + occasional deep dive) stays well within headroom. The pre-screen + TA infrastructure needed for cheap mode was already being built for deep mode's first pass, so the marginal dev cost of adding cheap mode is small.

**Lost:** Two skill files to author and maintain instead of one. Slightly more cognitive overhead for the user ("which mode do I want?"). Acceptable: the modes map to distinct use cases (pulse vs analysis), so the decision is usually obvious.

### Decision: Analyst helpers as a 5th MCP server (Q2)

**Choice:** Expose `prescreen_rank`, `write_signal`, `write_snapshot`, `validate_signal`, `get_watchlist` as tools from a dedicated `analyst` MCP server.

**Gained:** All Claude-driven side effects go through one uniform interface (MCP tool calls). Consistency with the rest of the system. Easier to test — the analyst MCP server can be invoked in isolation from both skill files.

**Lost:** One more MCP server to register/launch. Small overhead given MCP stdio is lightweight.

### Decision: All-provider on-chain coverage in analyst skills

**Context:** The on-chain MCP server exposes six tools split across three providers. CoinMetrics community owns `get_network_metrics` (active addresses + tx counts; keyless; majors-only). Alchemy owns `get_exchange_flows` + `get_whale_activity` (EVM CEX-flow + whale-near-CEX; requires `ALCHEMY_API_KEY`; EVM-chains only). DeFiLlama owns `get_chain_tvl` + `get_dex_volume` + `get_stablecoin_supply` (chain-level DeFi macro state; keyless; broad chain coverage including Solana). The three providers answer **complementary** questions — per-asset network activity (CoinMetrics) vs CEX-flow (Alchemy) vs chain-level DeFi macro state (DeFiLlama) — not redundant ones.

**Decision:** Both analyst skills (`/caimts-quick` cheap mode and `/caimts-analyze` deep mode) MUST call **all on-chain tools that apply to the symbol/scope** during their on-chain enrichment phase. Specifically: when an analyst skill runs on-chain enrichment for a top-N symbol, it MUST invoke at minimum `get_network_metrics` (CoinMetrics) AND all three DeFiLlama tools (`get_chain_tvl`, `get_dex_volume`, `get_stablecoin_supply`). Deep mode additionally invokes `get_exchange_flows` and `get_whale_activity` (Alchemy) per the broader 4-source fan-out. The snapshot's `per_asset[symbol].onchain` (when not null) MUST be a tool-keyed merged dict with each tool's data + paired `<tool>_reason` sub-key for null-with-reason cases.

**Rationale:**
- **No silent provider omission.** STORY-010's smoke surfaced this exact failure: cheap mode v1 only called CoinMetrics, missing Solana on-chain coverage entirely (CoinMetrics community tier doesn't include SOL → `tier_unavailable`; the chain has rich DeFiLlama data the skill silently ignored). Mandating all-provider coverage prevents the same omission from recurring in STORY-011a/b or any future analyst skill.
- **Null-with-reason ≠ skip.** A provider returning `null-with-reason` (`tier_unavailable`, `not_a_defi_chain`, `unknown_slug`, `no_coverage`) is a real data-gap signal the analyst should see and reason over — not a justification for the skill to silently omit the tool from its orchestration. The reason payload is itself a signal ("Solana isn't covered by free CoinMetrics; Bitcoin chain has no stablecoin supply data; this asset isn't a DeFi chain").
- **Complementary, not redundant.** CoinMetrics measures per-asset network activity; DeFiLlama measures chain-level DeFi macro state. Both are needed for an honest "what's happening on this chain today?" read. Skipping DeFiLlama because CoinMetrics succeeded would lose the chain-pulse signal entirely.

**Enforcement:**
1. **Architecture §Component 5a + 5b flow descriptions** explicitly enumerate the required tools (above).
2. **Sprint plan ACs** for STORY-010, 011a, 011b list the on-chain tools by name as required.
3. **`tests/unit/test_skills_compliance.py`** grep-asserts that every analyst SKILL.md (`caimts-quick`, `caimts-analyze`) references the required on-chain tool names in its body. Any future skill edit that drops a required reference fails the test.
4. **STORY-010 / STORY-011a-b implementation notes** document this decision and reference the test for downstream story authors.

**Trade-offs:**
- **Per-scan cost grows.** Cheap mode adds 9 MCP calls (3 DeFiLlama tools × top-3 symbols) over the original 4 tool families. Net call count went from 13 → 22 in cheap mode at watchlist=3; payloads remain small chain-level summaries so the token budget stays comfortably under NFR-005's 60K target. Deep mode's larger fan-out absorbs the additional calls without crossing NFR-005's 40% session cap.
- **Skill body verbosity.** Each analyst SKILL.md must enumerate all required tools explicitly rather than abbreviating with `onchain.*`. Worth the cost — explicit tool lists are what STORY-011a's author copies; abbreviation invites omission.
- **Composite-provider fallthrough still applies.** When CoinMetrics returns `null-with-reason` for `get_network_metrics`, the `CompositeOnChainProvider` falls through to Alchemy which (correctly) also returns `null-with-reason`. The composite returns the LAST attempt's reason, not the most informative one. This is a known imperfect-fallthrough behavior worth a follow-up improvement (prefer non-generic reasons), but it does not weaken this decision: the skill still calls the DeFiLlama tools separately and gets their data populated regardless of how the composite handles `get_network_metrics`.

### Decision: Project-level MCP registration (Q3)

**Choice:** `.mcp.json` at the CAIMTS repo root, not user-level `~/.claude/...`.

**Gained:** MCP servers only activate when Claude Code opens the CAIMTS project. No cross-project noise. Servers committed with the repo — same install experience for self-at-future-machine.

**Lost:** Can't use these MCP tools in unrelated Claude Code projects without re-registering. Acceptable given the CAIMTS-specific nature of the tools.

---

## Open Issues & Risks

### Architecture-Level Open Issues

1. **MCP tool signature for bulk operations:** Some MCP tools (e.g., `get_ohlcv`) may be called many times per run (once per candidate × multiple timeframes). Should we add batch variants (`get_ohlcv_batch(symbols[], timeframe)`) to reduce IPC overhead? **Decision:** Start with per-symbol calls; add batch variants if profiling shows MCP IPC is a bottleneck. Unlikely given 30-min budget.

2. **Streamlit state sharing across pages:** Multi-page Streamlit apps don't share state across page navigations by default. For cross-run comparison, user may select a scan on page A and want it remembered on page B. **Decision:** Use `st.session_state` selectively; don't over-engineer; accept that some state resets on navigation.

3. **Journal + snapshot file retention:** No pruning policy in v1. Indefinite growth is fine for years. **Decision:** Punt. Revisit if repo size becomes painful.

### Architecture-Level Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| MCP SDK breaking change before v1 ships | Medium | Medium | Pin SDK version in lockfile; review release notes on every uv sync |
| Binance geo-restriction on user's network | Low–Medium | High | ccxt abstracts exchange — swap to Coinbase/Bybit if hit |
| Santiment free tier quota insufficient | Medium | Medium | On-chain data already optional per FR-002 acceptance criteria (`null` + reason when unavailable) |
| Streamlit library drift over 2+ years | Medium | Low | NFR-003 data/viewer separation; rebuild viewer in whatever's current |
| Snapshot file sizes bloat unexpectedly | Low | Low | Monitor `len(snapshot_json)` per run; migrate to Parquet if files exceed 10 MB |
| Claude's reasoning quality drifts over model versions | Medium | High | Journal captures model version in `run_metadata`; can compare win rates across model eras |

---

## Assumptions & Constraints

### Assumptions

- User's Windows PC has stable internet when CAIMTS runs (no offline fallback)
- uv + pandas-ta + ccxt + streamlit remain maintained and Windows-compatible through at least 2027
- Claude Code's MCP support remains stable and the `.mcp.json` registration format doesn't break
- Binance public API access is not geo-restricted for the user
- Santiment free tier provides enough on-chain coverage for top-30 assets (if not, `null` fallbacks handle gracefully per FR-002)
- Reddit API remains accessible with OAuth2 developer-tier apps at free cost

### Constraints (carried from PRD)

- Python 3.11+, Windows, uv, local-only, signal-only, free-data-only, on-demand-only
- No background processes, no push notifications, no auto-execution
- $2/run LLM budget target

---

## Future Considerations

- **Automated outcome capture:** Implement `ScheduledPriceOutcomeChecker` using scheduled Binance price checks against stored TP/SL levels. Seam is already designed (Component 8).
- **Additional exchanges:** Add Bybit MCP server or extend existing via ccxt abstraction (Coinbase, Kraken). No signal-engine changes needed.
- **Paid data integration:** Replace free-tier on-chain server impl with Glassnode / Nansen / CryptoQuant variants. Same MCP tool surface.
- **Cloud deployment:** If on-demand cadence proves insufficient, move CAIMTS to a Hetzner VPS with a scheduled analyst run. Journal + snapshot artifacts sync back via git.
- **Intraday mode:** Add a `timeframe_mode` config; adjust pre-screen, TA lookback windows, and confidence threshold for shorter horizons.
- **SQLite migration for journal/snapshots:** If file-based queries become slow after 2–3 years of data.

---

## Approval & Sign-off

**Review Status:**
- [ ] Technical Lead (self)
- [ ] Product Owner (self)
- [ ] Security Architect (N/A — single-user local)
- [ ] DevOps Lead (N/A — no infra)

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-04-22 | domtu | Initial architecture |

---

## Next Steps

### Phase 4: Sprint Planning & Implementation

Run `/bmad:sprint-planning` to:
- Break the 5 epics into detailed user stories
- Estimate story complexity
- Plan sprint order (recommended: EPIC-001 → EPIC-002 → EPIC-003 → EPIC-004 → EPIC-005)
- Begin implementation with `/bmad:dev-story`

**Key Implementation Principles:**
1. Follow component boundaries exactly — no cross-module imports except via defined interfaces
2. Write pydantic models first (`caimts.common.models`) — they're the contract
3. Implement NFR solutions as specified (atomic writes, rate-limiting, progress logging)
4. Every FR must have at least one unit or integration test
5. Lockfile (`uv.lock`) committed with every dep change

---

**This document was created using BMAD Method v6 — Phase 3 (Solutioning)**

*To continue: Run `/bmad:workflow-status` to see your progress and next recommended workflow.*

---

## Appendix A: Technology Evaluation Matrix

| Category | Chosen | Runner-Up | Ruled Out | Reason |
|---|---|---|---|---|
| Python version | 3.11+ | 3.12 | 3.10 | MCP SDK + pydantic v2 need 3.11+ |
| Pkg manager | uv | pip + pip-tools | Poetry | User preference; modern + fast |
| Exchange API | ccxt | python-binance | Native per-exchange SDKs | Abstraction mandated by brief |
| TA lib | pandas-ta | TA-Lib | `ta` package | Windows install; comprehensive |
| HTTP | httpx | requests | aiohttp | Modern, sync+async, good error UX |
| Schemas | pydantic v2 | dataclasses + jsonschema | attrs | JSON Schema generation, validation, fast |
| Dashboard | Streamlit | Dash, Panel | static HTML (per change) | User decision |
| Charts | Plotly | Altair, matplotlib | Bokeh | Streamlit integration, interactivity |
| Storage | JSON/JSONL | SQLite | Parquet, TOML | NFR-003, simplicity |
| MCP SDK | `mcp` (Anthropic) | community forks | — | First-party support |
| Test | pytest | unittest | — | Standard, rich plugin ecosystem |
| Lint | ruff | black + isort + flake8 | pylint | All-in-one, fast |
| Types | mypy | pyright | pytype | Mature, editor integration |

---

## Appendix B: Capacity Planning

Assumed cadence: 1 deep scan/day + ~2 cheap scans/day.

| Resource | Estimate | Notes |
|---|---|---|
| Deep snapshot file size | 1–2 MB per scan | JSON with ~12 candidates × 3 timeframes {4h,1d,1w} × 4 data sources |
| Cheap snapshot file size | ~150–200 KB per scan | TA + optional light derivs/on-chain sample |
| Snapshot archive growth | ~700 MB/year | 1 deep × 1.5MB × 365 + 2 cheap × 180KB × 365 |
| Journal file size | ~10 MB after 10 years | JSONL, ~100 signals/year × 2 KB per signal |
| Token per cheap scan | ~50–65K input + ~8–10K output | ≤10% of Max 5x session |
| Token per deep scan | ~200K–260K input + ~35K output | ≤40% of Max 5x session |
| External API calls per deep scan | ~180 | 30 pre-screen + 12 candidates × ~4 sources × 3 tf |
| External API calls per cheap scan | ~40–50 | 30 TA summaries + ~10 light derivs/on-chain calls on top candidates |
| Disk total after 5 years | ~3 GB | Manageable on any modern SSD |

---

## Appendix C: Cost Estimation (Claude Max 5x Plan)

**User is on the Claude Max 5x plan.** This is a fixed-allowance plan (roughly ~500K–1M input tokens per 5-hour session, per Anthropic docs at time of writing). There is no per-token USD billing — the real budget is "how much of my session does a scan eat?"

**Per-run token budget target:**

| Mode | Session % (target) | Absolute estimate* | Notes |
|---|---|---|---|
| Cheap mode (`/caimts-quick`) | ≤ 10% | ~60K input tokens | Pre-screen + TA + optional light derivs/on-chain sampling + NL briefing |
| Deep mode (`/caimts-analyze`) | ≤ 40% | ~240K input tokens | Pre-screen + 12 candidates × 4 sources (richer per-candidate context) + deeper synthesis chains |

*Assuming ~600K-token session budget (conservative estimate).

**Planned cadence:** 1 deep-mode scan per day + occasional cheap-mode pulses.

**Session-budget usage math:**

| Scenario | Session impact |
|---|---|
| 1 deep scan/day | ~40% of one session per day → comfortable |
| 1 deep + 2 cheap per day (typical) | ~60% of one session per day → still room for other work |
| 1 deep + 3 cheap per day | ~70% of one session per day → tight but workable |
| 2 deep scans/day | ~80% of one session per day → only viable if deep is the only Claude Code work that session |
| 3 deep scans/day | ~120% — would exceed one 5-hour session; spreads across two sessions |

**External API costs:** $0. All free tiers.

**Fixed subscriptions:** $0 within CAIMTS (user already pays for Claude Max 5x for other reasons; CAIMTS adds no new subscriptions).

**Conclusion:** The dual-mode design fits the user's planned 1-deep-per-day + 2-cheap-per-day cadence at ~60% of one 5-hour session. Across a full day (~4.8 sessions on Max 5x), CAIMTS occupies ~12% of total daily tokens — leaving ~88% for unrelated Claude Code work. The 40% per-deep-scan target gives Claude meaningful reasoning headspace; the token-spend estimate in each snapshot (`run_metadata.token_spend_estimate_pct`) will make drift visible over time.
