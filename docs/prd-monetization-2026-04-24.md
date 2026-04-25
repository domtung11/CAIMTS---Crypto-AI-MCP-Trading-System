# Product Requirements Document: CAIMTS Epic 6 — Commercial Distribution (Monetization Addendum)

**Date:** 2026-04-24
**Author:** domtu
**Version:** 1.0 (Draft)
**Project Type:** api
**Project Level:** 1–2 (Light — 4–6 stories)
**Status:** Draft
**Addendum to:** [prd-caimts-2026-04-22.md](prd-caimts-2026-04-22.md) (personal-use CAIMTS PRD)

---

## Document Overview

This PRD defines the functional and non-functional requirements for **Epic 6: Commercial Distribution** — the monetization layer for CAIMTS. It is an addendum to, not a replacement for, the parent CAIMTS PRD. Epic 6 adds a publisher component that reads from the existing signal journal and distributes standardized spot-signals through the **3Commas Marketplace** Provider program.

**Related Documents:**
- Parent PRD (personal-use scope): [prd-caimts-2026-04-22.md](prd-caimts-2026-04-22.md)
- Product Brief (Epic 6): [product-brief-monetization-2026-04-24.md](product-brief-monetization-2026-04-24.md) (v2.1 — 3Commas + Vietnamese hộ kinh doanh)
- Jurisdictional research: [research-monetization-vietnam-2026-04-24.md](research-monetization-vietnam-2026-04-24.md)
- Platform research: [research-monetization-copytrade-2026-04-24.md](research-monetization-copytrade-2026-04-24.md)
- US-regulatory reference: [research-monetization-2026-04-24.md](research-monetization-2026-04-24.md) (superseded for jurisdiction; retained as reference)

All 12 settled decisions in the brief's "Out-of-Band Decisions" section are treated as inputs to this PRD, not open questions.

---

## Executive Summary

Epic 6 ships CAIMTS as a signal provider on the 3Commas Marketplace, operated by a Vietnamese solo builder under hộ kinh doanh (household business) registration. A new `caimts.publisher_3commas` module reads from the existing `caimts.journal`, applies spot-only + conviction-threshold filtering, formats per 3Commas's signal schema, and posts on analyst signal-emission. A performance-parity reconciliation job compares journal theoretical PnL vs. platform realized PnL. A static provider-profile page on GitHub Pages serves as a minimal external trust anchor. A USDC income-tracking log captures per-payout receipts for Vietnamese PIT filing. All features operate at zero recurring infrastructure cost and respect the spot-only scope through automated blockers.

---

## Product Goals

### Business Objectives (carried from brief v2.1)

- Validate CAIMTS signal quality against real paying subscribers via 3Commas auto-execution.
- Establish a durable revenue stream under Vietnamese hộ kinh doanh (low ops/legal overhead).
- Build a platform-verified track record that is portable to future distribution channels (v2+: Discord, Cornix, direct API).
- Preserve the personal-use core of CAIMTS unchanged.

### Success Metrics (carried from brief v2.1)

| Metric | Month 3 | Month 6 | Month 12 |
|---|---|---|---|
| Platform followers | 20+ | 100+ | 300+ |
| Monthly net revenue (USD eq.) | ~$200 | $1k+ | $3k+ |
| Leaderboard percentile (spot) | n/a | top 40% | top 20% |
| Platform-reported 30d win rate | ≥55% | ≥55% | ≥55% |
| Journal vs. platform PnL divergence | <5% | <5% | <5% |
| Regulatory / tax incidents | 0 | 0 | 0 |

---

## Functional Requirements

### FR-E6-001: Publisher Module (`caimts.publisher_3commas`)

**Priority:** Must Have

