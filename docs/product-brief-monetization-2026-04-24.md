# Product Brief: CAIMTS — Epic 6 (Commercial Distribution Addendum)

**Date:** 2026-04-24 (v2.1 revision)
**Author:** domtu
**Version:** 2.1 (Draft) — **Vietnamese jurisdiction pivot on top of the v2.0 copy-trade pivot**
**Project Type:** api
**Project Level:** 1–2 (Light — ~4–6 stories; Epic 6 size reduced further under simpler Vietnamese regime)
**Addendum to:** [docs/product-brief-caimts-2026-04-21.md](product-brief-caimts-2026-04-21.md) (Personal-use foundation brief — cite, do not edit)
**Derived from:** [brainstorm](brainstorm-monetization-2026-04-24.md), [v1 regulatory research](research-monetization-2026-04-24.md), [v2 copy-trade research](research-monetization-copytrade-2026-04-24.md), [v2.1 Vietnamese-jurisdiction research](research-monetization-vietnam-2026-04-24.md)

> **Revision history:**
> - **v1.0** — Whop-hosted Discord community (Free / Pro $99 / Elite $249), US LLC, US securities-attorney review, Intelligence Output Framing. Abandoned: the operator cannot afford US LLC + attorney.
> - **v2.0** — Pivot to copy-trade platform (named Cornix initially). Flipped to 3Commas Marketplace after targeted research revealed Cornix is an execution layer, not a billing platform. Still assumed US-sole-proprietor operator.
> - **v2.1 (this revision)** — **Operator is a Vietnamese citizen resident in Vietnam**, not US. US jurisdictional framing (CFTC, SEC, MTL, Wyoming LLC, W-9, Schedule C, LLC-trigger at $1k MRR) is entirely invalid. Vietnam has (a) legalized crypto as property (Jan 1, 2026), (b) no signal-provider-specific regulator, (c) a trivial-cost household-business registration (~$20), and (d) explicit permission for freelancers to receive foreign crypto income. v2.1 is materially simpler than v2.0.

---

## Relationship to the Parent Brief

This is an **additive epic**, not a pivot of the parent product. The parent brief defines CAIMTS v1 as a personal-use, non-commercial signal engine: that scope remains unchanged. Epic 6 introduces a **commercial distribution layer** that publishes a stream of internal signals to a third-party copy-trade platform (**3Commas Marketplace**, primary), where the platform handles subscriber billing, KYC, access control, auto-execution, and monthly USDC payouts. CAIMTS is a **B2B2C signal provider** to the platform; it owns no direct subscriber relationship, no billing infra, no community, and no hosted services in v1.

---

## Executive Summary

Epic 6 ships CAIMTS as a **signal provider on the 3Commas Marketplace**, operated from Vietnam by a Vietnamese citizen under a **hộ kinh doanh (household business) registration** — Vietnam's standard light-weight vehicle for individual self-employed income, total setup cost ~VND 500k (~$20). The operator publishes **spot-only** signals for v1 (a product-safety choice, not a regulatory one — Vietnam has no CTA-equivalent regulation); 3Commas handles subscriber billing, access gating, auto-execution, provider leaderboard, and monthly USDC payouts (70% provider / 30% platform). Launch is gated on the parent sprint plan's validation-gate stories (STORY-019+). The regulatory surface is dramatically smaller than the prior US-jurisdiction plan: **no CFTC CTA, no SEC IAA, no state MTL, no pre-launch US-attorney review.** Vietnamese tax obligations are straightforward — progressive PIT on USDC receipts at fair market value, declared annually or via lump-sum (thuế khoán) under hộ kinh doanh. Pro/Elite tier subscriptions, Discord community, and the archive dashboard from prior drafts remain deferred to v2+.

---

## Problem Statement

### The Problem

CAIMTS as-built is personal-use only. Without monetization:
- No recurring revenue to sustain growing compute/data costs.
- No external validation of signal quality beyond the operator's own journal.
- The opportunity to build a provider track record on 3Commas — where signal accuracy drives platform-leaderboard visibility and compounds into organic follower growth — is untapped.

The operator is a solo Vietnamese builder with constrained cash resources. Prior plans assumed a US-sole-proprietor or US-LLC structure that introduced both cost (~$200 formation + ~$1,500 legal review) and regulatory overhead (CFTC CTA, SEC IAA, state MTL) inappropriate to the operator's actual jurisdiction.

### Why Now?

