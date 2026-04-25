# System Architecture: CAIMTS Epic 6 — Commercial Distribution (Monetization Addendum)

**Date:** 2026-04-24
**Architect:** domtu
**Version:** 1.0 (Draft)
**Project Type:** api
**Project Level:** 1–2 (Light — 4–6 stories)
**Status:** Draft
**Addendum to:** [architecture-caimts-2026-04-22.md](architecture-caimts-2026-04-22.md) (parent CAIMTS architecture)

---

## Document Overview

This document defines the technical architecture for **Epic 6: Commercial Distribution**, satisfying 6 FRs and 9 NFRs from the [Epic 6 PRD](prd-monetization-2026-04-24.md). Like the parent architecture, this is a **single-operator, local/hybrid Python system** — not a multi-tenant SaaS. Sections on auth, RBAC, load balancing, CDNs, horizontal scaling, DR, and multi-AZ are intentionally truncated or marked N/A.

**Related Documents:**
- Parent Architecture: [architecture-caimts-2026-04-22.md](architecture-caimts-2026-04-22.md)
- Epic 6 PRD: [prd-monetization-2026-04-24.md](prd-monetization-2026-04-24.md)
- Epic 6 Product Brief (v2.1): [product-brief-monetization-2026-04-24.md](product-brief-monetization-2026-04-24.md)

---

## Executive Summary

Epic 6 adds a **new top-level Python subpackage** `caimts.publisher_3commas` as a sibling of the existing `caimts.journal`, `caimts.snapshots`, `caimts.outcomes`, `caimts.validation`, and `caimts.dashboard`. It is a **downstream consumer** of the existing signal journal, not a new MCP server and not a new source of signals. Three supporting components ship alongside: a reconciliation job (`caimts.publisher_3commas.reconcile`), a tax log (`caimts.publisher_3commas.tax_log`), and a static provider-profile site (`docs/profile-page/`) built and deployed via GitHub Pages.

**Core architectural principle (carried from parent):** *the durable JSONL journal is the integration contract.* The publisher reads from it; it never writes back. If Epic 6 breaks or is retired, the parent journal is untouched. If 3Commas is swapped for another platform later (Cornix, Whop, etc.), only the adapter layer changes.

**Deployment model:** **Hybrid zero-cost.** Publisher runs **locally** on the operator's machine (same host as the analyst MCP, same file system as the journal). Reconciliation, profile-page rebuild, and optional snapshot uploads run in **GitHub Actions scheduled workflows** (free for this workload). Alerts route through a free Telegram bot. No paid services anywhere.

**Stack (reusing parent stack):** Python 3.11+, uv, pydantic v2, httpx, pytest, ruff, mypy. New dependencies only where necessary: optional `python-telegram-bot` (alerting); no new build-time dependencies beyond the parent's set.

**Pattern:** Modular Monorepo (unchanged). Epic 6 is one subpackage among several; no architectural-pattern shift.

---

## Architectural Drivers

The Epic 6 NFRs that most heavily shaped the design:

1. **NFR-E6-001 (Spot-only enforcement)** → a config-driven whitelist + derivative-pattern blacklist with a mandatory CI-gate test. Enforcement happens at the **filter step** of the publisher pipeline — earliest possible, before any network call. The publisher cannot be compiled / started with empty lists (runtime assertion).

2. **NFR-E6-002 (Signal-format schema strictness)** → pydantic-v2 models for the outbound 3Commas signal. Validation at the **format step** is strict (no coercion, no partial publish). A schema-validation failure never results in a silent drop — it emits a structured error, logs, and alerts.

3. **NFR-E6-003 (Tax-event logging completeness)** → the income log is **append-only JSONL with atomic write** (reusing `caimts.common.atomic_io`), and a monthly reconciliation job compares platform-reported payouts to the local log.

4. **NFR-E6-004 / -005 (Hộ kinh doanh gate + Validation-gate gate)** → both gates are checked at **publisher startup** before any other I/O. A clear config contract makes it impossible to "accidentally" start in live mode without the prerequisites.

5. **NFR-E6-006 (Zero recurring infrastructure cost)** → hybrid deployment (local + GitHub Actions + GitHub Pages + free Telegram bot). No paid service is permitted; introduction of one in code review is a hard-block.

6. **NFR-E6-007 (Publish-path latency p95 <10s)** → the publisher watches the journal via short polling loop (5s) rather than running only on cron; once a new signal is detected, the filter → format → post path is in-process and synchronous, typically completing in 1–2s.

7. **NFR-E6-009 (No subscriber PII)** → by contract, the publisher never calls any 3Commas endpoint that would return per-subscriber data. The only outbound calls are signal-post and aggregate-stats. Data-flow diagram enforces this.

Drivers intentionally **not** prioritized (single-operator, local system):
- Multi-tenancy, RBAC — N/A.
- Multi-AZ, DR, 99.9%+ availability — N/A. The publisher is a single-user tool; the operator's laptop being off for a day simply means no signals published that day. Copy-trade subscribers tolerate operator downtime better than they tolerate bad signals.
- Horizontal scaling — N/A.

