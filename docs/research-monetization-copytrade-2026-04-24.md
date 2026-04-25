# Research Report: Copy-Trade Platform Options for CAIMTS Epic 6 (v2.0 Pivot)

**Date:** 2026-04-24 (targeted follow-up)
**Epic:** Epic 6 — Commercial Distribution (addendum, v2.0 copy-trade pivot)
**Research Type:** Platform-economics + provider-program requirements
**Parent docs:** [product-brief-monetization-2026-04-24.md (v2.0)](product-brief-monetization-2026-04-24.md), [research-monetization-2026-04-24.md](research-monetization-2026-04-24.md) (v1.0 regulatory research — still authoritative on CFTC/SEC reasoning)

---

## Executive Summary

The brief v2.0 named **Cornix as primary platform** on the assumption that Cornix operates a subscriber marketplace with built-in billing (where Cornix bills subscribers, takes a cut, pays providers). **This assumption was wrong.** Cornix is actually an **auto-execution layer** that requires signal providers to **independently operate their own Telegram/Discord channel with their own subscriber billing** (Stripe, Whop, PayPal, or crypto). Cornix does not solve the direct-to-retail billing / LLC problem the v2.0 pivot was designed around.

**3Commas Marketplace** does operate the model the brief assumed: 3Commas bills subscribers directly, takes 30%, pays providers 70% in USDC monthly, sole-proprietor providers are accepted, no minimum age requirement beyond 18, no explicit entity requirement.

**Corrected recommendation:** Flip the brief's primary platform from **Cornix → 3Commas**. Cornix moves to the "fallback / complement" position — useful as an auto-execution pathway once the provider has its own channel, but not viable as the v1 billing solution for a resource-constrained solo operator.

---

## Research Questions & Answers

### Q1: Does Cornix operate a built-in subscriber marketplace with platform-billed subscriptions?

**Answer: No — this was the faulty assumption.**

Cornix's model, per their docs + provider guides:

1. Signal provider creates a Cornix Signal Provider account.
2. Provider links **their own existing Telegram channel or Discord server** to Cornix.
3. Cornix issues an API key that the provider's channel uses to post signals.
4. Subscribers:
   - Join the provider's channel (paying the provider directly through whatever billing the provider has set up there).
   - Separately subscribe to **Cornix's own plan** ($49.90–$79.90/mo — this goes to Cornix, not the provider).
   - Point their Cornix instance at the provider's channel; Cornix's bot reads signals and auto-executes on the subscriber's exchange account.
5. Cornix's help center explicitly says: *"To join and make a payment, contact the channel admin"* — confirming the provider handles their own subscriber billing outside of Cornix.

**Implication:** Using Cornix as the v1 billing solution **does not work** — the provider still needs a Telegram/Discord channel with independent billing (exactly what v1.0 Whop-Discord model proposed and v2.0 tried to escape).

**Confidence:** High.

### Q2: Does 3Commas Marketplace operate the subscriber-billing model the brief assumed?

**Answer: Yes.**

From the 3Commas Signal Providers Terms of Service (direct source):

- **Billing:** "3Commas collects the Subscribers subscription payments from the Subscribers."
- **Revenue split:** Provider receives **70%**, 3Commas retains **30%** commission.
- **Payout:** Providers request payment by the **27th of each month**; 3Commas pays accumulated balances by the **7th of the following month in USDC**.
- **No minimum payout threshold** stated.
- **Provider requirements:** "at least eighteen (18) years of age" + 3Commas account + submission of provider application.
- **Legal-entity requirement:** Not mandated. Terms accommodate both individuals ("natural persons") and legal entities. Sole proprietors are acceptable.
- **Provider's jurisdictional responsibility:** *"Prior to sign-up, you are solely responsible for ensuring that the use of the service in accordance with these terms and provision of signals in your jurisdiction of residence is permitted by applicable laws."* — Provider self-certifies legality.
- **KYC:** 3Commas may conduct "know your client procedures" but specifics are minimal in the public terms. Standard signup needs email + accurate information.

**Implication:** 3Commas **is** the platform the v2.0 pivot requires. Provider does not need Discord/Telegram channel, does not need separate billing, does not need LLC at v1. Payouts in USDC (so no payment-processor fees on top of the 30% platform cut).

**Confidence:** High — direct from platform's own terms.

### Q3: Does Bitsgap offer a comparable provider/marketplace program?

**Answer: Inconclusive — appears not to be a competitive primary v1 option.**

- Bitsgap's "signals" are third-party analyst signals consumed by Bitsgap's trading-bot users, but there's **no public-facing "become a signal provider" program** in the 3Commas-Marketplace sense.
- Bitsgap primarily monetizes via its own subscription tiers for grid/arbitrage/DCA bots; signals appear to be a feature input, not a provider-payout model.
- Public documentation on Bitsgap provider revenue-share, application process, or payout model is sparse to nonexistent.

**Implication:** Bitsgap is **not** a viable fallback for v1. Drop it from the brief's fallback list. Replace with Cornix (as a secondary / complement once the provider has a channel).

**Confidence:** Medium — based on absence of documentation rather than direct refutation; could warrant direct email inquiry before fully excluding.

### Q4: Does 3Commas impose US-specific requirements or exclusions?

**Answer: No known US exclusion.**

