# Research Report: Vietnamese Jurisdiction for CAIMTS Epic 6 (v2.1 Pivot)

**Date:** 2026-04-24
**Epic:** Epic 6 — Commercial Distribution (addendum, v2.1 Vietnamese-jurisdiction pivot)
**Research Type:** Jurisdictional + tax + regulatory
**Parent docs:** [product-brief-monetization-2026-04-24.md](product-brief-monetization-2026-04-24.md), [research-monetization-2026-04-24.md](research-monetization-2026-04-24.md) (US v1.0 — now superseded for jurisdiction), [research-monetization-copytrade-2026-04-24.md](research-monetization-copytrade-2026-04-24.md) (3Commas platform research, still authoritative)

---

## Executive Summary

The operator is a **Vietnamese citizen resident in Vietnam** — not US. This invalidates the entire US-regulatory posture of prior research (CFTC CTA, SEC IAA, state money-transmitter, Wyoming LLC) and replaces it with a materially simpler and cheaper Vietnamese regime.

**Key findings:**
1. **Crypto is legal property in Vietnam** as of January 1, 2026 (Law on Digital Technology Industry, passed June 2025). The long "gray zone" era has ended.
2. **Vietnamese freelancers explicitly may receive crypto from foreign platforms** — including stablecoin (USDC/USDT) payouts — and hold in wallets or convert. This is the critical enabling fact for CAIMTS → 3Commas → USDC flow.
3. **There is no Vietnamese equivalent of CFTC CTA or SEC IAA** for crypto signal providers. Vietnam's new licensing regime (Decision 96/QĐ-BTC, January 2026) targets **trading platforms/exchanges only** — requiring VND 10 trillion (~USD 400M) charter capital and Vietnamese-incorporated entity. **Signal providers are entirely outside this regime.**
4. **Hộ kinh doanh (household business)** registration — the standard Vietnamese vehicle for individual self-employed income — is cheap (~VND 500k, ~$20), flexible, and appropriate for v1. No corporate entity needed until revenue crosses threshold.
5. **Tax treatment:** USDC from 3Commas is foreign-received service income → taxed as regular personal income (progressive PIT, 5–35%). Converting USDC → VND on licensed Vietnamese platforms additionally triggers a 0.1% transaction tax under the pilot regime (Resolution 05/2025/NQ-CP). Foreign conversion/P2P remains outside the pilot's 0.1% withholding.
6. **Within-Vietnam crypto payments remain prohibited.** Receiving USDC abroad is fine; using it to pay for goods/services in Vietnam is not.

**Bottom-line impact on the brief:** LLC-equivalent cost drops from ~$200 to **~$20**. CFTC/SEC/MTL risk disappears. Pre-launch attorney review downgrades from "US securities attorney ~$1,500" to "optional consultation with Vietnamese tax advisor ~VND 2M / ~$80." The entire v2.0 pivot rationale (minimize legal surface) is **more comprehensively achieved under Vietnamese law than it was under US sole-proprietor status.**

---

## Research Questions & Answers

### Q1: Is it legal for a Vietnamese citizen to provide crypto trading signals to a foreign platform?

**Yes.** Providing crypto-related informational or advisory services to a foreign platform is not a regulated activity in Vietnam. The licensing regime established by Decision 96/QĐ-BTC (January 2026) targets crypto-asset trading platforms (exchanges), not informational/signal services. A solo operator publishing signals to 3Commas Marketplace is outside the scope of this licensing regime.

**Confidence:** High.

### Q2: Can a Vietnamese citizen legally receive USDC payouts from a foreign platform like 3Commas?

**Yes.** Multiple sources confirm Vietnamese freelancers are permitted to receive crypto payments from international platforms, retain the crypto in wallets, and convert to VND as needed. The prohibition on crypto as a domestic payment instrument does not prevent receipt of crypto for services rendered to foreign counterparties.

Operational path for CAIMTS:
- 3Commas pays 70% of subscriber revenue in USDC monthly to the operator's wallet.
- Operator holds USDC in wallet, or converts to VND via Vietnamese P2P (Binance P2P, Remitano) or, once licensed Vietnamese exchanges go live under the pilot, directly on-platform.