---

## High-Level Architecture

### Pattern

**Modular Monorepo** (unchanged from parent). One Python package `caimts`; Epic 6 adds one subpackage `caimts.publisher_3commas` plus a static site under `docs/profile-page/`.

### Components

```
┌─────────────────────── EXISTING (parent architecture) ──────────────────────┐
│                                                                              │
│   Claude Code  ──invokes──►  Analyst MCP                                     │
│                                   │                                          │
│                                   ▼                                          │
│                          caimts.journal  (JSONL, append-only)                │
│                                   │                                          │
│                                   │ reads (no write-back)                    │
└───────────────────────────────────┼──────────────────────────────────────────┘
                                    │
┌─────────────────────── NEW (Epic 6) ───────────────────────────────────────┐
│                                    │                                         │
│                                    ▼                                         │
│  ┌──── caimts.publisher_3commas ──────────────────────────────────────┐     │
│  │                                                                     │     │
│  │   [start-up gates]                                                  │     │
│  │     ├── hộ kinh doanh gate   (NFR-E6-004)                           │     │
│  │     ├── validation-gate      (NFR-E6-005)                           │     │
│  │     └── spot/deriv lists non-empty (NFR-E6-001)                     │     │
│  │                                                                     │     │
│  │   [watcher]  poll journal every 5s for new signal IDs               │     │
│  │      │                                                              │     │
│  │      ▼                                                              │     │
│  │   [filter]   spot whitelist + conviction threshold + cadence        │     │
│  │      │                                                              │     │
│  │      ▼                                                              │     │
│  │   [format]   pydantic model → 3Commas signal schema                 │     │
│  │      │                                                              │     │
│  │      ▼                                                              │     │
│  │   [adapter]  3Commas HTTP client (httpx + TokenBucket)              │     │
│  │      │                                                              │     │
│  │      ▼                                                              │     │
│  │   [audit log]  publish-events JSONL (success/failure)               │     │
│  │                                                                     │     │
│  │   [alerts]   Telegram bot (free tier)                               │     │
│  └──────────────────────────────────────────────────────────────────────┘     │
│                                                                              │
│  ┌──── caimts.publisher_3commas.reconcile ─────────────────────────────┐    │
│  │   Scheduled daily (GitHub Actions).                                 │    │
│  │   Reads: journal outcomes + 3Commas stats endpoint.                 │    │
│  │   Writes: docs/reconciliation/YYYY-MM-DD.json.                      │    │
│  │   Alerts on divergence > 5%.                                        │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌──── caimts.publisher_3commas.tax_log ───────────────────────────────┐    │
│  │   Scheduled monthly (GitHub Actions).                               │    │
│  │   Fetches 3Commas payout history; enriches with USD + VND FMVs.     │    │
│  │   Appends to docs/tax/usdc-income-log.jsonl (atomic).               │    │
│  │   Annual export produces PIT-ready CSV.                             │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌──── docs/profile-page/ (static site, GitHub Pages) ─────────────────┐    │
│  │   Rebuilt on schedule (GitHub Actions) from reconciliation output.  │    │
│  │   Pure HTML/CSS; no backend; no trackers.                            │    │
│  └──────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
└──────────────────────────────────────────────────────────────────────────────┘

                                    │
                                    │ HTTPS
                                    ▼
                     ┌───────────────────────────┐
                     │   3Commas Marketplace     │
                     │  (billing, KYC, execution,│
                     │   payouts, leaderboard)   │
                     └───────────────────────────┘
                                    │
                                    ▼
                          Copy-trade subscribers
                          (global, indirect — no PII flows back)
```

### Data Flow — Publish Path (happy path)

1. Analyst MCP emits a signal, appends JSONL line to `caimts.journal`.
2. Publisher watcher notices new line (poll every 5s); reads + parses via existing `caimts.common.models.Signal`.
3. Filter checks: spot-whitelist membership; conviction ≥ threshold; cadence budget available; per-symbol cooldown respected. Any miss → log + drop.
4. Format step: construct outbound pydantic model; strict schema validation; coerce internal Signal → 3Commas schema (symbol mapping, level rounding per exchange tick, required fields).
5. Adapter step: httpx POST to 3Commas with rate-limit token from `TokenBucket`; retries on 5xx/timeout with exponential backoff (max 3).
6. On success: append success record to `publish-events.jsonl`; metric counter++.
7. On permanent failure: append failure record; Telegram alert (critical severity); no retry.

### Data Flow — Reconciliation Path (nightly)

1. GitHub Actions cron (22:00 UTC daily) triggers `python -m caimts.publisher_3commas.reconcile`.
2. Reads: past-30-day signals from journal (outcomes field populated by parent `caimts.outcomes`) + 3Commas stats endpoint for same window.
3. Matches signal-by-signal (by 3Commas signal-ID stored in publish-events audit log).
4. Computes divergence per signal + rolling aggregate.
5. Writes `docs/reconciliation/YYYY-MM-DD.json`.
6. If aggregate divergence > 5%: Telegram critical alert. If 2–5%: warning.
7. Commits reconciliation JSON back to repo (triggers profile-page rebuild).