- The Signal Providers Terms of Service apply to all jurisdictions and do not call out US-specific restrictions.
- Provider self-certifies compliance with their jurisdiction of residence.
- 3Commas operates internationally and accepts US-based users on the subscriber side. No public evidence of US provider exclusion.
- Payout currency is USDC — no US-bank-account requirement, no SWIFT friction. This is favorable for a US sole proprietor.
- **Tax reporting:** USDC payouts are income, reportable on US Schedule C. 3Commas may issue 1099-equivalent documentation — the terms don't specify, and US crypto-business tax reporting practice varies. Assume provider is responsible for self-reporting regardless.

**Confidence:** Medium-High (absence of exclusion is not the same as confirmation; a direct 3Commas support query before launch is a prudent pre-launch check).

### Q5: What's the actual provider-economics picture?

**Answer:**

- **Provider subscription pricing** on 3Commas Marketplace varies — providers set their own monthly rate (typical range, per competitor research: $20–$100/mo).
- **Provider net revenue** at, say, $50/mo × 20 subs × 70% share = **$700/mo** at the target for Month 3 in the brief.
- **Payout mechanics** (monthly USDC, low friction) are straightforward for a sole proprietor.
- **No upfront cost** to provider — no application fee, no listing fee, no minimum subscriber count.

**Confidence:** High on structure; variable on dollar figures pending actual pricing decision.

---

## Key Insights

### Insight 1: The v2.0 brief's primary-platform choice was wrong
Cornix is not a billing platform; it's an execution layer bolted onto whatever billing the provider already runs. Choosing Cornix as v1 would reconstruct the LLC + direct-billing problem the pivot was meant to escape.
**Recommendation:** Flip primary to 3Commas. Keep Cornix in the brief but as a **v2 complementary pathway** (once the provider eventually has a Discord/Telegram channel, Cornix can be added as a subscriber-side auto-execution option — but not v1).
**Priority:** High.

### Insight 2: 3Commas economics are attractive for a solo operator
70% revenue share, monthly USDC payout, no minimum threshold, no entity requirement, no upfront cost. Exactly what the pivot was looking for.
**Recommendation:** Lock 3Commas as primary.
**Priority:** High.

### Insight 3: Bitsgap is not a viable fallback
Public documentation does not support Bitsgap as a 3Commas-equivalent provider marketplace.
**Recommendation:** Replace Bitsgap in the brief's fallback list with **Cornix (as complement, not fallback)**. Direct email to Bitsgap support would confirm, but do not block on it — simply deprioritize.
**Priority:** Low-Medium.

### Insight 4: Provider still has full signal-quality accountability
Unchanged from the general copy-trade thesis: auto-execution means bad signals equal real losses equal instant un-subscribes. 3Commas publishes provider stats (win rate, PnL, drawdown); poor performance is publicly visible.
**Recommendation:** No change to the brief's emphasis on validation-gate (STORY-019+) as the launch gate.
**Priority:** High (already baked in).

### Insight 5: US tax handling is unchanged by platform choice
Sole-prop, Schedule C, W-9 if 3Commas requests one. USDC income converted to USD at receipt fair market value for reporting.
**Recommendation:** Include a brief note in the brief that USDC payouts are taxable as ordinary income at receipt date's FMV.
**Priority:** Medium.

---

## Research Gaps

- **Does 3Commas request a W-9 from US providers, and issue 1099s?** Not publicly documented. Direct support inquiry warranted before launch.
- **Actual competitor pricing distribution on 3Commas Marketplace** — the $20–$100 range is an estimate from competitor review sites; the marketplace itself does not publish an aggregate pricing breakdown.
- **3Commas provider-approval timeline.** "Submit an application" is described; actual approval SLA is undocumented.
- **Signal-submission mechanics on 3Commas** — API vs. UI vs. external-channel ingestion is ambiguous in the terms document. Needs review of the developer docs / provider-onboarding docs, ideally after account creation.
- **Bitsgap provider program** — public docs are inadequate; direct email inquiry would clarify.

---

## Sources

- [3Commas — Signal Providers Terms of Service](https://3commas.io/terms-and-conditions-for-marketplace-signallers)
- [3Commas — Marketplace Help Center](https://help.3commas.io/en/collections/3181354-marketplace)
- [Cornix — Signal Integration feature](https://cornix.io/features/signal-integration/)
- [Cornix — How to add the Cornix Trading Bot to your Telegram Channel](https://help.cornix.io/en/articles/5814966-how-to-add-the-cornix-trading-bot-to-your-telegram-channel-and-integrate-with-cornix)
- [Altsignals — Publishing Signals on Cornix: A Step-by-Step Guide](https://altsignals.io/post/publishing-signals-on-cornix)
- [Bitsgap — Platform homepage](https://bitsgap.com/)
- [IRS — Schedule C (sole proprietor tax reporting)](https://www.irs.gov/taxtopics/tc407)

---

## Recommended Next Action

**Update the product brief (v2.0) immediately** to reflect the corrected platform picture:

- **Primary v1 platform:** 3Commas Marketplace (was: Cornix).
- **v2 complementary platform:** Cornix (execution-only; deploy only after a Discord/Telegram channel exists).
- **Fallback v1 platform:** Drop Bitsgap. Consider a direct inquiry to Bitsgap support for confirmation, but deprioritize.
- Add a note on USDC tax treatment.
- Adjust Cornix-specific references in timeline, in-scope, stakeholders sections.

After the brief is corrected: proceed to `bmad:prd`.

---

*Generated by BMAD Method v6 — Creative Intelligence*
*Targeted research duration: ~20 minutes*