**Confidence:** High.

### Q3: What entity structure does the operator need in Vietnam?

**Recommended: Hộ kinh doanh (household business / individual business).**

- Simplest legal vehicle for individual self-employed income; widely used by freelancers, small shop owners, online sellers.
- Registration is at the district-level Department of Planning and Investment (DPI) — paperwork-light, fee ~VND 500k (~$20).
- Operates under owner's citizen ID + business license (giấy phép kinh doanh).
- No corporate tax — owner pays personal income tax (PIT) on net income.
- Exempt from VAT below ~VND 100M/year revenue (~$4k); above that, 1–5% flat VAT applies depending on business classification.
- Can be upgraded to Công ty TNHH một thành viên (single-member LLC equivalent) later if revenue warrants it — ~VND 1M formation fee plus annual obligations.

**Alternative (not recommended for v1):** Operate without hộ kinh doanh registration. Technically possible for purely personal income below tax thresholds, but the moment revenue is regular and from a business-like activity, Vietnamese tax authorities treat it as an unregistered business — creating backdated penalties.

**Recommended path:** Register hộ kinh doanh at launch (cost ~$20; no meaningful reason to defer). Upgrade to TNHH only when revenue or liability considerations warrant.

**Confidence:** High.

### Q4: How is the income taxed?

**Two layers, one primary:**

1. **Personal Income Tax (PIT) on receipt — primary.** USDC received from 3Commas is treated as foreign-source service income under current guidance. Progressive PIT rates on annual income:
   - ≤ VND 60M: **5%**
   - 60M–120M: 10%
   - 120M–216M: 15%
   - 216M–384M: 20%
   - 384M–624M: 25%
   - 624M–960M: 30%
   - > 960M: 35%
   - Declared on PIT return; hộ kinh doanh can elect simplified "lump-sum" tax (thuế khoán) set by local tax office.
   - FMV at receipt date converts USDC → VND for the tax base.

2. **0.1% transaction tax on crypto-asset sales — secondary, only applies to transactions on LICENSED Vietnamese platforms under the pilot regime.** Resolution 05/2025/NQ-CP establishes this regime for the five-year pilot; licensed platforms withhold and remit on behalf of the seller. If the operator converts USDC → VND via P2P or a non-licensed foreign exchange, this 0.1% withholding does not apply — only the PIT above.

**Practical tax workflow for CAIMTS v1:**
- Track USDC receipt date + USD/VND FMV per payout (simple spreadsheet).
- At year-end, declare cumulative VND-equivalent income on PIT return OR quarterly lump-sum under thuế khoán.
- If converting USDC via a licensed Vietnamese exchange, 0.1% withheld automatically; otherwise self-declare any gain/loss (though under pilot treatment this is blended into the PIT securities regime — the specifics for foreign income remain in flux).

**Confidence:** Medium-High. The PIT treatment of foreign-received crypto freelance income is clear; the exact interaction between PIT and the pilot 0.1% regime for foreign-originated income is still being clarified in Ministry of Finance guidance (March 2026 regulations expected).

### Q5: What SBV (State Bank of Vietnam) restrictions apply?

**None that materially impede this use case.** SBV's primary restriction — crypto cannot be used as a means of payment within Vietnam — applies to using crypto *as a payment instrument* in the domestic economy. Receiving crypto from a foreign platform for services rendered, holding it in a wallet, and converting it to VND for personal use (including via P2P or licensed exchange under the pilot) is not prohibited.

SBV does not directly regulate individual signal providers. SBV's regulatory attention in the 2026 regime is focused on licensed exchanges and coordination with MoF / SSC / MPS on the licensing pilot.

**Confidence:** High.

### Q6: Does 3Commas accept Vietnamese providers?

**Almost certainly yes, but requires direct confirmation pre-application.**

