# Research Report: CAIMTS Monetization — US Jurisdiction, Discord/Telegram v1

**Date:** 2026-04-24
**Epic:** Epic 6 — Commercial Distribution (addendum)
**Research Type:** Mixed (competitive + platform economics + US regulatory)
**Parent brainstorm:** [docs/brainstorm-monetization-2026-04-24.md](brainstorm-monetization-2026-04-24.md)
**Jurisdiction scope:** United States (operating entity)
**V1 channel scope:** Paid Discord and/or paid Telegram community

> **⚠ Status note (2026-04-24 revision):** This research was scoped to the Discord/Whop/LLC path originally chosen in the product-brief v1.0 draft. The brief was subsequently **pivoted to v2.0** — copy-trade platform integration (Cornix primary), spot-only, sole-proprietor launch, LLC deferred. The CFTC/SEC/regulatory findings in this document remain authoritative reference (spot-only avoids CFTC CTA, *Lowe v. SEC* publisher exemption rationale, etc.) but the **"Top recommendation"** and **"Pricing"** sections are **superseded** by the pivoted brief at [docs/product-brief-monetization-2026-04-24.md](product-brief-monetization-2026-04-24.md). A targeted follow-up research pass on Cornix/3Commas/Bitsgap is the recommended next BMAD step under v2.0.

---

## Executive Summary

The market is real and priced — US Discord/Telegram crypto signal communities charge **$39–$199/month** (commonly ~$99) with yearly discounts, and the top product category on Whop earns an average **$7,248/month per product**. Platform infrastructure is commoditized: **Whop** (5.7% + $0.30 per sale for self-referred users; 30% split on Whop-Discovery-referred users) and **Telegram Stars** (100% to creator) make billing and access-gating a solved problem.

The single largest constraint for a US-based operator is regulatory classification. The research surfaced a **decisive structural lever**: CFTC CTA jurisdiction covers **commodity interests** (futures, options, swaps, perpetual swaps) but **not spot crypto**. If CAIMTS v1 signals are scoped strictly to spot execution — even if they use derivatives data (funding, OI) as an input *context* — CFTC CTA registration likely does not apply. The SEC Investment Advisers Act "publisher exemption" (*Lowe v. SEC* 1985) gives a second structural defence: standardized, impersonal, bona-fide, regularly-circulated advice is First-Amendment-protected. A subscription-only Discord channel delivering **personalized or interactive** signals on **perpetual swaps** is the explicit example of activity that triggers CTA registration. CAIMTS v1 should therefore be designed to avoid both.

Money-transmitter licensing does not apply to signal-only services (no customer funds are held); this concern only arises if CAIMTS starts handling subscriber payments directly — which Whop / Stripe / Telegram Stars all externalize.

**Top recommendation:** Scope v1 to **Whop-hosted Discord + spot-only signals**, under a US LLC, with a bona-fide educational framing, standardized (one-to-many) signal delivery, no perpetuals/futures recommendations, and an explicit ToS exclusion of personalized advice. This is the configuration with the lowest regulatory exposure that still captures the validated market demand.

### Key findings
1. **CFTC CTA rules don't apply to spot-only signals** — scoping v1 to spot crypto removes the biggest registration risk.
2. **The SEC publisher exemption protects standardized, impersonal newsletter-style advice** — but breaks the moment you provide personalized advice or become "personally interactive."
3. **Whop is the dominant billing/gating layer for crypto Discords** — 5.7% + 30¢ total fees, Telegram Stars is 0% to creator but US platform risk is higher for finance-adjacent content.
4. **Pricing benchmark:** Start at $49–$99/month, target $7k/month per product based on market average.
5. **No money-transmitter license required** if payments are handled by Whop/Stripe/Telegram Stars.

---

## Research Questions & Answers

### Q1: Who are the top US-based Discord/Telegram crypto signal providers, and how are they structured?