### Data Flow — Tax Log Path (monthly)

1. GitHub Actions cron (1st of each month, 00:00 Vietnam time) triggers `python -m caimts.publisher_3commas.tax_log`.
2. Fetches all 3Commas payouts since last recorded entry.
3. For each: looks up USD FMV (CoinGecko) and VND FMV (SBV reference rate or a documented fallback) at receipt date.
4. Appends to `docs/tax/usdc-income-log.jsonl` (atomic append).
5. Annual export (separate command, run by operator at year-end): reads log → produces PIT-ready CSV.

---

## Technology Stack

All choices favor **reusing the parent stack** and **zero recurring cost**.

### Language / Runtime

**Choice:** Python 3.11+ (matches parent).
**Rationale:** Reuses existing tooling, models, TokenBucket, atomic I/O. No need to cross-language integrate.

### Package Management

**Choice:** `uv` (matches parent).
**Rationale:** Parent already uses it; no new lockfile.

### HTTP Client

**Choice:** `httpx` (matches parent MCP clients).
**Rationale:** Existing pattern for rate-limited async HTTP. Reuse `TokenBucket`.

### Schema / Validation

**Choice:** `pydantic v2` (matches parent).
**Rationale:** Existing `Signal`, `SignalOutcome`, `Snapshot`, `GateStatus` models live here. Add outbound-schema models as a sibling.

### Storage

**Choice:** JSONL on local disk (matches parent journal).
**Rationale:** Same durability guarantee, same integration pattern. Atomic append via existing `caimts.common.atomic_io`.

### External Platform Client

**Choice:** Thin custom httpx-based adapter for 3Commas Marketplace API.
**Rationale:** No official Python SDK for 3Commas Signal Providers; the signal-post surface is small enough that a custom adapter is the simplest + most maintainable choice. **Tech-spec** will confirm exact mechanics (REST, webhook submission, or external-channel ingestion — public docs ambiguous).
**Trade-off:** Maintenance cost if 3Commas changes API; mitigated by narrow adapter surface (single `publish_signal` function + single `get_stats` function).

### Scheduler / Deployment

**Choice:** Hybrid — local process (publisher) + GitHub Actions (reconcile, tax-log, profile rebuild).
**Rationale:** Publisher needs low latency + access to local journal file → runs locally. Everything else is latency-tolerant and benefits from free cloud scheduling.
**Trade-off:** Operator's laptop being off = no signals published that day. Acceptable per "solo operator" constraint; copy-trade subscribers tolerate occasional gaps better than bad signals.

### Alerting

**Choice:** Free Telegram bot (using Bot API) posting to operator's personal chat.
**Rationale:** Free, simple, operator already checks Telegram. Alternative channels (email, Discord webhook) are optional backups.
**Trade-off:** Telegram-specific; abstracted behind an `AlertSink` interface so swapping is trivial.

### Static Site Hosting

**Choice:** GitHub Pages (from `docs/profile-page/`).
**Rationale:** Free, serves the repo, no separate account needed.
**Trade-off:** Public repo visibility; mitigated by keeping proprietary logic in private paths.

### CI / CD

**Choice:** GitHub Actions.
**Rationale:** Already plausibly the CI for the repo; free tier covers Epic 6 workload.

### Testing / Quality

**Choice:** `pytest` + `ruff` + `mypy` (matches parent).
**Rationale:** Same test runner, same linter, same type checker. Epic 6 adds no new quality-tooling dependencies.

### Excluded

- No web framework (FastAPI, Flask) — the system has no subscriber-facing web surface in v1.
- No database — JSONL is sufficient; adding one would violate zero-cost + simplicity.
- No container runtime — local Python + GitHub Actions doesn't need Docker in v1.
- No auth service — no subscribers contact CAIMTS directly.

---

## System Components

### Component 1: `caimts.publisher_3commas`

**Purpose:** Read signals from journal, filter + format, post to 3Commas.

**Module layout:**
```
src/caimts/publisher_3commas/
  __init__.py
  __main__.py           # entry point: `python -m caimts.publisher_3commas`
  config.py             # YAML + env loader; validates all three gates
  watcher.py            # journal polling loop
  filter.py             # spot whitelist + conviction + cadence
  formatter.py          # internal Signal → 3Commas schema (pydantic)
  adapter.py            # 3Commas HTTP client (httpx + TokenBucket)
  audit.py              # publish-events JSONL writer
  alerts.py             # AlertSink interface + Telegram impl
  gates.py              # startup gate checks
  schemas.py            # outbound pydantic models
```

**Responsibilities:** Start-up gate checks; watch journal; filter + format + publish; audit log; alerts.

**Interfaces:**
- CLI entry: `python -m caimts.publisher_3commas [--dry-run] [--config PATH]`
- Reads from: `caimts.journal` (via existing read API)
- Writes to: `publish-events.jsonl` (new) + local audit log only; **does not write to the parent journal.**