- 3Commas Signal Providers Terms of Service make provider jurisdictional legality the provider's own responsibility ("you are solely responsible for ensuring that the use of the service in accordance with these terms and provision of signals in your jurisdiction of residence is permitted by applicable laws"). There is no public US-only or exclusion list.
- 3Commas operates globally and serves Asian markets.
- **Unknown:** whether 3Commas requires Vietnamese-specific tax documentation (Vietnamese tax ID is a 10-digit number issued by the tax authority — will need to provide if requested), or whether US-style W-9 equivalents are demanded. Direct support inquiry before application is prudent.

**Confidence:** Medium-High.

---

## Key Insights

### Insight 1: Vietnam is a materially simpler jurisdiction for this use case than the US
- No CFTC CTA equivalent → derivatives signals not a regulatory trap
- No SEC IAA equivalent → no publisher-exemption gymnastics
- No state money-transmitter equivalent → no 50-state compliance matrix
- Vietnamese crypto signal providers are not separately regulated
- Entity formation ~$20 (hộ kinh doanh) vs ~$200 (Wyoming LLC)
- No pre-launch US-attorney review needed (~$1,500 saved)
**Implication:** Much of the prior brief's "defer LLC until $1k MRR" logic becomes moot — register hộ kinh doanh day-one, it's trivially cheap.
**Priority:** High.

### Insight 2: Elite tier (futures/perps) is legally easier to ship in Vietnam
- CFTC CTA was the blocker for US derivatives copy-trade (the v1 brief deferred Elite to v2 pending LLC + CTA eval). That entire blocker is Vietnamese-jurisdiction-irrelevant.
- Vietnamese regulations do not distinguish between spot vs derivatives for signal-provider purposes.
- 3Commas itself supports both spot and futures copy-trade.
**Implication:** The spot-only constraint in v1 was US-regulatory. Under Vietnamese jurisdiction, spot-or-derivatives is now a business/positioning choice, not a regulatory one. Spot-only is still recommended as v1 starting point (simpler, lower-leverage subscriber base, safer track-record-building), but not forced by law.
**Priority:** Medium. (Keep spot-only for v1 as a product-risk decision; Elite futures tier can join v1.5–v2 without compliance gymnastics.)

### Insight 3: Register hộ kinh doanh at launch, not later
- Cost is negligible (~$20 + small annual lump-sum tax).
- Provides clean tax-reporting posture from day one.
- Avoids backdated-penalty risk from unregistered business activity.
- 3Commas may request Vietnamese tax ID → having hộ kinh doanh registered makes this trivial.
**Implication:** Drop the "defer LLC to Month 3 / $1k MRR" trigger from the brief — it was US-LLC-cost-motivated and no longer applies.
**Priority:** High.

### Insight 4: Maintain simple USDC accounting from day one
- Every 3Commas payout: record date, amount in USDC, USD FMV, VND FMV at receipt.
- Quarterly reconciliation for PIT filing.
- Keeps Vietnamese tax-authority exposure minimal if inspected.
**Implication:** Add a lightweight accounting requirement to the PRD (e.g., auto-log each confirmed payout + FMV lookup).
**Priority:** Medium.

### Insight 5: Resolve 3Commas Vietnamese-provider specifics pre-application
- Confirm platform accepts Vietnamese tax ID for payout routing.
- Confirm W-9 is not demanded (it would be inappropriate for a Vietnamese citizen).
- Confirm USDC payout can be routed to a wallet address the operator controls.
- Pre-application email/ticket to 3Commas support is prudent ~30 days before submission.
**Priority:** Medium-High (blocking for application but not for PRD).

### Insight 6: Vietnamese regulatory trajectory favors this path
- January 2026 legislation moves crypto from "gray" to "legal property."
- Pilot regime (Resolution 05, Decision 96) creates clearer tax infrastructure.
- Authorities are now actively building compliance rails — unregistered providers look worse relative to registered ones over time.
**Implication:** The brief's stance should be "register, comply, stay lightweight" rather than "minimize legal surface via avoidance."
**Priority:** Medium.

---

## Research Gaps