**Answer (High confidence):** A mature market exists with clear pricing tiers. Representative providers (sourced from Whop's own top-10 list and independent review sites):

| Provider | Channel | Monthly | Annual | Notes |
|---|---|---|---|---|
| Cracking Crypto | Discord | $150 | $1,800 | 7-day money-back; $10k lifetime tier |
| Axion Crypto-Community | Discord | $39 | $375 | Low entry, high volume |
| Kaizen | Discord | $199 (Platinum) | — | Free chat tier at $7/week |
| Shocked | Discord | $100 (fiat) / $150 (crypto) | — | Separates "Education Only" ($99) from signals |
| Champs Only | Discord | $150 | $1,111 | Single-tier simplicity |
| Fat Pig Signals | Telegram | ~$50–$70 | — | Free tier for funnel |
| RAVEN Signals Pro | Telegram | $89 | $279 lifetime | Lifetime deal strategy |
| AltSignals | Telegram | $66 | — | — |

**Common structural patterns:**
- All use **educational framing** ("this is not financial advice") in their landing pages and ToS.
- Most offer a **free tier** (delayed signals, educational content, or limited channels) for funnel / SEO.
- Whop-hosted providers use Whop for billing + Discord access gating — this is the market-standard infra.
- Annual plans price at ~7–10× monthly (20–25% discount vs paying month-by-month).

**Confidence:** High. Market exists; pricing is validated.

---

### Q2: What are the economics of Whop vs Stripe vs Discord native vs Telegram Stars?

**Answer (High confidence):**

| Platform | Take rate | Notes | Fit for v1 |
|---|---|---|---|
| **Whop (self-referred)** | **5.7% + $0.30 per sale** (2.7% + $0.30 processing + 3% platform) | Handles Discord/Telegram access-gating automatically, built-in affiliate program (default 30% recurring), AML/KYC handled by Whop. Tether invested $200M at $1.6B valuation Feb 2026 — platform is here to stay. | **Best fit** for v1. Zero custom billing infra. |
| Whop (Discover-referred) | 30% of sale | Only applies if a user arrives *through* Whop's marketplace discovery. Voluntary trade-off for acquisition. | Opt-in channel; use selectively. |
| **Stripe (direct)** | 2.9% + $0.30 | Requires custom Discord bot for access-gating, custom dashboard, custom affiliate logic. More work, ~3 points cheaper. | Consider for v2 if volume warrants. |
| **Discord native monetization** | ~10% (15% Server Subscriptions minus Discord's cut of shared revenue) | Baked into Discord; no external platform. Requires approval; platform has historically been restrictive about crypto content in its monetization program. | Not recommended — platform policy risk. |
| **Telegram Stars** | **0% to creator** | 100% of Stars go to channel owner. No platform revenue cut. Can convert to Toncoin or use for subsidized ads. No minimum follower threshold. | **Best economics**, but see platform-risk note below. |

**Secondary findings:**
- Whop processed >$100M/month in 2026 with 14M users — infrastructure is battle-tested.
- Crypto signals are the **highest-ARPU category on Whop** ($7,248/mo avg per product), which is consistent with validating a premium price.
- Telegram paid subscriptions for actionable content (signals, job leads) commonly price at 1,000+ Stars/month (~$13+). Crypto signal channels on Telegram price $50–$150/month via external billing or Stars equivalent.

**Confidence:** High.

---

### Q3: Does selling crypto signals via paid Discord/Telegram to US persons trigger CFTC, SEC, or state MTL registration?

**Answer (Medium-High confidence — legal review recommended before paid launch):**

This is the most important question in the research and has three sub-parts.

#### Q3a: CFTC Commodity Trading Advisor (CTA) registration

**Triggered only for advice about "commodity interests":** futures contracts, options contracts, swaps, perpetual swaps, and certain leveraged retail commodity transactions. **Does NOT cover spot crypto** in the absence of leverage, margin, or financing.

**Explicit triggering example (from Kelman PLLC analysis):** "Hosting a subscription-only Discord channel where members receive algorithmic trading signals for perpetual swaps" *does* require CTA registration.

**Available exemptions:**

1. **Rule 4.14(a)(9) Media exemption** — exempts CTAs whose advice is delivered via "newsletters, prerecorded telephone newslines, Internet web sites, and non-customized computer software," provided the advice is **standardized and not personally interactive**. Key loss-of-exemption risk: providing advice through "face-to-face conversations, telephone conversations, or electronic mail exchanges between individuals." A Discord channel where operators **answer member DMs with tailored advice** likely loses this exemption.

2. **Rule 4.14(a)(5) Publisher exemption** — more restrictive; requires the CTA to be engaged primarily in publishing.

3. **De minimis exemption (Rule 4.14)** — available if the CTA advises fewer than 15 persons in any 12-month period, does not hold itself out publicly as a CTA, and the CTA activity is not the primary business. Not useful for a paid Discord with growth ambitions.

**Practical implication for CAIMTS v1:**
- If v1 signals recommend **spot execution only** → CFTC CTA jurisdiction doesn't apply.
- If v1 signals recommend **futures/perps** → operator needs Rule 4.14(a)(9) media exemption → requires strictly standardized (one-to-many broadcast) delivery, no personalized DMs with advice, no customized computer software.
- Mixed approach: send spot recommendations to the main broadcast channel; derivatives data is shown only as context/analysis, never as an actionable trade recommendation.

#### Q3b: SEC Investment Advisers Act (IAA) registration

**Triggered for advice about securities.** Crypto classification (commodity vs security) is asset-specific — BTC and ETH are widely treated as commodities; many altcoins' status is contested (the SEC has brought cases on XRP, LUNA, and others; outcomes vary).

**The "publisher exemption"** (Investment Advisers Act Section 202(a)(11)(D), interpreted by Supreme Court in *Lowe v. SEC*, 472 U.S. 181 (1985)) excludes from the Adviser definition "the publisher of any bona fide newspaper, news magazine or business or financial publication of general and regular circulation." **Three-part test:**

1. **Impersonal** — advice is not tailored to individual clients' circumstances.
2. **Bona fide** — genuine publication with disinterested commentary, not promotional/"tout" material.
3. **Regular circulation** — published on a consistent schedule, not driven by event-specific issuance.

**Practical implication for CAIMTS v1:**
- Designing signals as **standardized, regularly-scheduled, broadcast-only** (no per-subscriber customization) fits all three prongs.
- The publisher exemption is a **First Amendment-rooted defence**, stronger than a regulatory carve-out — but it evaporates if the publisher starts providing personalized advice, event-chasing, or promoting specific tokens for undisclosed compensation (the "tout" trap).
- **Risk zone:** signals that include token-specific recommendations during IPO/airdrop windows can look like promotional "touts"; this is exactly the pattern regulators prosecute.

#### Q3c: State Money Transmitter License (MTL)

**Not triggered by signal-only services.** MTL applies to businesses that transmit or hold customer funds. A signal provider that uses Whop / Stripe / Telegram Stars for billing **never custodies subscriber funds** and is outside the MTL regime.

**Caveat:** Becomes relevant if CAIMTS expands to copy-trading infrastructure that routes trades through custodial accounts, or if it accepts crypto payment directly and holds it on behalf of users.

**Confidence:** Medium-High on structure, but the exact line between "educational broadcast" and "CTA/IA activity" is fact-specific and has been tightened by recent CFTC crypto-KOL enforcement. Retain a securities attorney for final ToS review before paid launch.

---

### Q4: What legal structures and disclosures do existing providers use?

**Answer (High confidence):**

**Entity structure:**
- Most US signal providers operate as **LLCs** (Wyoming and Delaware most common — Wyoming for low franchise tax + strong charging-order protection; Delaware for legal familiarity).
- Single-member LLC with pass-through tax treatment is the standard solo-operator setup.

**Standard ToS / disclaimer components (from surveyed providers):**
1. **"For informational and educational purposes only"** — the opening line on virtually every legitimate provider's site.
2. **"Not financial / investment / legal / tax advice"** — explicit negation of each regulated advisory category.
3. **"Not a qualified licensed investment advisor / broker / dealer"** — affirmative statement of non-registration.
4. **Risk disclosure:** "Trading cryptocurrency involves substantial risk of loss. Do not trade with money you cannot afford to lose."
5. **No-guarantees:** "We make no guarantees regarding profits or returns. Past performance is not indicative of future results."
6. **Consult-a-professional:** "When in doubt, consult a qualified financial advisor."
7. **No-personalization clause:** (less universal) "Our signals are standardized and not tailored to any individual subscriber's financial situation, objectives, or risk tolerance."

**Best-practice additions for CAIMTS:**
- **Explicit scope statement** — "Signals cover spot crypto markets only. We do not provide advice on futures, options, swaps, or leveraged derivatives."
- **Jurisdiction clause** — state which jurisdictions subscribers are *excluded* from if relevant (e.g., if you want to geofence NY given BitLicense overhang).
- **Arbitration + class-action waiver** — standard for consumer subscriptions.

**Confidence:** High.

---

### Q5: What are the platform-specific risks for Discord vs Telegram?

**Answer (Medium confidence):**

**Discord:**
- Community Guidelines require compliance with "applicable laws, rules, and regulations" — a loaded clause for crypto signal services.
- Monetization Policy is more restrictive than the general ToS and has historically excluded some crypto content; running paid access via Whop (external billing) side-steps the Monetization Policy entirely.
- Paid crypto signal Discords operate openly and at scale → policy risk is present but not existential.

**Telegram:**
- Historically the most permissive platform for crypto content.
- Telegram Stars (native paid subscriptions) launched 2024–2025 and give creators 100% revenue share → strong economic moat vs Whop.
- **Platform risk:** US regulatory pressure on Telegram increased post-Durov detainment (2024); content moderation policies are in flux. For a US operator, Telegram's reputation for weak moderation can be a trust negative with premium subscribers.

**Confidence:** Medium.

---

## Competitive Feature & Pricing Matrix

| Provider | Channel | Entry | Premium | Free tier | Billing | Regulatory framing |
|---|---|---|---|---|---|---|
| Axion | Discord | $39/mo | $375/yr | Yes | Whop | Educational |
| Kaizen | Discord | $7/wk chat | $199/mo Platinum | Yes | Whop | Educational |
| Cracking Crypto | Discord | $150/mo | $10k lifetime | 7-day MBG | Whop | Educational |
| Shocked | Discord | $40/wk | $100/mo | Education-only $99 | Whop/crypto | Educational |
| Champs Only | Discord | $150/mo | $1,111/yr | No | Whop | Educational |
| AltSignals | Telegram | $66/mo | — | Yes | External | Educational |
| Fat Pig Signals | Telegram | $50–70/mo | — | Yes | External | Educational |
| RAVEN Signals Pro | Telegram | $89/mo | $279 lifetime | Yes | External | Educational |
| **CAIMTS (proposed)** | **Discord** | **$49–$99/mo** | **$499/yr** | **Delayed digest** | **Whop** | **Educational, spot-only** |

---

## Key Insights

### Insight 1: Spot-only scoping is a regulatory force-multiplier
**Finding:** CFTC CTA jurisdiction attaches to commodity interests (futures, perps, options), not spot crypto. If v1 signals recommend only spot execution, the entire CFTC registration question disappears — even if CAIMTS uses derivatives data (funding, OI, liquidations) as an *input signal* internally.
**Implication:** Design the signal schema for v1 to emit *only* spot entry/exit/stop recommendations. Derivatives data stays internal as conviction weighting. This turns a binary regulatory risk into a non-issue.
**Recommendation:** The PRD should contain an explicit functional requirement: "Commercial signals published through Epic 6 distribution channels MUST be for spot-market execution only; derivatives recommendations are out of scope for v1." This also protects the existing non-commercial personal-use journal, which can still generate derivatives ideas for the operator's own use.
**Priority:** High.

### Insight 2: "Standardized broadcast only" is the design constraint that keeps the publisher exemption alive
**Finding:** The *Lowe v. SEC* three-part test and the CFTC Rule 4.14(a)(9) media exemption both hinge on advice being impersonal and standardized. The exemption collapses the moment the operator answers DMs with tailored advice or offers personalized strategy.
**Implication:** The Discord bot must publish signals as a **one-to-many broadcast**. No "trade ideas for my portfolio" DM interactions. Community chat is fine; personal advice is not.
**Recommendation:** Bake a "no personalized advice" rule into the ToS, the community guidelines, and the bot's design. Consider a chat-channel bot that auto-responds to personalization requests with a canned "we can't tailor advice to individual situations — signals are for general education only" reply.
**Priority:** High.

### Insight 3: Whop is the correct v1 billing + access-gating layer
**Finding:** Whop takes 5.7% + $0.30 total fees for self-referred sales, handles Discord access automatically, includes an affiliate program, and hosts the dominant crypto signal marketplace. The infra is a solved problem.
**Implication:** Building custom billing + Discord gating in v1 is wasted engineering. The savings from going direct to Stripe (2.9% vs 5.7%) are not worth the infra cost for a solo builder at launch scale.
**Recommendation:** Use Whop for v1. Revisit Stripe-direct only if MRR exceeds ~$5k/month, at which point the ~3-point savings offsets the custom-infra cost.
**Priority:** High.

### Insight 4: Price at $49–$99/month entry, $499/year, with a free delayed-digest tier
**Finding:** Market clearing price for Discord crypto signals is $39–$199/mo, with most successful products at ~$99/mo. Annual is standard at ~7–10× monthly. Free-tier funnels are nearly universal.
**Implication:** Entering above $150/mo requires established track record; entering below $49/mo signals low quality. $49 (intro) / $99 (standard) / $499 (annual) is the conventional band.
**Recommendation:** Launch pricing at $99/mo (or $49 founder's-tier for first 100 subs), $499/year. Free delayed-digest tier (24-hour-old signals + news-MCP summaries from STORY-005) for funnel and SEO. Annual gets 15% discount for simplicity.
**Priority:** Medium (price is fine-tunable post-launch).

### Insight 5: Track record is legally the moat, not just marketing
**Finding:** Across every regulatory framework surveyed, "bona fide" status partly hinges on not being a promotional "tout." Credible, backtested, forward-tested track records are both the commercial moat and part of the legal defence that the service is a "genuine publication" rather than promotional material.
**Implication:** The sprint plan's validation-gate stories (STORY-019+) are structurally on the critical path to paid launch — not just a nice-to-have.
**Recommendation:** Make validation-gate completion (STORY-019+) an explicit pre-launch gate in the PRD. The monetization epic's dev-story work can proceed in parallel (publisher module, Discord bot, Whop integration), but **paid enrollment must not open until validation-gate signals are published**.
**Priority:** High.

### Insight 6: Use Whop, skip Telegram for v1
**Finding:** Telegram Stars pays 100% to creator, but Telegram's moderation reputation, post-Durov US regulatory sensitivity, and weaker retention make it weaker first channel for a US-based operator. Discord + Whop is the proven formula.
**Implication:** Opening two channels at launch triples operational load without proportional revenue.
**Recommendation:** Ship Discord-via-Whop in v1. Evaluate Telegram in v2 after Discord product-market fit is proven.
**Priority:** Medium.

### Insight 7: The news-MCP (STORY-005) is the free-tier anchor
**Finding:** Every successful paid signal Discord/Telegram has a free tier that hooks users. CAIMTS has STORY-005 (News & Sentiment MCP) already built, which naturally produces a daily digest that's valuable standalone.
**Implication:** The free tier exists at near-zero engineering cost.
**Recommendation:** v1 free tier = "Daily crypto market briefing" generated from news-MCP output + a 24-hour-delayed version of the spot signals. Paid tier = real-time signals + community access.
**Priority:** Medium.

### Insight 8: Entity formation is fast and cheap — do it before the first paid subscriber
**Finding:** US LLC formation is $150–$500 per state (Wyoming ~$100–$200/year annual fee); operating agreements and minimum ToS are template-ready.
**Implication:** There's no engineering or product reason to defer entity formation.
**Recommendation:** Before any paid launch: (a) form a Wyoming or Delaware LLC, (b) run the ToS / disclaimer language past a securities attorney for ~2 hours of review ($600–$1,500), (c) open a business bank account (or Mercury/Relay), (d) connect Whop to the LLC.
**Priority:** High (but blocked on validation-gate completion — so schedule for late Q3 2026 per the existing sprint plan).

---

## Recommendations

### Immediate (before next BMAD workflow — product-brief)
1. **Lock v1 scope** to: (a) spot-only signals, (b) Whop-hosted Discord, (c) standardized broadcast delivery, (d) free tier from news-MCP + delayed signals, (e) paid tier $99/mo or $499/year.
2. **Confirm with user** that spot-only v1 signal scope is acceptable (derivatives stay for personal journal use).
3. **Flag validation-gate (STORY-019+) as a launch-blocker** in the PRD.

### Short-term (1–3 months, during PRD → architecture → tech-spec)
1. Draft ToS / disclaimer language using surveyed-provider templates; plan ~$1,500 for attorney review before launch.
2. Design the Discord bot to enforce broadcast-only delivery (no DM advice; automated canned reply for personalization requests).
3. Design a track-record page that auto-publishes from the validation gate's output.

### Long-term (post-v1 launch)
1. Revisit Telegram channel once Discord has product-market fit.
2. Revisit paid API tier (developer audience) as a higher-ARPU, lower-support-load extension.
3. Revisit tiered structure (Pro / Elite copy-trade) after ≥6 months of MRR data.
4. Keep CFTC and SEC enforcement actions in review — crypto-KOL enforcement is actively evolving.

---

## Research Gaps

Items that require domain experts, not more web research:

- **Token-specific status** (security vs commodity) for the specific assets CAIMTS signals. Legal opinion recommended if signaling anything beyond BTC/ETH.
- **Current CFTC crypto-KOL enforcement priorities** (2026 updates) — retain counsel for a one-hour brief before launch.
- **Tax treatment** of Whop payouts to a US LLC — standard 1099 / K-1 questions for the accountant.
- **Willingness-to-pay validation** specific to CAIMTS positioning — best addressed via a pre-launch landing page + waitlist rather than more research.

---

## Sources

- [Tradersunion — Best Crypto Signals in Discord](https://tradersunion.com/interesting-articles/best-crypto-signals-top-8-free-providers/in-discord/)
- [Whop — Top 26 Best Crypto Trading Discord Servers (April 2026)](https://whop.com/blog/best-crypto-discord-servers/)
- [Whop — Top 10 Crypto Trading Whops 2026](https://whop.com/blog/crypto-trading-whops/)
- [Ruzuku — Whop Pricing 2026: Fees, Hidden Costs](https://www.ruzuku.com/learn/articles/whop-pricing)
- [Whop Docs — Fees](https://docs.whop.com/fees)
- [Whop Trends — How to Make Money on Whop 2026](https://whoptrends.com/blog/how-to-make-money-on-whop-2026)
- [Sacra — Whop revenue, valuation & funding](https://sacra.com/c/whop/)
- [Kelman PLLC — Are You a Commodity Trading Advisor? Crypto KOLs at Risk](https://kelman.law/are-you-a-commodity-trading-advisor-crypto-kols-at-risk/)
- [Kelman PLLC — Navigating CFTC Regulations for Crypto Funds](https://kelman.law/navigating-cftc-regulations-for-crypto-funds/)
- [CFTC — Exemption from Registration as a Commodity Trading Advisor](https://www.federalregister.gov/documents/2000/03/10/00-5823/exemption-from-registration-as-a-commodity-trading-advisor)
- [17 CFR § 4.14 — Exemption from registration as a commodity trading advisor (Cornell LII)](https://www.law.cornell.edu/cfr/text/17/4.14)
- [Lowe v. SEC, 472 U.S. 181 (1985) — Justia](https://supreme.justia.com/cases/federal/us/472/181/)
- [Jacko Law Group — Newsletter Filing Guide](https://jackolg.com/insights/extra-extra-read-all-about-it-guidance-on-registration-requirement-for-publishers-of-newsletters/)
- [Greenberg Traurig — No Need for Seeking Alpha to Seek Registration](https://www.gtlaw.com/en/insights/2024/8/no-need-for-seeking-alpha-to-seek-registration)
- [Wilson Sonsini — SEC Regulation of Information Providers](https://www.wsgr.com/en/insights/informationor-advice-sec-regulation-of-information-providers-may-expand-to-include-providers-of-innovative-investment-analytics.html)
- [Kelman PLLC — Money Transmitter Licensing for U.S. Crypto Companies](https://kelman.law/money-transmitter-licensing-for-u-s-crypto-companies/)
- [Telegram — Super Channels, Star Reactions and Subscriptions](https://telegram.org/blog/superchannels-star-reactions-subscriptions)
- [Telegram — TOS for Content Creators](https://telegram.org/tos/content-creator-rewards)
- [Discord — Terms of Service](https://discord.com/terms)
- [Discord — Community Guidelines](https://discord.com/guidelines)
- [CryptoSignalApp — Terms of Service (disclaimer pattern example)](https://www.cryptosignalapp.com/terms)
- [Crypto Signal Scanner — Disclaimer (disclaimer pattern example)](https://cryptosignalscanner.com/disclaimer/)

---

## Recommended Next Workflow

**Next:** `bmad:product-brief` for the Epic 6 monetization addendum.

The product brief should carry forward, as confirmed scope:
- v1 channel: **Whop-hosted Discord**
- v1 pricing: **$99/mo, $499/year, free delayed-digest tier**
- v1 signal scope: **spot-only** (derivatives remain internal context / personal-use)
- v1 delivery: **standardized one-to-many broadcast**
- v1 legal: **US LLC (Wyoming), standard disclaimer stack, pre-launch attorney review**
- v1 launch gate: **validation-gate stories STORY-019+ must complete first**

---

*Generated by BMAD Method v6 — Creative Intelligence*
*Research Duration: ~45 minutes*
*Sources consulted: 22*