**Dependencies (internal):** `caimts.journal`, `caimts.common.models`, `caimts.common.rate_limit`, `caimts.common.atomic_io`, `caimts.common.config`, `caimts.validation` (for gate check).

**Dependencies (external):** `httpx`, `pydantic`, optional `python-telegram-bot`.

**FRs addressed:** FR-E6-001 (publisher module), FR-E6-005 (cadence), FR-E6-006 (alerts).
**NFRs addressed:** NFR-E6-001 (spot-only), NFR-E6-002 (schema), NFR-E6-004 (hộ kinh doanh gate), NFR-E6-005 (validation gate), NFR-E6-007 (latency), NFR-E6-009 (no PII).

### Component 2: `caimts.publisher_3commas.reconcile`

**Purpose:** Daily parity check between journal PnL and 3Commas-reported PnL.

**Module layout:**
```
src/caimts/publisher_3commas/
  reconcile.py          # main job
  reconcile_report.py   # JSON writer
```

**Responsibilities:** Fetch 3Commas stats for past N days; match to journal outcomes by signal ID; compute divergence; alert if threshold breached; write report.

**Interfaces:**
- CLI entry: `python -m caimts.publisher_3commas.reconcile`
- Reads from: journal + `publish-events.jsonl` + 3Commas stats endpoint
- Writes to: `docs/reconciliation/YYYY-MM-DD.json`

**FRs addressed:** FR-E6-002 (reconciliation).
**NFRs addressed:** NFR-E6-003 (tax-event completeness — indirectly, via cross-check).

### Component 3: `caimts.publisher_3commas.tax_log`

**Purpose:** Monthly USDC payout log + annual PIT-ready export.

**Module layout:**
```
src/caimts/publisher_3commas/
  tax_log.py            # monthly ingest
  tax_export.py         # annual CSV export
  fmv.py                # CoinGecko + SBV FMV lookups
```

**Responsibilities:** Fetch 3Commas payouts; enrich with USD + VND FMVs; append to income log (atomic); year-end export.

**Interfaces:**
- CLI entries: `python -m caimts.publisher_3commas.tax_log` and `python -m caimts.publisher_3commas.tax_export`
- Reads from: 3Commas payout endpoint + CoinGecko + SBV reference rate
- Writes to: `docs/tax/usdc-income-log.jsonl`; annual export → `docs/tax/pit-YYYY.csv`

**FRs addressed:** FR-E6-004 (income log).
**NFRs addressed:** NFR-E6-003 (completeness), NFR-E6-006 (zero cost — uses free APIs).

### Component 4: Provider Profile Page

**Location:** `docs/profile-page/` (deployed via GitHub Pages).

**Files:**
```
docs/profile-page/
  index.html            # English
  index.vi.html         # Vietnamese
  style.css
  summary.json          # rolling reconciliation summary (auto-generated)
  build.py              # rebuild script (run by GitHub Actions)
```

**Responsibilities:** Static landing page linking to 3Commas profile; displays rolling-30-day divergence summary; disclaimer EN + VI.

**Interfaces:** HTTPS GET on `https://<operator>.github.io/<repo>/profile-page/`.

**Dependencies:** GitHub Pages (free).

**FRs addressed:** FR-E6-003.
**NFRs addressed:** NFR-E6-006 (zero cost), NFR-E6-009 (no PII — static only).

### Component 5: GitHub Actions Workflows

**Files:**
```
.github/workflows/
  publisher-reconcile.yml    # daily 22:00 UTC
  publisher-tax-log.yml      # monthly on the 1st, 00:00 VN time
  profile-page-build.yml     # on-push to main (when reconciliation JSON changes)
```

**Responsibilities:** Cloud-scheduled execution of reconciliation, tax-log, and profile-page rebuild.

**Dependencies:** GitHub Actions (free tier).

**Secrets:** 3Commas API key stored as repo secret (not committed).

### Component 6: Existing modules (integration surface — unchanged)

The publisher reuses:
- `caimts.journal.*` — read-only consumer (no writes back).
- `caimts.common.models.Signal` — source-of-truth schema for the input.
- `caimts.common.rate_limit.TokenBucket` — shared rate-limit utility.
- `caimts.common.atomic_io.*` — atomic append for publish-events and tax log.
- `caimts.common.config.*` — YAML loader pattern.
- `caimts.validation.*` — the publisher queries validation-gate state at startup.

**No changes** to any of these modules are required by Epic 6.

---

## Data Architecture

### Entities (new / extended)

**Published-Signal Audit Record** (`publish-events.jsonl`, new):
```
{
  "event_id": "uuid",
  "journal_signal_id": "uuid of the source journal entry",
  "published_at": "ISO timestamp",
  "platform": "3commas",
  "platform_signal_id": "3Commas-issued ID, if returned",
  "symbol": "BTC/USDT",
  "side": "long",
  "http_status": 201,
  "outcome": "success" | "rejected_schema" | "rejected_filter" | "permanent_fail" | "retry_exhausted",
  "error": "optional error detail"
}
```