**Description:**
A new Python module at `src/caimts/publisher_3commas/` that: (a) subscribes to (or is invoked after) each new signal emitted by the analyst MCP into `caimts.journal`; (b) applies filtering (spot-only, conviction ≥ configured threshold); (c) transforms the journal signal into a 3Commas-compatible signal payload (exact symbol, side, entry, stop, target(s), position-size hint); (d) posts the signal to 3Commas Marketplace via the mechanism chosen in tech-spec (API vs. external-channel ingestion — TBD); (e) records the publish event in a local audit log; (f) handles transient errors with retry + exponential backoff; (g) surfaces terminal errors to an operator alert channel.

**Acceptance Criteria:**
- [ ] Module reads new signals from `caimts.journal` (via file watch, polling, or emission hook — TBD in tech-spec).
- [ ] Module filters: rejects any signal whose symbol is not in the spot universe; rejects any signal below the conviction threshold (configurable; default in config).
- [ ] Module transforms the internal signal schema to the 3Commas-required format; schema validation is strict (any missing required field → signal is rejected, not partially published).
- [ ] Module posts the signal to 3Commas; a 201/2xx response is recorded as success.
- [ ] On 4xx from 3Commas: log + alert + do not retry (permanent validation failure).
- [ ] On 5xx or timeout: retry with exponential backoff (max 3 attempts); terminal failure alerts operator.
- [ ] Every publish attempt (success or terminal failure) is logged in `caimts.publisher_3commas`'s local audit log with timestamp, signal-ID, outcome, HTTP status (if applicable).
- [ ] Unit tests + integration tests (mocked 3Commas endpoint) cover happy path + all failure branches.

**Dependencies:** Parent CAIMTS STORY-008 through STORY-018 (analyst MCP producing journal signals); STORY-019+ (validation gate).

---

### FR-E6-002: Performance-Parity Reconciliation

**Priority:** Must Have