- Core engine is ~45% built; validation-gate stories (STORY-019+) land in Sprints 8–9 (Aug 2026) — creating a publishable forward-test track record roughly four months from now.
- **Vietnam formally legalized crypto as property** under the Law on Digital Technology Industry (effective January 1, 2026). Vietnamese freelancers explicitly may receive crypto from foreign platforms.
- 3Commas Marketplace operates a well-documented provider program accepting global sole operators (70/30 revenue split, USDC payouts, no minimum payout threshold, jurisdictional compliance self-certified by provider).

### Impact if Unsolved

- Personal-only CAIMTS continues with no external validation signal beyond operator's own journal.
- The validation gate's forward-tested track record does not translate into any commercial presence or revenue.
- The project remains a personal-hours sink with no revenue pathway.

---

## Target Audience

### Primary "Customer" — The Copy-Trade Platform (B2B)

**3Commas Marketplace (primary).** CAIMTS's immediate customer is 3Commas's Signal Providers program. Success = (a) passing provider onboarding (Vietnamese tax ID + 18+ age + accurate contact info; entity not required), (b) publishing consistently and accurately, (c) climbing the public leaderboard to drive organic follower growth, (d) maintaining reliable signal delivery under 3Commas's ToS.

### End Users — Copy-Trade Subscribers

Retail crypto traders globally who **want auto-execution** rather than community/analysis. 3Commas subscribers, portfolios typically $1k–$50k, strongly performance-motivated, low loyalty (will un-follow instantly on bad months). CAIMTS never interacts with them directly — they are "the platform's users" who copy CAIMTS signals.

### Not Targeted