**Reconciliation Report** (`docs/reconciliation/YYYY-MM-DD.json`, new):
```
{
  "window_start": "ISO",
  "window_end": "ISO",
  "matched_signals": [...],
  "unmatched_in_journal": [...],
  "unmatched_on_platform": [...],
  "aggregate_divergence_pct": 3.2,
  "divergence_threshold_breached": false
}
```

**USDC Income Log Entry** (`docs/tax/usdc-income-log.jsonl`, new):
```
{
  "payout_id": "3Commas-issued ID",
  "received_at_utc": "ISO",
  "received_at_vn": "ISO",
  "usdc_amount": "1000.000000",
  "usd_fmv": "1000.00",
  "usd_fmv_source": "coingecko:YYYY-MM-DD",
  "vnd_fmv": "24500000",
  "vnd_fmv_source": "sbv:YYYY-MM-DD",
  "wallet_address": "0x...",
  "notes": "optional"
}
```

**No changes** to existing entities (`Signal`, `SignalOutcome`, `Snapshot`, `GateStatus`).

### Storage Layout

```
docs/
  profile-page/                    # GitHub Pages root
  reconciliation/
    YYYY-MM-DD.json                # one file per day
  tax/
    usdc-income-log.jsonl          # append-only
    pit-YYYY.csv                   # annual export (generated)

data/  (gitignored; local operator machine only)
  journal/                         # existing — parent
  snapshots/                       # existing — parent
  publish_3commas/
    publish-events.jsonl           # local audit log
    publish-state.json             # last-processed journal offset + cadence state

configs/
  publisher_3commas.yaml           # main config (non-secret)

.env                               # 3Commas API key, Telegram bot token (gitignored)
```

### Data Flow Diagram (PII boundary)

```
  3Commas  ──(signal payload: symbol/side/levels)──► [publisher_3commas]
  3Commas  ──(aggregate stats, payout history)────► [reconcile, tax_log]

  3Commas  ─✗ (subscriber PII, individual trades)─X  [publisher_3commas]
                                                    (NFR-E6-009: never called)
```

Only two outbound data flows from 3Commas into CAIMTS: signal-publish responses and aggregate payout/stats data. No subscriber identifiers, emails, addresses, or individual trade fills enter the publisher.

---

## API / Integration Design

Epic 6 exposes **no public API** — it consumes 3Commas's API and produces static site output.

### 3Commas Client Surface (adapter.py)

Minimum operations:
- `publish_signal(signal: OutboundSignal) -> PublishResult`
- `get_provider_stats(window_days: int) -> StatsSnapshot`
- `get_payouts(since: datetime) -> list[PayoutRecord]`

Exact HTTP mechanics (REST endpoint paths, request schema, auth header format) are **TBD in the tech-spec** — the PRD's open question on 3Commas publication mechanics resolves here.

### Internal CLI Surface

| Command | Purpose | Schedule |
|---|---|---|
| `python -m caimts.publisher_3commas` | Run publisher loop | Long-running local process |
| `python -m caimts.publisher_3commas --dry-run` | Pre-launch testing; gates bypassed; no platform calls | Manual |
| `python -m caimts.publisher_3commas.reconcile` | Daily parity check | GitHub Actions daily 22:00 UTC |
| `python -m caimts.publisher_3commas.tax_log` | Monthly payout ingest | GitHub Actions monthly 1st |
| `python -m caimts.publisher_3commas.tax_export --year YYYY` | Annual PIT export | Manual, year-end |

---

## Configuration Model

### `configs/publisher_3commas.yaml` (non-secret, checked into repo)

```yaml
publisher:
  mode: dry-run  # or: live
  journal_path: data/journal/signals.jsonl
  publish_events_path: data/publish_3commas/publish-events.jsonl
  publish_state_path: data/publish_3commas/publish-state.json
  poll_interval_sec: 5

operator:
  ho_kinh_doanh_registered: false        # MUST be true in live mode (NFR-E6-004)
  ho_kinh_doanh_business_license: ""      # e.g. "41B8028451"
  ho_kinh_doanh_registered_date: ""       # ISO date
  vietnamese_tax_id: ""                   # 10-digit

validation_gate:
  gate_state_file: data/validation/gate-status.json
  required_state: pass                    # MUST match in live mode (NFR-E6-005)

filter:
  spot_whitelist:                         # MUST be non-empty at startup (NFR-E6-001)
    - BTC/USDT
    - ETH/USDT
    - SOL/USDT
    # ... operator maintains
  derivative_blacklist_patterns:          # MUST be non-empty at startup (NFR-E6-001)
    - "*-PERP"
    - "*-FUT"
    - "*PERP*"
    - "*USDT-SWAP*"
  conviction_threshold: 0.65

cadence:
  max_per_day: 3
  min_per_week: 2
  per_symbol_cooldown_hours: 4

platform:
  base_url: https://api.3commas.io        # TBD final endpoint in tech-spec
  rate_limit:
    capacity: 10
    refill_per_sec: 1.0
  retry:
    max_attempts: 3
    initial_backoff_sec: 1.0
    max_backoff_sec: 30.0

reconciliation:
  window_days: 30
  divergence_threshold_pct: 5.0
  warning_threshold_pct: 2.0
  output_dir: docs/reconciliation

tax_log:
  log_path: docs/tax/usdc-income-log.jsonl
  fmv_sources:
    usd: coingecko
    vnd: sbv

alerts:
  sink: telegram
  telegram_chat_id: ""                    # from .env at runtime
```