- **3Commas' specific requirements for Vietnamese providers** — direct support inquiry needed.
- **Ministry of Finance guidance on foreign-received crypto income under the pilot** — March 2026 regulations are promised; may clarify interaction between PIT and the 0.1% regime.
- **Practical hộ kinh doanh registration procedure** — district-level DPI office workflow; straightforward but specific to operator's district.
- **Vietnamese-language ToS considerations for subscribers** — 3Commas subscribers interact with the platform's ToS, not the operator's, so this is likely moot, but worth confirming.

---

## Sources

- [Vietnam Briefing — Licensing Regime for Cryptocurrency Exchanges](https://www.vietnam-briefing.com/news/vietnam-licensing-regime-cryptocurrency-exchanges-digital-economy.html/)
- [Watson Farley & Williams — Landmark Legislation Regulates Digital Assets in Vietnam](https://www.wfw.com/articles/landmark-legislation-regulates-digital-assets-in-vietnam/)
- [Acclime Vietnam — Vietnam's Crypto Pilot: A cautious green light](https://vietnam.acclime.com/news-insights/vietnams-crypto-pilot-a-cautious-green-light/)
- [PwC Vietnam — Cryptocurrencies: Legal Framework and Market Outlook](https://www.pwc.com/vn/en/publications/vietnam-publications/vietnam-cryptocurrencies.html)
- [Viet An Law — Legal framework for cryptocurrency in Vietnam](https://vietanlaw.com/legal-framework-for-cryptocurrency-in-vietnam/)
- [Kryptos — Vietnam Crypto Tax Guide 2026](https://kryptos.io/guides/vietnam-crypto-tax-guide)
- [Tiger Research — How is Crypto Tax in Vietnam?](https://reports.tiger-research.com/p/vietnam-crypto-tax-eng)
- [Transfi — How Freelancers Accept Crypto Payments in Vietnam](https://www.transfi.com/blog/how-freelancers-accept-crypto-payments-in-vietnam)
- [Transfi — How Vietnamese Freelancers Can Receive USD Payments via Stablecoins](https://www.transfi.com/blog/how-vietnamese-freelancers-can-receive-usd-payments-via-stablecoins)
- [Conventus Law — Vietnam's Crypto Regulations: From Ambiguity to Restrictive Framework in 2026](https://conventuslaw.com/special-report/vietnams-crypto-regulations-from-ambiguity-to-restrictive-framework-in-2026/)
- [Lexology — Vietnam Begins Accepting License Applications for Crypto Asset Trading Platforms](https://www.lexology.com/library/detail.aspx?g=80be462b-a8e1-4dbd-95bf-387e3e0bd147)
- [Blockhead — Vietnam Proposes 0.1% Tax on Cryptocurrency Transactions](https://www.blockhead.co/2026/02/09/vietnam-proposes-0-1-tax-on-cryptocurrency-transactions/)
- [3Commas — Signal Providers Terms of Service](https://3commas.io/terms-and-conditions-for-marketplace-signallers)

---

## Recommended Next Action

**Update the product brief (v2.1)** to reflect Vietnamese jurisdiction:

- Replace all US-jurisdiction references (CFTC, SEC, MTL, Wyoming LLC, W-9, Schedule C) with Vietnamese equivalents.
- Change entity structure from "sole proprietorship with LLC-trigger" to "hộ kinh doanh registered at launch; optional upgrade to Công ty TNHH at ≥VND 100M/year revenue."
- Drop the "spot-only as regulatory posture" framing (keep spot-only as v1 product-risk choice, not compliance choice).
- Remove CFTC/SEC risks from the risk table; add Vietnamese-regulatory-evolution risk.
- Adjust budget: entity formation ~$20 (not $200), pre-launch legal ~$80 optional (not $1,500 required).
- Add pre-application 3Commas support inquiry to confirm Vietnamese-provider acceptance.
- Update tax-workflow assumptions accordingly.

Then proceed to `bmad:prd`.

---

*Generated by BMAD Method v6 — Creative Intelligence*
*Targeted Vietnamese-jurisdiction research duration: ~25 minutes*