**Description:**
A scheduled reconciliation job (daily) that compares the theoretical PnL computed by the internal journal (based on the operator's signal levels + historical price data) against the realized PnL reported by 3Commas for each published signal. Divergence beyond a configured threshold (default 5%) triggers an alert. The reconciliation output is persisted for ongoing audit and is the data source for disclosed-divergence reporting on the provider profile.

**Acceptance Criteria:**
- [ ] A reconciliation job runs on a schedule (daily; configurable).
- [ ] For each closed signal in the past N days (default 30), the job fetches 3Commas-reported PnL (via platform API or CSV export, per tech-spec decision).
- [ ] The job computes absolute and percentage divergence: `abs((platform_pnl - journal_pnl) / journal_pnl) * 100`.
- [ ] Divergence > 5% triggers a high-priority alert; divergence 2–5% triggers a warning.
- [ ] Reconciliation output written to `docs/reconciliation/YYYY-MM-DD.json` with per-signal records.
- [ ] A rolling summary (last 30 days' aggregate divergence) is exposed in a form consumable by FR-E6-003 (provider profile page).
- [ ] Unit tests cover: matching signals, unmatched signals (in journal but not platform), unmatched signals (in platform but not journal), divergence calculations, threshold boundaries.

**Dependencies:** FR-E6-001.

---

### FR-E6-003: Provider Profile Page (Static GitHub Pages)

**Priority:** Must Have

**Description:**
A minimal static HTML page hosted on GitHub Pages at (e.g.) `caimts.github.io` or a similar free-tier surface. Contains: (a) short description of CAIMTS's methodology (multi-source synthesis); (b) link to the 3Commas Marketplace provider profile; (c) current rolling-30-day PnL-divergence summary (sourced from FR-E6-002); (d) standard risk disclaimer and "past performance does not guarantee future results" clause; (e) Vietnamese + English versions of the disclaimer.

**Acceptance Criteria:**
- [ ] Page is a single static HTML file deployed from the repo (`docs/profile-page/` or equivalent) via GitHub Pages.
- [ ] Page includes a clear link to the operator's 3Commas Marketplace provider profile.
- [ ] Page displays the FR-E6-002 rolling summary, auto-updated via a scheduled commit or dynamic fetch (tech-spec decision; static-regen preferred for zero-cost posture).
- [ ] Disclaimer copy drafted by operator; reviewed optionally by Vietnamese tax advisor (~$80 scope item, not blocking).
- [ ] Both English and Vietnamese versions of the disclaimer present.
- [ ] Page loads without any paid third-party services, trackers, or backend.
- [ ] Page has no subscriber-facing input surface (no form, no chat, no feedback submission) — it is purely a read-only trust anchor.

**Dependencies:** FR-E6-002 (for rolling summary).

---

### FR-E6-004: USDC Income-Tracking Log

**Priority:** Must Have

**Description:**
A local log (CSV or JSONL) that records every USDC payout received from 3Commas with: (a) receipt timestamp (UTC + Vietnam time); (b) USDC amount; (c) USD fair market value at receipt date; (d) VND fair market value at receipt date; (e) 3Commas transaction reference; (f) the operator's wallet address that received the payout; (g) optional notes. The log is exportable in a format suitable for Vietnamese PIT filing under hộ kinh doanh (either progressive PIT or lump-sum thuế khoán). Entries are append-only; corrections are handled via dated addendum records, never by mutation.

**Acceptance Criteria:**
- [ ] A dedicated log file at `docs/tax/usdc-income-log.jsonl` (or equivalent) with one record per payout.
- [ ] Each record captures all fields above.
- [ ] FMV lookups use a documented source (e.g., CoinGecko USDC/USD + USD/VND from SBV reference rate); source is recorded in each entry.
- [ ] An exporter produces an annual summary (total VND-equivalent income, per-month breakdown) suitable for attaching to PIT filing.
- [ ] Unit tests cover: payout ingestion, FMV lookup mocked, export format correctness, append-only invariant.
- [ ] Log is never modified in place; any correction appends a dated addendum record referring to the original.

**Dependencies:** FR-E6-001 (publisher active = revenue stream begins = log must exist).

---

### FR-E6-005: Signal Cadence Policy Enforcement

**Priority:** Should Have

**Description:**
The publisher enforces a configurable cadence policy: maximum signals per day (default 3), minimum signals per week (default 2 — if undershooting, operator is alerted to investigate), and per-asset cooldown (default 4 hours — no two signals for the same symbol in a short window).

**Acceptance Criteria:**
- [ ] Publisher checks cadence limits before posting; a signal exceeding the daily max is held in a queue (not dropped), with operator alerted.
- [ ] Under-cadence (fewer than weekly minimum) alerts operator with context (journal has/has-not produced enough signals).
- [ ] Per-symbol cooldown respected; duplicate signals within cooldown are held + alerted.
- [ ] Unit tests for all three conditions.

**Dependencies:** FR-E6-001.

---

### FR-E6-006: Operator Alert Channel

**Priority:** Should Have

**Description:**
A minimal alerting mechanism routing all publisher + reconciliation events of severity ≥ warning to the operator (email, Telegram-bot DM to operator, or similar — tech-spec decision). Must run on zero-cost infrastructure (e.g., free-tier Telegram bot sending to operator's own chat).

**Acceptance Criteria:**
- [ ] Alerts route to at least one channel the operator checks daily.
- [ ] Severity levels: info (ignored), warning (logged + delivered), critical (delivered with high priority tag).
- [ ] No paid service (Sendgrid, PagerDuty, etc.) used.
- [ ] Alert failures (e.g., Telegram rate-limited) do not block publisher execution; they are logged locally.

**Dependencies:** FR-E6-001, FR-E6-002.

---

## Non-Functional Requirements

### NFR-E6-001: Spot-Only Enforcement (Compliance / Product Safety)

**Priority:** Must Have

**Description:**
The publisher MUST reject any signal whose asset is a derivative (futures, perp, option, leveraged token). This is a product-safety NFR in v1 (Vietnamese jurisdiction does not legally require it, but v1 is deliberately scoped spot-only for track-record-building reasons).

**Acceptance Criteria:**
- [ ] A maintained whitelist of permitted spot symbols exists in config.
- [ ] A maintained blacklist of derivative-class asset patterns exists in config (e.g., `*-PERP`, `*-FUT`, `*PERP*`).
- [ ] Automated test: submit a signal for a derivative symbol → publisher rejects + logs + alerts operator. This test is a hard gate in CI.
- [ ] Automated test: submit a signal for a permitted spot symbol → publisher proceeds.
- [ ] A runtime assertion fires if both lists are empty or if the asset universe configuration is missing.

**Rationale:** Keeps v1 risk profile simple; prevents accidental derivatives publication if the internal analyst ever emits one.

---

### NFR-E6-002: Signal-Format Schema Strictness

**Priority:** Must Have

**Description:**
Outbound signals conform to a strict schema. Any required field missing, any type mismatch, or any out-of-range value causes the publisher to reject the signal before the 3Commas call — the signal is not partially published and is not silently dropped.

**Acceptance Criteria:**
- [ ] A pydantic (or equivalent) model defines the outbound signal schema.
- [ ] Schema validation runs on every signal; validation failures emit a structured error with the offending field.
- [ ] Automated tests cover: missing symbol, invalid side, entry outside reasonable range, stop/target on wrong side of entry, zero position size, negative values where positive required.
- [ ] Schema-validation-failed signals are logged but never sent to the platform.

**Rationale:** A single malformed signal, if accepted, can cause auto-execution losses for subscribers and immediate un-follow on the platform. Zero tolerance.

---

### NFR-E6-003: Tax-Event Logging Completeness

**Priority:** Must Have

**Description:**
100% of payouts from 3Commas are captured in the USDC income log (FR-E6-004). No silent drops. Reconciliation between 3Commas-reported payouts and the local log runs at least monthly.

**Acceptance Criteria:**
- [ ] A monthly reconciliation job compares 3Commas-reported payouts (via API or platform statement) with the local log.
- [ ] Discrepancies (missing payout in local log, or vice versa) alert operator.
- [ ] Automated test: insert N synthetic payouts → all appear in log, reconciliation reports 0 discrepancies.
- [ ] Manual quarterly review by operator is a documented runbook step.

**Rationale:** Vietnamese tax authority inspection exposure is low-impact-but-nonzero; clean records are the best mitigation.

---

### NFR-E6-004: Hộ Kinh Doanh Registration Gate

**Priority:** Must Have

**Description:**
The publisher refuses to start (or refuses to post signals live) unless a config flag confirms that hộ kinh doanh registration is completed. This prevents accidental launch before the operator's Vietnamese business registration is in place.

**Acceptance Criteria:**
- [ ] Config field `operator.ho_kinh_doanh_registered: true` (with registration date + business-license number) is required for the publisher to run in live mode.
- [ ] In dry-run/test mode, this gate does not apply (but no signals are actually posted to 3Commas).
- [ ] Attempting to start the publisher in live mode without the flag → exits with a clear error message pointing at the brief's hộ kinh doanh registration requirement.
- [ ] Automated test covers both gated and ungated cases.

**Rationale:** The registration is cheap (~$20) and mandatory under Vietnamese law for regular business income; preventing launch without it avoids backdated-penalty risk.

---

### NFR-E6-005: Validation-Gate Dependency

**Priority:** Must Have

**Description:**
The publisher refuses to start in live mode unless the parent CAIMTS validation-gate state (from STORY-019+) reports a "pass" — i.e., the forward-test track record meets the commercial-launch threshold (≥55% win rate over 60-day rolling window, positive Sharpe).

**Acceptance Criteria:**
- [ ] Config field (or live check against the journal's validation output) confirms validation-gate-pass state.
- [ ] Publisher exits in live mode if state is "fail" or "not yet evaluated."
- [ ] Dry-run/test mode is not gated by this (for pre-launch testing).
- [ ] The validation-gate file path + expected schema is documented so the publisher can independently verify.

**Rationale:** Launching commercial distribution before the validation gate passes exposes subscribers to untested signals and destroys leaderboard standing in the first month — rendering recovery near-impossible.

---

### NFR-E6-006: Zero Recurring Infrastructure Cost

**Priority:** Must Have

**Description:**
All v1 components (publisher, reconciliation, profile page, income log) run at zero recurring external-service cost. Local execution (on operator's machine or free-tier cloud) is acceptable; GitHub Pages is acceptable; 3Commas API is free for providers. Any component requiring a paid subscription tier must be deferred to v2+.

**Acceptance Criteria:**
- [ ] Setup documentation enumerates every external service used; each line item must be "Free tier" or "Self-hosted."
- [ ] CI / lint rule (or manual checklist item) blocks introduction of paid-tier dependencies in Epic 6 code.

**Rationale:** Locked by brief v2.1 constraint; essential to lean-launch economics.

---

### NFR-E6-007: Publish-Path Latency

**Priority:** Should Have

**Description:**
End-to-end latency from analyst signal-emission → 3Commas post-accepted should be under 10 seconds at p95 under normal conditions. Copy-trade subscribers rely on timeliness; delayed publication materially harms performance-parity.

**Acceptance Criteria:**
- [ ] Instrumentation records latency for each publish attempt.
- [ ] Monthly runbook check: p95 latency < 10s.
- [ ] Latency breaches for two consecutive days trigger an alert.

**Rationale:** Slower publication compounds execution slippage (FR-E6-002 reconciliation) and weakens leaderboard ranking.

---

### NFR-E6-008: Operator Operational Overhead Ceiling

**Priority:** Should Have

**Description:**
Day-to-day operational overhead of running Epic 6 (reviewing alerts, manual escalations, monthly tax-log reconciliation, quarterly parity audit) must stay under **5 hours/week** so it doesn't compromise core engineering on stories 008–021.

**Acceptance Criteria:**
- [ ] All routine tasks are either automated or captured in a documented runbook with time estimates summing to ≤5 hrs/week.
- [ ] Quarterly self-review of actual time spent; if exceeds 5 hrs/week, triage + simplify.

**Rationale:** Solo-builder bandwidth is the binding constraint per brief.

---

### NFR-E6-009: No Subscriber PII Stored Locally

**Priority:** Must Have

**Description:**
The publisher stores no subscriber personal information locally. All subscriber data (identity, payment, KYC) is held by 3Commas and remains outside CAIMTS's custody. The publisher interacts only with signal data and aggregate payout records — never with subscriber rosters, contact info, or individual trade fills.

**Acceptance Criteria:**
- [ ] Data-flow diagram (tech-spec artifact) shows no subscriber PII entering the publisher's storage.
- [ ] Code-review checklist explicitly checks for any new field that could constitute PII.
- [ ] 3Commas API calls that would return subscriber PII (if any exist) are explicitly scoped out; only aggregate endpoints are called.

**Rationale:** Keeps CAIMTS outside Vietnamese data-protection scope (and any future cross-border privacy regime) without needing a privacy policy or DPA.

---

## Epics

### EPIC-006: 3Commas Marketplace Distribution (Monetization)

**Description:**
Ship CAIMTS as a signal provider on the 3Commas Marketplace under Vietnamese hộ kinh doanh registration. End-to-end: journal → publisher → 3Commas → subscriber auto-execution → USDC payout → income log. Supporting infrastructure: performance-parity reconciliation, provider profile page, operator alerts, compliance gates.

**Functional Requirements:**
- FR-E6-001 (Publisher Module)
- FR-E6-002 (Performance-Parity Reconciliation)
- FR-E6-003 (Provider Profile Page)
- FR-E6-004 (USDC Income-Tracking Log)
- FR-E6-005 (Signal Cadence Policy)
- FR-E6-006 (Operator Alert Channel)

**Non-Functional Requirements:**
- NFR-E6-001 through NFR-E6-009

**Story Count Estimate:** 4–6 stories

**Priority:** Must Have (for Epic 6 delivery; the entire epic is gated on parent stories STORY-019+ passing)

**Business Value:**
Activates the first recurring revenue stream for CAIMTS while preserving the personal-use core unchanged; validates signal quality against real paying subscribers; creates a portable, platform-verified track record.

---

## Proposed Story Breakdown (Preview — Finalized in bmad:create-story)

| Story | Title | Estimate | FRs / NFRs |
|---|---|---|---|
| STORY-022 | Publisher module core: journal → filter → format → post | 5 pts | FR-E6-001; NFR-E6-001, NFR-E6-002, NFR-E6-004, NFR-E6-005 |
| STORY-023 | 3Commas Marketplace integration: account setup + publish mechanics | 3 pts | FR-E6-001 (platform side); NFR-E6-007 |
| STORY-024 | Performance-parity reconciliation job | 3 pts | FR-E6-002; NFR-E6-003 |
| STORY-025 | Provider profile page (static GitHub Pages) | 2 pts | FR-E6-003; NFR-E6-006 |
| STORY-026 | USDC income-tracking log + Vietnamese PIT export | 3 pts | FR-E6-004; NFR-E6-003 |
| STORY-027 | Alerting + cadence enforcement + operational runbook (optional / can fold into above) | 2 pts | FR-E6-005, FR-E6-006; NFR-E6-008 |

**Total estimate:** 16–18 points across 5–6 stories.

---

## User Personas

- **The Operator** (domtu, Vietnamese resident, sole signal provider). Registers hộ kinh doanh, operates the publisher, reviews alerts, files Vietnamese taxes. Primary user of all FRs and affected by all NFRs.
- **3Commas Marketplace** (B2B platform customer). Receives signals via the publish mechanism defined in FR-E6-001; publishes provider stats used by FR-E6-002.
- **End subscribers** (indirect, via platform). Interact with CAIMTS only through 3Commas auto-execution; never in contact with the publisher directly. No PII flows to CAIMTS per NFR-E6-009.
- **Vietnamese tax authority** (compliance observer). Consumes the PIT filing assembled from FR-E6-004 output, not the system directly.

## Key User Flows

1. **Signal emission → publish → execute** (happy path): analyst MCP writes signal to `caimts.journal` → publisher filters + formats + posts to 3Commas → 3Commas auto-executes on subscribers' exchange accounts → trade outcome eventually closes → journal records outcome → reconciliation compares PnL.
2. **Monthly payout → tax log** (happy path): 3Commas credits USDC to operator wallet → income log records receipt with FMVs → at quarter-end / year-end, operator exports annual summary → files PIT under hộ kinh doanh.
3. **Failure detection** (rejection path): bad signal (derivative asset, schema mismatch, validation-gate not passed, hộ kinh doanh not registered) → publisher rejects + logs + alerts operator; no signal posted; subscribers unaffected; operator investigates + fixes.

---

## Dependencies

### Internal

- Parent CAIMTS stories **STORY-008 through STORY-013** (analyst MCP producing signals in journal).
- Parent CAIMTS story **STORY-019+** (validation gate — gates live-mode publisher start per NFR-E6-005).
- `caimts.common.models.Signal` schema (source of truth for journal → publisher transformation).
- Parent CAIMTS `caimts.journal` module (read-only input).

### External

- 3Commas Marketplace (Provider program + API).
- GitHub Pages (static hosting, free tier).
- Optional: Telegram Bot API (alerting, free).
- Optional: CoinGecko + SBV reference rate (FMV lookups).

### Operational (out-of-band)

- Vietnamese hộ kinh doanh registration completed at district DPI.
- 3Commas Marketplace Provider application approved.
- Operator wallet address configured as 3Commas payout destination.

---

## Assumptions

Carried from brief v2.1, listed here for PRD completeness:

- 3Commas continues its 70/30 revenue split with monthly USDC payouts.
- 3Commas accepts Vietnamese sole-operator providers with standard ID verification.
- Vietnamese regulatory stance on crypto signal providers remains unchanged through 2027 (crypto legalized as property; no signal-provider-specific regulator).
- Validation gate (STORY-019+) produces a commercially defensible track record (≥55% win rate, 60-day rolling).
- Hộ kinh doanh registration completes ≤2 weeks at district DPI.
- USDC FMV sources (CoinGecko + SBV) remain accessible at zero cost.

---

## Out of Scope (Level 2)

- US LLC formation, Wyoming/Delaware structures, US securities-attorney review, W-9, Schedule C, CFTC CTA, SEC IAA, state MTL — not applicable under Vietnamese jurisdiction.
- Direct-to-retail Discord / Telegram / paid community — deferred to v2+.
- Whop, Stripe, or any direct subscriber billing — 3Commas handles billing end-to-end.
- Futures / perps signals — spot-only in v1 (product choice; no Vietnamese legal blocker).
- Interactive analyst tooling for subscribers — the Elite Signal Context Archive Dashboard is deferred to v2+ Discord path.
- Scenario / range-based signal outputs (Intelligence Output Framing Conventions) — incompatible with copy-trade auto-execution.
- Multi-platform parallel publishing (Cornix, Bitsgap) — single platform for v1.
- Personalized subscriber responses of any kind — NFR-E6-009 + platform-mediated relationship.
- Custodial services; crypto-as-domestic-payment within Vietnam — neither in scope nor legally permitted.

---

## Open Questions (Resolve During Tech-Spec)

1. **3Commas signal publication mechanics:** API vs. external-channel ingestion vs. UI-driven. Public docs ambiguous; resolve via direct docs review / support inquiry post-account-creation.
2. **3Commas Vietnamese-provider specifics:** whether Vietnamese tax ID field is supported in provider profile; whether any W-9-equivalent is requested. Pre-application support inquiry.
3. **Provider-approval SLA:** assumed 2–4 weeks; actual TBD.
4. **March 2026 MoF guidance on foreign-received crypto PIT:** may refine tax-log export requirements in FR-E6-004.
5. **FMV source for USDC:** CoinGecko vs. CoinMarketCap vs. average — pick one during tech-spec for reproducibility.

None of these block the PRD or the subsequent architecture/tech-spec; all are resolvable in tech-spec.

---

## Traceability Matrix

| Epic | Name | FRs | NFRs | Story Estimate |
|---|---|---|---|---|
| EPIC-006 | 3Commas Marketplace Distribution | FR-E6-001 through FR-E6-006 | NFR-E6-001 through NFR-E6-009 | 5–6 stories, ~16–18 pts |

## Prioritization Summary

| Priority | FR Count | NFR Count |
|---|---|---|
| Must Have | 4 (FR-E6-001, -002, -003, -004) | 6 (NFR-E6-001, -002, -003, -004, -005, -006, -009) |
| Should Have | 2 (FR-E6-005, -006) | 2 (NFR-E6-007, -008) |
| Could Have | 0 | 0 |

*Note: NFR-E6-001 through NFR-E6-009 reviewed; Must-Have = 7, Should-Have = 2.*

---

## Recommended Next Workflow

**Next:** `bmad:architecture` — design the Epic 6 component layout, data flow, integration pattern with existing CAIMTS modules (journal, common/models, journal outcomes tracker), and deployment model (local vs. headless-cloud vs. static-hosting split).

The architecture doc should cover:
- Module layout: where `caimts.publisher_3commas` sits in the existing package structure.
- Data flow: journal → filter → format → 3Commas; reconciliation loop; income-log; profile-page build/publish.
- Integration pattern with the existing `caimts.journal` + `caimts.common.models.Signal`.
- Deployment model: local cron vs. GitHub Actions vs. free-tier cloud for each component.
- Configuration model: how hộ kinh doanh gate, validation-gate gate, and spot/derivative lists are configured.
- Failure modes + escalation per NFR-E6-007 / -008.

---

*Generated by BMAD Method v6 — Product Manager*
*PRD duration: ~25 minutes (inputs from settled brief v2.1; no re-interview)*