### `.env` (secret, gitignored)

```
3COMMAS_API_KEY=...
3COMMAS_API_SECRET=...
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

### Config Validation

Loaded at startup via `caimts.publisher_3commas.config.load()`:
- Fail fast if `spot_whitelist` is empty (NFR-E6-001).
- Fail fast if `derivative_blacklist_patterns` is empty (NFR-E6-001).
- In `live` mode: fail fast if `operator.ho_kinh_doanh_registered != true` (NFR-E6-004).
- In `live` mode: fail fast if `validation_gate.gate_state_file` doesn't exist or reports `state != "pass"` (NFR-E6-005).
- In `live` mode: fail fast if 3Commas API key / secret are missing.

---

## NFR Coverage

### NFR-E6-001: Spot-Only Enforcement

**Requirement:** Publisher must reject any signal whose asset is a derivative; CI test is a hard gate.
**Solution:**
- Whitelist + blacklist loaded from `configs/publisher_3commas.yaml`.
- Both lists checked at startup (fail-fast if empty).
- Filter step rejects non-whitelist symbols AND symbols matching any blacklist pattern (double check).
- CI test: submit synthetic derivative signal → expect rejection + alert.
**Validation:** Unit test + CI-gate integration test; assertion in `config.load()`.

### NFR-E6-002: Signal-Format Schema Strictness

**Requirement:** Strict outbound pydantic validation; no partial publish; no silent drop.
**Solution:**
- Pydantic v2 model `schemas.OutboundSignal` with all required fields typed and constrained.
- Formatter step calls `OutboundSignal(**raw_dict)` — any `ValidationError` → structured-error alert + log.
- Signal is never sent unless validation passes.
**Validation:** Unit tests cover each missing-field / wrong-type / out-of-range case.

### NFR-E6-003: Tax-Event Logging Completeness

**Requirement:** 100% of payouts captured; monthly reconciliation of 3Commas payouts vs. local log.
**Solution:**
- Monthly GitHub Actions job runs `tax_log.py`.
- Job fetches all payouts since last recorded entry (by 3Commas payout ID).
- Atomic append via `caimts.common.atomic_io`.
- A reconciliation-of-tax-log step inside the monthly job compares 3Commas's payout list vs. local log and alerts on any discrepancy.
**Validation:** Monthly alert count + manual quarterly review.

### NFR-E6-004: Hộ Kinh Doanh Registration Gate

**Requirement:** Publisher refuses live-mode startup without the registration flag.
**Solution:** Startup gate in `gates.check_ho_kinh_doanh(config)`; raises `GateFailureError` with remediation link to brief.
**Validation:** Unit test + integration test covers both gated (refused) and ungated (allowed) cases.

### NFR-E6-005: Validation-Gate Dependency

**Requirement:** Publisher refuses live-mode startup unless validation-gate state is "pass."
**Solution:** Startup gate in `gates.check_validation_gate(config)` reads `gate-status.json` produced by parent `caimts.validation`; raises `GateFailureError` on any state ≠ "pass."
**Validation:** Unit test covers each non-pass state; integration test simulates a parent-produced pass/fail file.

### NFR-E6-006: Zero Recurring Infrastructure Cost

**Requirement:** No paid services in v1.
**Solution:** All components on free tiers (local, GitHub Actions, GitHub Pages, Telegram Bot API free, CoinGecko free API).
**Validation:** A `docs/infra-inventory.md` lists every external service and its cost; CI lint / review checklist blocks addition of a paid-tier item.

### NFR-E6-007: Publish-Path Latency (p95 <10s)

**Requirement:** Analyst emission → 3Commas acceptance < 10s at p95.
**Solution:** Poll interval 5s; in-process filter + format + post path typically 1–2s; TokenBucket limits platform-induced delay.
**Validation:** Instrumented latency metrics in `publish-events.jsonl`; monthly p95 check via a small analysis script (runs ad-hoc).

### NFR-E6-008: Operator Operational Overhead ≤ 5 hrs/week

**Requirement:** Routine operations stay ≤ 5 hrs/week.
**Solution:**
- Automated reconciliation + tax-log + profile-page rebuild (cloud-scheduled, no operator touch).
- Alerts route to Telegram; triage handled in-app without dev loop.
- Documented runbook (`docs/runbook-epic6.md` — tech-spec artifact) with per-task time estimates.
**Validation:** Quarterly operator self-review; if exceeded, triage + simplify.

### NFR-E6-009: No Subscriber PII Stored Locally

**Requirement:** Publisher never receives or stores subscriber identifiers, emails, addresses, or individual trade fills.
**Solution:**
- Adapter exposes only `publish_signal`, `get_provider_stats`, `get_payouts`. No subscriber-level endpoints.
- Code-review checklist blocks any new adapter method returning per-subscriber data.
- Data-flow diagram (above) is part of the architecture doc and tech-spec for enforcement.
**Validation:** Manual review of adapter code; periodic check that no adapter method returns subscriber data.

---

## Security Architecture

Single-operator local system; the security model is focused + minimal.

### Authentication

- **3Commas API auth:** API key + secret stored in `.env` (gitignored). Loaded at runtime via `caimts.common.env`.
- **Operator access to the publisher:** same as any other part of CAIMTS — local shell access on operator's own machine.
- **No user accounts** — no subscribers authenticate with CAIMTS.

### Secrets Management

- `.env` file on local operator machine (never committed).
- GitHub Actions secrets for reconcile / tax-log workflows (encrypted by GitHub).
- Rotation: operator rotates 3Commas API keys at least annually, or on any suspicious platform alert.

### Data at Rest

- JSONL files on operator's local disk — OS-level file-permission protection.
- Income log (`docs/tax/usdc-income-log.jsonl`) committed to repo; review git history before any public-repo conversion.

### Data in Transit

- All 3Commas and Telegram calls over HTTPS.
- No plaintext secrets on the wire.

### Security Practices

- Input validation: pydantic schema for every signal (NFR-E6-002).
- Rate limiting: `TokenBucket` on platform calls.
- No raw-SQL / no DB → SQL injection not applicable.
- No HTML / no user-supplied content → XSS / CSRF not applicable.
- Secret-in-code scanning: `ruff` + manual review.

---

## Scalability & Performance

Single-operator system — most scalability concerns are N/A.

- **Signal publish throughput:** realistic max 3/day (cadence limit). The system is idle 99% of the time.
- **Reconciliation job:** one daily run over ~30 days of signals (~90 records max) — trivial.
- **Tax log:** one monthly run over ~30 payouts max — trivial.
- **Profile page:** static site; GitHub Pages free tier handles arbitrary read load.

No caching layer. No load balancing. No auto-scaling.

---

## Reliability & Availability

### Availability Target

Not formally specified — best-effort. Copy-trade subscribers tolerate operator downtime (missed signals) better than they tolerate bad signals.

### Failure Modes & Escalation

| Failure | Detection | Mitigation | Alert |
|---|---|---|---|
| 3Commas 5xx / timeout | HTTP response | Retry exp. backoff (max 3); terminal fail → log + alert | Critical |
| 3Commas 4xx | HTTP response | No retry; permanent fail logged | Critical |
| Schema validation error | Pydantic exception | Reject signal; log + alert | Warning |
| Spot-only violation | Filter step | Reject signal; log + alert | Warning |
| Cadence violation | Filter step | Queue signal (over-cap) or alert under-cap | Info/Warning |
| Gate failure at startup | `gates.check_*` | Refuse to start live mode; clear error | Critical (startup) |
| Reconciliation divergence > 5% | Daily job | Job writes report + alert | Critical |
| Tax log monthly mismatch | Monthly job | Job writes report + alert | Critical |
| GitHub Actions job failure | Actions UI / email | Operator investigates next check-in | Warning (delivered via Actions email) |
| Telegram alert fails | Local log | Operator checks local logs if no Telegram received | Info (resilience; no cascade) |
| Operator machine offline | No journal activity | Signals not published until machine back | Info (accepted) |

### Backup

- Local JSONL files included in operator's personal backup strategy (OS-level). 
- Reconciliation + tax-log + profile-page are in git (implicit backup via GitHub).

### Monitoring

- Publisher emits structured log lines (one per event) — operator reviews as needed.
- Telegram alerts are the primary monitoring channel.
- No metrics backend (Prometheus, Grafana) — over-engineering at v1.

---

## Development & Deployment

### Code Organization

Already described in "System Components" above. Epic 6 adds one subpackage `caimts.publisher_3commas` + one static-site directory `docs/profile-page/` + three GitHub Actions workflows.

### Testing Strategy

- **Unit tests** for: filter logic, schema validation, gate checks, FMV lookups, cadence state, audit-log writes.
- **Integration tests** for: 3Commas adapter (mocked httpx); reconciliation end-to-end with synthetic data; tax-log end-to-end with synthetic payouts.
- **CI-gate test** for NFR-E6-001 (spot-only enforcement): submit synthetic derivative → expect rejection + alert.
- **Target coverage:** 80%+ on publisher module (matches parent project standard).

### CI / CD

- Parent project's GitHub Actions CI runs existing `pytest` + `ruff` + `mypy` on every push — Epic 6 tests join the same pipeline.
- New scheduled workflows (reconcile, tax-log, profile-page rebuild) live in `.github/workflows/` and run on cron triggers.
- Deployment: `git push` → GitHub Actions workflows update. Local publisher process restarted by operator as needed (no automated local deployment).

### Environments

- **Dev / test:** operator's local machine + synthetic data + mocked 3Commas.
- **Production:** operator's local machine with live config + real 3Commas API key.
- **Staging:** same as dev; `--dry-run` mode serves as pre-production safety valve.

---

## Traceability & Trade-offs

### FR Traceability

| FR | Name | Component(s) |
|---|---|---|
| FR-E6-001 | Publisher module | `caimts.publisher_3commas` (all files) |
| FR-E6-002 | Parity reconciliation | `caimts.publisher_3commas.reconcile` |
| FR-E6-003 | Provider profile page | `docs/profile-page/`, `profile-page-build.yml` |
| FR-E6-004 | USDC income log | `caimts.publisher_3commas.tax_log`, `tax_export` |
| FR-E6-005 | Cadence policy | `caimts.publisher_3commas.filter` |
| FR-E6-006 | Operator alerts | `caimts.publisher_3commas.alerts` |

### NFR Traceability

| NFR | Name | Solution | Validation |
|---|---|---|---|
| NFR-E6-001 | Spot-only | Whitelist + blacklist + startup + filter + CI-gate test | Unit + CI test |
| NFR-E6-002 | Schema strictness | Pydantic strict validation | Unit tests |
| NFR-E6-003 | Tax-log completeness | Monthly reconciliation job | Monthly alert |
| NFR-E6-004 | Hộ kinh doanh gate | Startup `gates.check_ho_kinh_doanh` | Unit + integration |
| NFR-E6-005 | Validation-gate | Startup `gates.check_validation_gate` | Unit + integration |
| NFR-E6-006 | Zero-cost infra | Free tiers only + code review | `infra-inventory.md` + review |
| NFR-E6-007 | Latency p95 <10s | Poll + in-process path + TokenBucket | Instrumented metrics |
| NFR-E6-008 | ≤5 hrs/week ops | Automated jobs + runbook | Quarterly self-review |
| NFR-E6-009 | No PII | Adapter surface restriction + data-flow diagram | Code review |

### Major Trade-offs

**Decision:** Hybrid deployment (local publisher + cloud-scheduled reconcile/tax/rebuild).
- ✓ Gain: Low-latency publish path; full operator control of the hot-path process.
- ✗ Lose: Missed publications when operator's machine is off.
- Rationale: Copy-trade subscribers tolerate occasional gaps; false or delayed signals cause worse harm than missed signals.

**Decision:** JSONL + atomic I/O, no database.
- ✓ Gain: Zero infra, reuses parent's patterns, trivial backup/version-control story.
- ✗ Lose: No ACID transactions across multiple records (not required here).
- Rationale: Consistent with parent architecture's "data is the integration contract" principle.

**Decision:** Thin custom 3Commas adapter (no SDK).
- ✓ Gain: Narrow, auditable surface; avoids bringing in poorly-maintained third-party SDK.
- ✗ Lose: Maintenance cost if 3Commas changes API.
- Rationale: Signal-post + stats-fetch + payouts-fetch is a small surface; keeping it in-house is cheaper than SDK vendoring.

**Decision:** Poll-based journal watcher (5s interval) instead of filesystem event watcher.
- ✓ Gain: Simpler, no OS-specific dependency (inotify vs. FSEvents vs. ReadDirectoryChanges).
- ✗ Lose: 5s worst-case detection latency (acceptable: analyst MCP emits infrequently).
- Rationale: Latency budget of 10s p95 accommodates 5s poll + 1-2s publish path with margin.

**Decision:** GitHub Actions for scheduled tasks rather than a long-running cron on operator's machine.
- ✓ Gain: Reconciliation + tax-log run regardless of operator laptop state; free cloud scheduling.
- ✗ Lose: Secret management (3Commas API key) must be duplicated in GitHub Actions secrets.
- Rationale: Reliability of monthly tax-log and daily reconcile is material; cost of secret duplication is small.

---

## Recommended Next Workflow

**Next:** `bmad:tech-spec` — concretize the open questions into implementation-ready specifications.

Tech-spec should resolve:
- 3Commas publication mechanics (REST endpoint vs. external channel vs. UI-webhook). Resolution needed before STORY-023 implementation.
- Exact outbound `OutboundSignal` schema (fields, types, constraints) aligned to 3Commas's contract.
- 3Commas stats and payouts endpoint specifics.
- FMV source fallback logic for CoinGecko and SBV reference-rate availability failures.
- Operator runbook (`docs/runbook-epic6.md`) with per-alert triage steps.

After tech-spec: `bmad:create-story` → `bmad:sprint-planning` → `bmad:solutioning-gate-check` → `bmad:dev-story`.

---

*Generated by BMAD Method v6 — System Architect*
*Architecture duration: ~35 minutes (inputs from settled PRD; no re-interview needed)*