- Users seeking analytical rationale or community → they're on Discord/Telegram, not copy-trade marketplaces. Deferred to v2.
- Non-platform-aligned channels (direct Discord, Telegram, API for developers, Cornix auto-execution) — all v2+.
- Vietnamese subscribers wanting domestic crypto payments — SBV still prohibits crypto as in-country payment instrument (doesn't affect CAIMTS as provider, but noted).

### User Needs (platform + end-user combined)

1. **Signals in the precise format the platform expects** — exact entry, stop, target(s), position size guidance (copy-trade auto-execution requires precision; ranges don't work).
2. **Timeliness** — platform-ranked providers are penalized for stale signals.
3. **Consistent publishing cadence.**
4. **Accuracy** — the only meaningful moat. Subscribers exit instantly on bad months.

---

## Solution Overview

### Proposed Solution

A new `caimts.publisher_3commas` module reads from the existing signal journal, filters for spot-only signals above a conviction threshold, formats per 3Commas's signal ingestion requirements (mechanics — API vs. UI vs. external-channel — to be resolved during tech-spec), and posts to the operator's 3Commas Marketplace provider profile. 3Commas handles: subscriber billing, subscription management, auto-execution on subscriber exchange accounts, PnL tracking, public provider leaderboard, refunds, subscriber support, and monthly USDC payouts to the operator (70% share, 30% platform commission).

The operator operates under a **Vietnamese hộ kinh doanh registration**, registered at the district DPI office for ~VND 500k (~$20). USDC income is tracked per-payout (USD FMV + VND FMV at receipt date) and reported as personal income (PIT progressive 5–35%, or lump-sum "thuế khoán" under hộ kinh doanh simplified regime).

A minimal provider-profile page (free-tier GitHub Pages) links to the 3Commas provider profile — trust anchor for any external traffic (e.g., X/Twitter).

### Key Features (v1)

- `caimts.publisher_3commas` — reads journal → filters for spot + high-conviction → formats → posts to 3Commas Marketplace.
- **Spot-only signal scope** — product-safety decision (simpler risk profile, lower-leverage subscriber base, cleaner initial track record). Vietnam does not require this for regulatory reasons; Elite futures/perps tier is legally clear but deferred for product reasons.
- **Signal cadence policy** — e.g., max 3 signals/day, min 2/week.
- **Performance parity check** — automated reconciliation of journal outcomes vs. 3Commas-reported PnL.
- **Hộ kinh doanh registration** — completed pre-launch at district DPI; ~VND 500k (~$20); one-time setup.
- **USDC income tracking** — per-payout log with receipt date, USDC amount, USD FMV, VND FMV for Vietnamese PIT filing.
- **Minimal provider-profile page** — GitHub Pages; links to 3Commas profile and shows published performance.

### Value Proposition

CAIMTS as a 3Commas Marketplace provider stands out because (a) it synthesizes **four independent data dimensions** (TA + derivatives + on-chain + sentiment) — most marketplace providers run pure-TA bots, (b) it ships with a documented validation-gate track record (parent brief STORY-019+), and (c) its entry cost to subscribers is simply whatever the platform charges. For the operator: captures 70% of gross subscription revenue in USDC monthly, operates under trivial Vietnamese compliance overhead, no pre-launch legal spend required.

---

## Business Objectives (SMART)

- **Oct 2026:** Complete hộ kinh doanh registration at district DPI (~2 weeks including processing).
- **Nov 2026:** Submit 3Commas Marketplace Provider application after validation-gate completion (STORY-019+).
- **Dec 2026:** Go live on 3Commas Marketplace with first public signals (2–4 week provider approval assumed).
- **Feb 2027 (Month 2–3):** ≥20 platform followers; cumulative revenue approaching ~$500 (≈VND 12M).
- **May 2027 (Month 6):** ≥100 followers; monthly revenue ≥$1k net (~VND 24M).
- **Nov 2027 (Month 12):** ≥300 followers; monthly revenue ≥$3k net (~VND 72M). **Evaluate upgrade from hộ kinh doanh → Công ty TNHH một thành viên** if revenue approaches VND 100M/year threshold where VAT registration + corporate structure become advantageous.
- **Ongoing:** Maintain 3Commas-leaderboard position in top-20% of spot-signal providers.

### Success Metrics

| Metric | Target (Month 3) | Target (Month 6) | Target (Month 12) |
|---|---|---|---|
| Platform followers | 20+ | 100+ | 300+ |
| Monthly net revenue (USD equivalent, post platform cut) | ~$200 | $1k+ | $3k+ |
| Platform-leaderboard percentile (spot) | n/a (new) | top 40% | top 20% |
| Platform-reported win rate (30d) | ≥55% | ≥55% | ≥55% |
| Journal-vs-platform PnL divergence | <5% | <5% | <5% |
| Regulatory actions (provider suspension, tax notice) | 0 | 0 | 0 |
| Vietnamese tax filings up to date | Yes | Yes | Yes |

---

## Scope

### In Scope (Epic 6 v1)

- `caimts.publisher_3commas` module — reads `caimts.journal`, filters for spot + high-conviction, formats per 3Commas signal schema, posts on analyst signal-emission.
- Spot-only scope (BTC, ETH, top-20 market-cap alts).
- Signal cadence policy + throttling.
- Performance-parity reconciliation (journal outcome vs. 3Commas PnL).
- 3Commas Marketplace Provider application (3Commas account, provider-program application, ID verification, Vietnamese tax ID entry if requested, USDC payout address configuration).
- **Hộ kinh doanh registration** (pre-launch) at district DPI; ~VND 500k (~$20); owner's citizen ID + basic business description.
- **USDC income tracking spreadsheet** — per-payout log + FMV conversion for PIT filing.
- Minimal provider-profile page (GitHub Pages) with disclaimer + link to 3Commas profile.
- Annual PIT filing OR quarterly thuế khoán lump-sum under hộ kinh doanh (operator's choice with district tax office).
- Staged approach: single platform (3Commas) for v1.

### Out of Scope (Epic 6 v1)

- US LLC, Wyoming / Delaware entity, W-9, Schedule C — not applicable under Vietnamese jurisdiction.
- Pre-launch US securities attorney — not applicable; optional Vietnamese tax consultation (~$80) if desired.
- CFTC CTA / SEC IAA compliance posture — not applicable; no Vietnamese regulator covers signal providers.
- Discord / Telegram / direct-to-retail community — deferred to v2+.
- Whop / Stripe / direct billing — not on this path.
- Elite archive dashboard / Signal Context Viewer — deferred to v2+ (platform shows PnL natively).
- Intelligence Output Framing Conventions — incompatible with copy-trade auto-execution; deferred to v2+ Discord path.
- Tiered subscription structure (Free / Pro / Elite) — platform sets pricing; no CAIMTS-side tiers in v1.
- Futures / perpetual-swap signals — deferred to v1.5 or v2 for **product-risk reasons** (starting safer). Not a legal blocker under Vietnamese jurisdiction.
- Multi-platform publishing (3Commas + Cornix + Bitsgap) — single platform for v1.
- Vietnamese retail subscribers using crypto as payment domestically — prohibited by SBV; not in scope (subscribers pay 3Commas, not us).
- Upgrade to Công ty TNHH (Vietnamese LLC-equivalent) — deferred to trigger at ~VND 100M/year revenue (~$4k) or liability-risk escalation.

### Future Considerations (v2+)

- **Upgrade to Công ty TNHH một thành viên** (single-member Vietnamese LLC) at ~VND 100M/year revenue threshold or if liability exposure warrants. One-time cost ~VND 1M + ongoing obligations.
- **Futures / perps copy-trade** on 3Commas (no Vietnamese legal blocker; product-risk decision only).
- **Cornix integration** as complementary auto-execution pathway once operator has an independent Telegram/Discord channel.
- **Direct-to-retail Discord community** (the v1.0-draft product); note that this would require rebuilding the billing/community stack and reopening attorney/compliance questions — not a zero-effort reuse.
- **Signal Context Archive Dashboard** — Streamlit-on-Community-Cloud, as scoped in v1.0 draft.
- **Intelligence Output Framing Conventions** — apply only to human-consumed channels.
- **Paid API tier for developers**.
- **Dataset licensing** (12+ months of journal data).

---

## Stakeholders

- **domtu (solo operator, Vietnamese resident)** — Product, engineering, ops. Influence: **High**. Final say on scope, cadence, risk.
- **3Commas Marketplace (primary platform partner)** — Primary B2B customer + billing/execution/payout infrastructure. Influence: **Very High** (platform dependency is the #1 risk). Governed by 3Commas's Signal Providers ToS.
- **Copy-trade subscribers (indirect)** — Interact with CAIMTS only via platform auto-execution. Influence: **Medium** (feedback loop via performance ranking).
- **Vietnamese tax authority (Tổng cục Thuế + district office)** — Recipient of PIT / thuế khoán filings. Influence: **Medium** (compliance baseline under hộ kinh doanh).
- **District DPI (Department of Planning and Investment)** — Issues hộ kinh doanh business license. Influence: **Low** (one-time interaction at registration).
- **Vietnamese tax advisor (optional pre-launch consultation, ~$80)** — Clarifies lump-sum vs. declared PIT election under hộ kinh doanh. Influence: **Low**.

---

## Constraints and Assumptions

### Constraints

- **Solo-builder engineering capacity** — binding constraint; one focused stream.
- **Cash-constrained operator** — keeps total Epic 6 launch cost under ~$50 (hộ kinh doanh ~$20 + optional tax advisor ~$80 ceiling). Any scope requiring more is deferred.
- **Vietnamese jurisdiction** — replaces prior US jurisdictional framing; much simpler regulatory surface for this use case.
- **Validation-gate dependency** — launch cannot precede STORY-019+ completion (~Sprint 8–9, Aug 2026).
- **Zero recurring infrastructure cost**: publisher runs on existing personal hardware or free-tier cloud; 3Commas API is free for providers.
- **Non-commercial parent project constraint** — Epic 6 remains strict addendum; parent foundation docs unchanged.
- **Signals must be copy-trade-compatible** — exact entry, stop, target(s), position size. No range-based or scenario-based outputs in v1.
- **Crypto-as-payment prohibition within Vietnam** — USDC received from 3Commas is held as asset, converted via P2P or licensed exchange when VND is needed; NOT used as a payment instrument inside Vietnam.

### Assumptions

- 3Commas Marketplace accepts Vietnamese sole-operator providers with Vietnamese tax ID + passport-equivalent identity verification (high-confidence from ToS; pending direct support confirmation pre-application).
- 3Commas pays 70% of subscription revenue in USDC monthly to the operator's wallet, with no US-tax-form demands.
- Validation gate (STORY-019+) produces a forward-tested track record ≥55% spot win rate over a 60-day rolling window — minimum bar for 3Commas leaderboard relevance.
- Vietnamese regulatory stance on crypto signal providers remains as it is in April 2026: no signal-provider-specific licensing or registration beyond hộ kinh doanh.
- Ministry of Finance's expected March-2026 guidance on PIT/pilot-regime interaction for foreign-received crypto income does not materially change the freelancer-receives-USDC-abroad path.
- Hộ kinh doanh registration at district DPI completes in ≤2 weeks.

---

## Success Criteria

- **Registration:** hộ kinh doanh issued by district DPI before 3Commas application.
- **Platform acceptance:** 3Commas Marketplace Provider application approved within 30 days of submission.
- **Signal integrity:** within 30 days of live, journal-vs-platform PnL divergence < 5%.
- **Performance:** month-2 platform-reported win rate ≥55%.
- **Growth:** ≥20 platform followers by Month 3; ≥100 by Month 6.
- **Revenue:** ≥$200 USD-equivalent net Month 3; ≥$1k Month 6.
- **Compliance:** zero provider suspension, zero tax-authority notice, all PIT/thuế khoán filings on time.
- **Operational overhead stays ≤5 hrs/week.**

---

## Timeline

| Period | Milestone |
|---|---|
| Now – 2026-05 | BMAD planning for Epic 6 v2.1 continues; dev work on stories 008–018 proceeds unchanged. |
| 2026-06 – 2026-07 | Core analyst MCP ships; signals begin flowing to journal. |
| 2026-08 – 2026-09 | Validation-gate stories (STORY-019+) complete; forward-test track record accumulates. |
| 2026-10 | Dev-story work on Epic 6 v2.1 starts: `caimts.publisher_3commas`, 3Commas integration, performance-parity check. **Hộ kinh doanh registration at district DPI.** Optional consultation with Vietnamese tax advisor. |
| 2026-11 | 3Commas Marketplace Provider application submitted (with Vietnamese tax ID + hộ kinh doanh business license); provider profile page published; USDC wallet address configured as payout destination. |
| 2026-12 | **Provider approval + first live signals on 3Commas Marketplace.** |
| 2027-02 (Month 3) | Target: 20+ followers, $200+ net. |
| 2027-05 (Month 6) | Target: 100+ followers, $1k+ net. |
| 2027-07+ | Decide on v3 direction: add Cornix as complementary auto-execution, OR begin the deferred Discord path. Re-evaluate hộ kinh doanh → Công ty TNHH upgrade if approaching VND 100M/year. |

---

## Risks

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | **Platform dependency / single-vendor risk** — 3Commas changes policy, raises fees, removes provider, or becomes insolvent. | Low-Medium | High | Signal publisher module is abstracted so alternative platforms can be added in v2+; track-record portable. |
| 2 | **3Commas rejects Vietnamese provider** or requires documentation unavailable at sole-operator level. | Low | High | Terms explicitly accommodate individuals globally with self-certified jurisdictional compliance. Pre-application support inquiry mitigates. If rejected: evaluate alternative platforms or accelerate TNHH formation. |
| 3 | **Weak validation-gate track record** — win rate below platform-leaderboard threshold. | Medium | High | Launch is gated on track record; delay application if weak; use delay to iterate analyst prompts. |
| 4 | **Spot-only scope is too narrow** — copy-trade subscribers gravitate to futures providers for leverage. | Medium | Medium | Acceptable: v1 is a validation play. Elite futures tier can ship in v1.5 under the same Vietnamese jurisdiction (no CFTC blocker). |
| 5 | **Signal-format mismatch** — auto-execution requires exact entry/stop/target; journal format may not cleanly produce this. | Medium | Medium | Strict schema validation; reject non-compliant signals from publication. |
| 6 | **Execution slippage** — platform's realized PnL differs from journal's theoretical PnL. | Medium | Medium | Automated reconciliation; disclose divergence; investigate if divergence exceeds 5%. Execution occurs on subscriber's exchange — reflects real-world fills. |
| 7 | **Vietnamese regulatory evolution** — Ministry of Finance's March-2026 guidance, or subsequent policy, imposes new registration / taxation / KYC obligations on foreign-platform freelance crypto income. | Medium | Low-Medium | Monitor MoF guidance monthly; hộ kinh doanh provides a registered baseline that adapts to most new requirements cheaply; optional advisor consultation at each major regulatory update. |
| 8 | **SBV posture shift** — State Bank of Vietnam tightens restrictions on crypto-related service activity. | Low | Medium | SBV's 2026 stance is more permissive than pre-2026; reversal unlikely in the 12-month horizon. If it happens, pause publishing pending advisor guidance. |
| 9 | **USDC-to-VND conversion friction** — P2P channels or licensed Vietnamese exchanges restrict USDC from foreign platforms. | Low-Medium | Low | Multiple conversion paths available (Binance P2P, Remitano, licensed exchange when live under pilot). Keep USDC in wallet if not needed immediately. |
| 10 | **Tax filing error** — incorrect PIT declaration of USDC income or FMV valuation mistake. | Medium | Low-Medium | Simple per-payout spreadsheet; optional end-of-first-year advisor review (~$80); lump-sum thuế khoán is simpler than declared PIT if elected. |
| 11 | **Operator bandwidth** — publishing + monitoring + reconciliation + compliance crowds out core engineering. | Medium | Medium | Cadence throttle; automate all monitoring; target ≤5 hrs/week. |

---

## Out-of-Band Decisions Made During Planning (v2.1)

These are the decisions that downstream BMAD workflows (PRD, architecture, tech-spec) treat as settled:

1. **Jurisdiction:** Vietnam (operator is Vietnamese citizen, resident). All US-jurisdictional considerations are dropped.
2. **Distribution channel (v1):** 3Commas Marketplace Provider Program (primary). Cornix is v2 complement; Bitsgap deprioritized.
3. **Legal structure (v1 launch):** **Hộ kinh doanh** (Vietnamese household business) registered at district DPI pre-launch. Cost ~VND 500k (~$20). Upgrade to Công ty TNHH một thành viên deferred to ~VND 100M/year revenue threshold or liability event.
4. **Pre-launch legal:** No mandatory legal review. Optional Vietnamese tax advisor consultation (~VND 2M / ~$80) at own discretion.
5. **Signal scope (v1):** Spot-only, top-20 market-cap alts. This is a **product-risk decision** (simpler risk profile, safer track-record building), not a regulatory one under Vietnamese jurisdiction. Futures/perps can ship in v1.5 if product decision shifts.
6. **Signal format (v1):** Exact entry / stop / target(s) / position size — the format copy-trade platforms require. Scenario/range framing from v1.0 deferred to v2+ Discord path.
7. **Revenue model:** 3Commas Marketplace subscription — provider sets monthly price; 3Commas collects; provider receives 70% in USDC monthly. No CAIMTS-side tiers.
8. **Tax structure:** Vietnamese PIT under hộ kinh doanh. Per-payout USD/VND FMV logging. Election between progressive PIT and lump-sum thuế khoán at operator's discretion with district tax office. Foreign-received USDC treated as freelance service income at receipt-date FMV.
9. **Deferred from v1.0 draft (to v2+):** Whop, direct Discord/Telegram community, tiered subscriptions (Free/Pro/Elite), Elite archive dashboard, Intelligence Output Framing Conventions, US LLC (not applicable), US attorney review (not applicable).
10. **Launch gate preserved:** Validation-gate stories (STORY-019+) must complete before 3Commas application.
11. **Zero recurring infrastructure cost** preserved: publisher on existing hardware / free-tier cloud; 3Commas API is free for providers; no hosted services in v1.
12. **Within-Vietnam crypto-payment prohibition respected:** USDC is held as asset / converted abroad or via P2P; never used as domestic payment.

---

## Recommended Next Workflow

**Next:** `bmad:prd` — all research is complete; platform + jurisdiction decisions are settled. Proceed directly to PRD.

The PRD should produce a lean Epic 6 PRD (~4–6 stories in scope) covering:

- FRs for `caimts.publisher_3commas` module — inputs, signal schema mapping, 3Commas publication mechanics (API vs. alternative — confirm during tech-spec), retry / rate-limit handling.
- FRs for performance-parity reconciliation (journal outcome vs. platform PnL).
- FRs for provider-profile page (static GitHub Pages site).
- FRs for USDC income-tracking log — per-payout record with USD/VND FMV at receipt date, exportable for PIT filing.
- **NFRs for compliance and bookkeeping** — spot-only enforcement (automated check blocking derivatives-asset signals from publication), signal-format validation, tax-event logging, hộ kinh doanh registration status check.
- Acceptance criteria validating spot-only filter, signal-format correctness, reconciliation accuracy, and tax-log completeness.

**Remaining unknowns (tech-spec phase, not PRD-blocking):**
- 3Commas signal-submission mechanics (API vs. UI vs. external channel) — resolve by reviewing developer docs post-account-creation.
- 3Commas's exact identity-verification requirements for Vietnamese providers — direct support inquiry pre-application.
- 3Commas provider-approval SLA.
- Final March-2026 MoF guidance on foreign-crypto-income PIT interaction with pilot regime.

---

*Generated by BMAD Method v6 — Business Analyst*
*v2.1 revision: ~25 minutes (Vietnamese-jurisdiction pivot; US-regulatory framing fully removed)*
