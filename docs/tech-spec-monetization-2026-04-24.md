# Technical Specification: CAIMTS Epic 6 — Commercial Distribution

**Date:** 2026-04-24
**Author:** domtu
**Version:** 1.0 (Draft)
**Scope:** Resolves the 5 open questions in the Epic 6 architecture; provides implementation-ready specs for 5–6 stories (~16–18 pts)
**Parent docs:**
- [Architecture](architecture-monetization-2026-04-24.md)
- [PRD](prd-monetization-2026-04-24.md)
- [Product Brief v2.1](product-brief-monetization-2026-04-24.md)

---

## Problem & Solution (1-paragraph summary)

**Problem:** Implement the `caimts.publisher_3commas` subpackage and supporting infrastructure so that validated signals from `caimts.journal` flow to the 3Commas Marketplace as executable copy-trade signals, under Vietnamese hộ kinh doanh at zero recurring cost, satisfying all 6 FRs and 9 NFRs of the Epic 6 PRD. **Solution:** A poll-based local publisher that POSTs to bot-specific 3Commas webhook URLs; GitHub Actions scheduled jobs for daily reconciliation, monthly payout logging, and profile-page rebuild; static GitHub Pages for the provider profile; free Telegram Bot API for operator alerts. All integration is additive — existing CAIMTS modules (`journal`, `common.models`, `common.atomic_io`, `common.rate_limit`, `validation`) are read-only dependencies.

---

## 1. 3Commas Signal-Publication Mechanics — RESOLVED

### Mechanism: Webhook POST (not authenticated REST)

3Commas Signal Bots accept signals via **per-bot webhook URLs**. The URL itself contains the bot's authentication token, so no `Authorization` header is required on the publish path. This is the mechanism used by TradingView alerts and it works identically for a custom Python client.

**Endpoint:**
```
POST https://api.3commas.io/signal_bots/webhooks
```

The specific URL per bot looks like:
```
https://api.3commas.io/signal_bots/webhooks?bot_id=<BOT_ID>&email_token=<SECRET_TOKEN>
```
(Exact URL format confirmed by 3Commas after bot creation; treat as a credential.)

**Source:**
- [Signal bot: FAQ](https://help.3commas.io/en/articles/8637909-signal-bot-faq)
- [Signal Bot: Custom Signal Type](https://help.3commas.io/en/articles/8529406-signal-bot-custom-signal-type)
- [Signal bot: JSON file in Custom signal type](https://help.3commas.io/en/articles/8894481-signal-bot-json-file-in-custom-signal-type)
- [3Commas official API docs (GitHub)](https://github.com/3commas-io/3commas-official-api-docs)

### Signal Bot Type: "Custom Signal"

Signal Bots come in two flavors:
1. **TradingView Strategy type** — the bot has preconfigured SL/TP/entry logic; incoming webhook just triggers entry/exit.
2. **Custom Signal type** — the bot executes exactly what the JSON payload specifies (entry, SL, multiple TPs, position size).

**Use Custom Signal type** for CAIMTS. It aligns with the CAIMTS `Signal` model (which carries per-signal SL and a list of TP targets) and lets the analyst's conviction determine execution parameters rather than having them hard-coded in the bot configuration.

### Marketplace Listing

To earn revenue, the Signal Bot must be listed on the 3Commas Marketplace. This is a separate UI step after bot creation (the Marketplace listing is configured in the 3Commas web app). Signal-submission mechanics are identical regardless of listing status — the webhook URL is the same.

### Outbound JSON Payload (3Commas Custom Signal format)

The webhook expects a JSON body with the fields below. Exact keys are documented in [3Commas Custom Signal JSON](https://help.3commas.io/en/articles/8894481-signal-bot-json-file-in-custom-signal-type); the below is the working subset the publisher will emit.

```jsonc
{
  "action": "enter_long",          // or "enter_short", "exit"
  "pair": "USDT_BTC",              // 3Commas uses underscore + reversed order: QUOTE_BASE
  "entry": "65432.50",             // single entry price (decimal as string)
  "stop_loss": "63210.00",
  "take_profits": [                // list (1–N); 3Commas supports multiple tiered TPs
    {"target": "66500.00", "volume": "50"},   // volume = % of position closed at this TP
    {"target": "68000.00", "volume": "30"},
    {"target": "70000.00", "volume": "20"}    // volumes sum to 100
  ],
  "position_size_pct": "10",       // % of the bot's allocated capital (operator sets strategy)
  "comment": "signal_id=<CAIMTS_SIGNAL_ID>"   // for reconciliation; not visible to subscribers
}
```

**Field mapping from internal `Signal` (pydantic) → outbound:**

| Internal (`caimts.common.models.Signal`) | Outbound (3Commas) | Transformation |
|---|---|---|
| `symbol` (e.g. `"BTC/USDT"`) | `pair` (e.g. `"USDT_BTC"`) | Split on `/`, reverse, join with `_`. See `formatter.symbol_to_3c()`. |
| `direction` (`"long"` or `"short"`) | `action` (`"enter_long"` or `"enter_short"`) | Prefix `"enter_"`. |
| `entry_zone.low` / `entry_zone.high` | `entry` (single scalar) | For longs: midpoint of zone (configurable: `low`, `mid`, `high`). For shorts: midpoint. Default midpoint. |
| `stop_loss` | `stop_loss` | Pass through; round to exchange tick. |
| `take_profit_targets` (list of floats) | `take_profits` (list of objects with `target` + `volume`) | Each float → `{"target": str(tp), "volume": ...}`. Volume distribution: even split by default (e.g. 3 targets → 33/33/34), or configurable per symbol/category. |
| `confidence` (0.0–1.0) | Not published | Used as filter only (must be ≥ `conviction_threshold`). |
| `execution_venue` | Not published | MUST equal `"spot"` or the signal is rejected (NFR-E6-001). |
| `signal_id` | `comment` (embedded as `signal_id=<UUID>`) | Allows reconciliation on the 3Commas side to link back to journal. |

### Ambiguities to Resolve Before Launch (support inquiry list)

Send these exact questions to 3Commas support via email/ticket **before submitting the provider application**:

1. "What is the exact URL format of a Signal Bot's webhook? Can I retrieve it programmatically, or is it only shown in the web UI after bot creation?"
2. "For Custom Signal type webhooks: what are the exact accepted JSON keys, enum values for `action`, and constraints on `take_profits` volume distribution (must it sum to 100)?"
3. "As a Marketplace-listed provider: are there additional requirements for my bot (specific naming, minimum equity, approval process)? Is there a separate provider-approval flow beyond listing the bot?"
4. "What is the rate limit on webhook POSTs per bot? (For `TokenBucket` configuration.)"
5. "For the REST API (provider stats + payouts): what is the current authentication format (API key + HMAC? Bearer token?), and which endpoints expose provider earnings history and aggregate subscriber stats?"
6. "As a Vietnamese sole-operator (hộ kinh doanh) provider: is Vietnamese tax ID accepted in the provider profile, and will 3Commas issue any tax document (1099-equivalent or similar)? Do you require a W-9 from Vietnamese providers, and if so, is it acceptable to mark the entity as a foreign individual?"

The ambiguities do **not** block PRD or architecture — the tech stack + design accommodate either answer — but they must be cleared before dev-story STORY-023 (3Commas integration) starts.

---

## 2. `OutboundSignal` Pydantic Schema — RESOLVED

Location: `src/caimts/publisher_3commas/schemas.py`

```python
from decimal import Decimal
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class TakeProfitTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Decimal = Field(gt=0)
    volume: Decimal = Field(gt=0, le=100)


class OutboundSignal(BaseModel):
    """3Commas Custom Signal payload. Strict schema — no coercion."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["enter_long", "enter_short", "exit"]
    pair: str = Field(pattern=r"^[A-Z0-9]{2,10}_[A-Z0-9]{2,10}$")  # e.g. USDT_BTC
    entry: Decimal = Field(gt=0)
    stop_loss: Decimal = Field(gt=0)
    take_profits: list[TakeProfitTarget] = Field(min_length=1, max_length=10)
    position_size_pct: Decimal = Field(gt=0, le=100)
    comment: str = Field(max_length=256)

    @model_validator(mode="after")
    def validate_sl_vs_entry(self) -> "OutboundSignal":
        if self.action == "enter_long" and self.stop_loss >= self.entry:
            raise ValueError("long stop_loss must be below entry")
        if self.action == "enter_short" and self.stop_loss <= self.entry:
            raise ValueError("short stop_loss must be above entry")
        return self

    @model_validator(mode="after")
    def validate_tp_volumes_sum(self) -> "OutboundSignal":
        total = sum((tp.volume for tp in self.take_profits), Decimal(0))
        if abs(total - Decimal(100)) > Decimal("0.01"):
            raise ValueError(f"take_profit volumes must sum to 100, got {total}")
        return self

    @model_validator(mode="after")
    def validate_tp_directions(self) -> "OutboundSignal":
        for tp in self.take_profits:
            if self.action == "enter_long" and tp.target <= self.entry:
                raise ValueError("long take_profit must be above entry")
            if self.action == "enter_short" and tp.target >= self.entry:
                raise ValueError("short take_profit must be below entry")
        return self
```

**Rationale for `Decimal` over `float`:** price precision matters for tick rounding; strings in wire format; `Decimal` round-trips cleanly via pydantic.

**Validation gates:**
- `extra="forbid"` — no unknown fields permitted (strict per NFR-E6-002).
- Pair-format regex — rejects bad symbol formats before they hit the wire.
- Directional validators — long SL below entry, long TPs above entry (and vice versa for shorts).
- Volume-sum validator — 100 ± 0.01 tolerance for rounding.

---

## 3. Stats + Payouts API — PARTIAL / PENDING SUPPORT INQUIRY

The 3Commas REST API (distinct from the signal-webhook path) is documented at the [official API docs repo](https://github.com/3commas-io/3commas-official-api-docs). The provider-specific surfaces for **Marketplace earnings history** are not comprehensively documented in public docs.

**Known:**
- The REST API uses API key + HMAC-SHA256 signature authentication (header: `APIKEY` + `Signature`).
- Base URL: `https://api.3commas.io/public/api/`.
- The GitHub docs cover bot-management + account-management endpoints.

**Unknown (resolve via support inquiry question #5 above):**
- Exact endpoint path for provider earnings / payout history.
- Whether Marketplace-earnings fields live under an account endpoint or require special permission.
- Payout-history response schema.

**Implementation approach (adapter.py):**
```python
class ThreeCommasClient:
    def __init__(self, api_key: str, api_secret: str, rate_limiter: TokenBucket) -> None:
        ...

    def publish_signal(self, webhook_url: str, signal: OutboundSignal) -> PublishResult:
        """POST to webhook URL (no auth header). Rate-limited via TokenBucket."""

    def get_provider_stats(self, window_days: int) -> StatsSnapshot:
        """HMAC-signed REST call to provider-stats endpoint (endpoint TBD by support)."""

    def get_payouts(self, since: datetime) -> list[PayoutRecord]:
        """HMAC-signed REST call to payouts endpoint (endpoint TBD by support)."""
```

If support confirms these endpoints don't exist in the form needed, **fallback plan**:
- Stats: scrape the public provider-profile page (last resort; fragile; only for v1 if no API).
- Payouts: export CSV from the 3Commas UI manually; import via a `tax_log --import-csv` command. This degrades NFR-E6-003 automation but keeps launch viable.

---

## 4. FMV Source Failover — RESOLVED

Location: `src/caimts/publisher_3commas/fmv.py`

### USD FMV (for USDC → USD at payout date)

**Primary:** CoinGecko simple-price endpoint (free, no key):
```
GET https://api.coingecko.com/api/v3/simple/price?ids=usd-coin&vs_currencies=usd&date=YYYY-MM-DD
```
For historical dates use `/coins/usd-coin/history?date=DD-MM-YYYY`. Returns USDC/USD rate; for USDC this should be ~1.00 ± peg deviation.

**Fallback 1:** CoinMarketCap public historical snapshot (if CoinGecko unreachable). No key required for daily averages on public explorer pages; parse carefully.

**Fallback 2:** Assume parity (`1.00`) and log a warning. USDC has maintained peg within ±0.5% historically; parity assumption is acceptable for PIT purposes if both primary + secondary fail.

### VND FMV (for USDC → VND at payout date)

**Primary:** State Bank of Vietnam (SBV) daily reference rate, published at [sbv.gov.vn](https://www.sbv.gov.vn). A simple HTML fetch + parse (or, if SBV provides an API, use it). Fallback if API access is unreliable: scrape the daily-rate publication page.

**Fallback 1:** Vietcombank daily rate ([vietcombank.com.vn](https://www.vietcombank.com.vn)) — widely accepted by Vietnamese tax authority as a reference.

**Fallback 2:** ExchangeRate-API free tier or open.er-api.com (both free, no key required for public endpoints).

**Fallback 3:** Most recent cached rate within ≤7 days + log warning. If no rate available within 7 days, the payout entry is written with `vnd_fmv: null` + `vnd_fmv_status: "deferred"`, and a monthly alert prompts the operator to backfill manually before year-end.

### Caching

All FMV lookups cache per-day on disk (`data/publisher_3commas/fmv-cache/YYYY-MM-DD.json`) so repeated reconciliation runs do not re-hit upstream APIs. Cache is append-only + atomic.

---

## 5. Operator Runbook — RESOLVED

Location: `docs/runbook-epic6.md` (a separate lightweight markdown, scaffolded here; produced in STORY-027 or as part of STORY-026).

### Structure (one section per alert)

```markdown
## Alert: "Publisher rejected signal — schema validation failure"
**Severity:** Warning
**Signals:** one signal was dropped (not published).
**Typical cause:** Analyst emitted an unusual shape — e.g. TP above entry on a short.
**Triage:**
1. Check the audit log: `data/publisher_3commas/publish-events.jsonl` (last 10 records).
2. Read the rejected signal in the journal; identify the offending field.
3. If the analyst bug is reproducible, file an issue tagged `analyst-bug`.
4. No action needed beyond investigation — subscribers weren't affected.
**Escalation:** None. Fix on the analyst side in the next dev cycle.

## Alert: "Publisher rejected signal — spot-only violation"
**Severity:** Warning
**Typical cause:** A derivatives-class symbol reached the publisher. Shouldn't happen if the parent analyst is correctly scoped.
**Triage:**
1. Confirm the symbol in the alert.
2. Check `configs/publisher_3commas.yaml` spot_whitelist + derivative_blacklist.
3. Investigate whether analyst is emitting futures signals incorrectly.
**Escalation:** File an analyst bug. Do not add the symbol to the whitelist.

## Alert: "3Commas post failed (5xx/timeout after 3 retries)"
**Severity:** Critical
**Typical cause:** 3Commas platform degraded or network outage.
**Triage:**
1. Check 3Commas status page: <url>.
2. Check local network connectivity.
3. If platform-side: wait; signal is NOT auto-retried beyond 3 attempts. Decide whether to manually re-post via the dry-run harness (`--one-shot <signal_id>`).
4. Log in `incidents/YYYY-MM-DD-3c-outage.md`.
**Escalation:** If recurring, escalate to 3Commas support.

## Alert: "3Commas post failed (4xx)"
**Severity:** Critical
**Typical cause:** Permanent validation failure — likely our schema doesn't match 3Commas's expectations, or bot configuration drift.
**Triage:**
1. Read the 4xx body in the audit log.
2. Check for recent 3Commas bot-config changes (bot renamed, paused, deleted).
3. Compare our `OutboundSignal` against the latest Custom Signal docs.
**Escalation:** Pause publisher (`--pause` flag) until root cause is fixed. This affects revenue; prioritize.

## Alert: "Reconciliation divergence >5%"
**Severity:** Critical
**Typical cause:** Systematic execution slippage on subscriber exchanges.
**Triage:**
1. Read the reconciliation report: `docs/reconciliation/YYYY-MM-DD.json`.
2. Identify divergent signals; compare published levels vs. reported fill prices.
3. Consider: are our SL/TP levels too tight relative to exchange tick granularity? Is publish latency causing missed fills?
4. Add divergence note to provider profile page for transparency.
**Escalation:** None to 3Commas; this is our signal-quality issue to solve.

## Alert: "Tax log mismatch (monthly)"
**Severity:** Critical
**Typical cause:** A payout appeared in 3Commas statement but not in our local log (or vice versa).
**Triage:**
1. Open `docs/tax/usdc-income-log.jsonl` and compare to 3Commas payout history.
2. If local log is missing a payout: add it manually (append-only; include a note "backfilled YYYY-MM-DD").
3. If 3Commas shows a payout we don't recognize: investigate for fraud / account compromise.
**Escalation:** If fraud suspected: rotate API keys immediately; contact 3Commas.

## Alert: "Startup gate failure"
**Severity:** Critical (startup)
**Typical cause:** hộ kinh doanh flag missing, or validation-gate state not "pass".
**Triage:**
1. Read the exact gate error message.
2. Fix the underlying precondition (register hộ kinh doanh, wait for validation-gate pass).
3. Re-start publisher.
**Escalation:** None; the gate is doing its job.

## Alert: "Under-cadence (fewer than 2 signals this week)"
**Severity:** Warning
**Typical cause:** Analyst isn't finding high-conviction setups, or conviction threshold is too tight.
**Triage:**
1. Check journal for recent emissions; how many were filtered out and why?
2. If market is genuinely quiet, accept the week.
3. If conviction threshold is systematically too tight, consider adjusting.
**Escalation:** None; not a system failure.
```

Time estimates per triage (for NFR-E6-008 5hrs/week ceiling): Each triage item 5–20 min; realistic monthly volume: ~10 alerts → ~2 hrs/month → ~30 min/week. Plus quarterly parity audit 1 hr. Well within budget.

---

## 6. Directory Tree — `src/caimts/publisher_3commas/`

```
src/caimts/publisher_3commas/
├── __init__.py             # version, public exports
├── __main__.py             # CLI: `python -m caimts.publisher_3commas`
├── config.py               # YAML loader + validation; enforces gates at load time
├── gates.py                # startup gate check functions (ho_kinh_doanh, validation, config)
├── schemas.py              # OutboundSignal, TakeProfitTarget, StatsSnapshot, PayoutRecord
├── watcher.py              # journal polling loop; tracks last-processed offset in publish-state.json
├── filter.py               # spot whitelist + conviction + cadence enforcement
├── formatter.py            # Signal → OutboundSignal transformation (symbol_to_3c, derive entry, distribute TPs)
├── adapter.py              # ThreeCommasClient: webhook POST + REST for stats/payouts
├── audit.py                # publish-events.jsonl writer (atomic append)
├── alerts.py               # AlertSink protocol + TelegramAlertSink impl + LogOnlyAlertSink fallback
├── reconcile.py            # daily reconciliation job (GHA-invoked)
├── tax_log.py              # monthly payout ingest (GHA-invoked)
├── tax_export.py           # annual PIT-ready CSV export (manual)
├── fmv.py                  # USD + VND FMV lookups with failover
└── py.typed                # PEP 561 marker (enable downstream type-checking)

tests/publisher_3commas/
├── __init__.py
├── conftest.py             # shared fixtures: sample Signal, mocked httpx client, temp dirs
├── test_config.py          # gate enforcement; empty whitelist; missing flags
├── test_gates.py           # ho_kinh_doanh gate, validation_gate, config gate
├── test_schemas.py         # OutboundSignal validators (long/short, SL/TP/volume/pair format)
├── test_filter.py          # spot whitelist, blacklist, conviction, cadence, cooldown
├── test_formatter.py       # symbol_to_3c, entry derivation strategies, TP volume distribution
├── test_adapter.py         # webhook POST (mocked), retry/backoff, rate limiting
├── test_audit.py           # JSONL atomic append, event ordering, recovery
├── test_alerts.py          # Telegram send (mocked), fallback log-only sink
├── test_reconcile.py       # synthetic journal + platform stats; divergence math; threshold boundaries
├── test_tax_log.py         # synthetic payouts, FMV lookup (mocked), atomic append
├── test_tax_export.py      # annual CSV format, per-month breakdown
├── test_fmv.py             # CoinGecko mocked, SBV mocked, fallback chain
└── test_e2e_spot_only_gate.py  # CI-hard-gate test (NFR-E6-001): derivative signal → rejection
```

### Top-level additions

```
docs/
├── profile-page/
│   ├── index.html
│   ├── index.vi.html
│   ├── style.css
│   ├── summary.json          # auto-generated
│   └── build.py              # rebuild script (invoked by GHA)
├── reconciliation/           # daily JSON reports (gitignored OR committed per NFR — see below)
├── tax/
│   ├── usdc-income-log.jsonl
│   └── pit-YYYY.csv          # generated on demand
├── runbook-epic6.md
└── infra-inventory.md        # list of external services + their cost (audit surface for NFR-E6-006)

configs/
└── publisher_3commas.yaml

.github/workflows/
├── publisher-reconcile.yml
├── publisher-tax-log.yml
└── profile-page-build.yml

data/publisher_3commas/       # gitignored; local operator machine only
├── publish-events.jsonl
├── publish-state.json
└── fmv-cache/
    └── YYYY-MM-DD.json

.env.example                  # committed; documents required env vars
.env                          # gitignored; real secrets
```

**Gitignore discipline:**
- `data/publisher_3commas/` → gitignored (operator-local runtime state).
- `docs/tax/usdc-income-log.jsonl` → **committed** (the GHA tax-log workflow appends + commits back, providing off-machine backup).
- `docs/reconciliation/*.json` → **committed** (same pattern; enables profile page + auditability).
- `.env` → gitignored.
- `configs/publisher_3commas.yaml` → committed (non-secret; `operator.ho_kinh_doanh_registered` lives here as a gate).

---

## 7. Pinned Dependency Versions

Add to `pyproject.toml` (project already uses `uv`):

```toml
[project.optional-dependencies]
publisher_3commas = [
    "httpx >=0.27.0, <0.28.0",        # matches parent
    "pydantic >=2.8.0, <3.0.0",       # matches parent
    "pyyaml >=6.0.2, <7.0.0",         # matches parent
    "python-telegram-bot >=21.0.0, <22.0.0",  # NEW: alert sink
    "python-dateutil >=2.9.0, <3.0.0",        # NEW: date parsing for FMV
    "tenacity >=8.5.0, <9.0.0",       # NEW: retry/backoff for adapter
]
```

**Why these versions:**
- `python-telegram-bot` v21.x stable; API v7 Bot API supported; async-first (matches httpx-async pattern).
- `tenacity` v8 for declarative retry — cleaner than hand-rolled backoff.
- Everything else matches parent pins to avoid dependency drift.

No new build-time dependencies (ruff/mypy/pytest unchanged).

---

## 8. GitHub Actions Workflow Skeletons

### `.github/workflows/publisher-reconcile.yml`

```yaml
name: Publisher — Daily Reconciliation

on:
  schedule:
    - cron: "0 22 * * *"    # 22:00 UTC daily = 05:00 Vietnam time next day
  workflow_dispatch:

jobs:
  reconcile:
    runs-on: ubuntu-latest
    permissions:
      contents: write       # commit reconciliation reports back
    steps:
      - uses: actions/checkout@v4

      - name: Install uv
        uses: astral-sh/setup-uv@v3
        with:
          enable-cache: true

      - name: Set up Python
        run: uv python install 3.11

      - name: Install dependencies
        run: uv sync --extra publisher_3commas

      - name: Run reconciliation
        env:
          THREECOMMAS_API_KEY: ${{ secrets.THREECOMMAS_API_KEY }}
          THREECOMMAS_API_SECRET: ${{ secrets.THREECOMMAS_API_SECRET }}
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
        run: uv run python -m caimts.publisher_3commas.reconcile

      - name: Commit reconciliation report
        run: |
          git config user.name "caimts-bot"
          git config user.email "caimts-bot@users.noreply.github.com"
          git add docs/reconciliation/
          git diff --cached --quiet || git commit -m "chore: daily reconciliation $(date -u +%Y-%m-%d)"
          git push
```

### `.github/workflows/publisher-tax-log.yml`

```yaml
name: Publisher — Monthly USDC Income Log

on:
  schedule:
    - cron: "0 17 1 * *"    # 00:00 Vietnam time on the 1st = 17:00 UTC the prior day
  workflow_dispatch:

jobs:
  tax-log:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv python install 3.11
      - run: uv sync --extra publisher_3commas
      - name: Run tax-log ingest
        env:
          THREECOMMAS_API_KEY: ${{ secrets.THREECOMMAS_API_KEY }}
          THREECOMMAS_API_SECRET: ${{ secrets.THREECOMMAS_API_SECRET }}
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
        run: uv run python -m caimts.publisher_3commas.tax_log
      - name: Commit income log
        run: |
          git config user.name "caimts-bot"
          git config user.email "caimts-bot@users.noreply.github.com"
          git add docs/tax/usdc-income-log.jsonl
          git diff --cached --quiet || git commit -m "chore: monthly tax log $(date -u +%Y-%m)"
          git push
```

### `.github/workflows/profile-page-build.yml`

```yaml
name: Publisher — Profile Page Build

on:
  push:
    paths:
      - "docs/reconciliation/**"
      - "docs/profile-page/build.py"
      - "docs/profile-page/*.html"
      - "docs/profile-page/style.css"
  workflow_dispatch:

jobs:
  build-and-deploy:
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pages: write
      id-token: write
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v3
      - run: uv python install 3.11
      - run: uv sync --extra publisher_3commas
      - name: Build profile page
        run: uv run python docs/profile-page/build.py
      - name: Commit built page
        run: |
          git config user.name "caimts-bot"
          git config user.email "caimts-bot@users.noreply.github.com"
          git add docs/profile-page/
          git diff --cached --quiet || git commit -m "chore: rebuild profile page"
          git push
      - uses: actions/configure-pages@v5
      - uses: actions/upload-pages-artifact@v3
        with:
          path: docs/profile-page
      - uses: actions/deploy-pages@v4
```

**Free-tier math:** Reconciliation (1 run/day × ~3 min) + tax-log (1 run/month × ~3 min) + profile rebuild (on-push × ~2 min) ≈ 100 min/month. GitHub Actions free tier for private repos is 2,000 min/month; ample headroom.

---

## 9. Telegram Bot Setup (Operator One-Time Steps)

1. Open Telegram, search for `@BotFather`, send `/newbot`.
2. Follow prompts to name the bot (e.g. `CAIMTS Alerts`) and pick a username (e.g. `caimts_alerts_bot`).
3. BotFather returns a **token** in the form `1234567890:ABC-...`. Save this as `TELEGRAM_BOT_TOKEN` in `.env` and as a GitHub repo secret.
4. Send any message to the bot from operator's personal Telegram account (this "opens the chat" so the bot can send back).
5. Run `python -m caimts.publisher_3commas.alerts --discover-chat-id` (a one-time CLI helper that fetches `getUpdates` to discover the operator's chat ID).
6. Save the chat ID as `TELEGRAM_CHAT_ID` in `.env` and GitHub secrets.
7. Test: `python -m caimts.publisher_3commas.alerts --test` should send a test message.

Total setup time: ~5 minutes. Zero recurring cost.

---

## 10. Secret Management Model

**Local (operator machine):**
- `.env` file at repo root (gitignored).
- Loaded via `caimts.common.env` (existing pattern used by news/onchain MCP servers).
- Required keys: `THREECOMMAS_API_KEY`, `THREECOMMAS_API_SECRET`, `THREECOMMAS_WEBHOOK_URL` (per-bot; treat as secret), `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
- `.env.example` committed to repo, documents all required keys.

**GitHub Actions (for cloud-scheduled jobs):**
- Same names, stored as **repository secrets** in GitHub UI (Settings → Secrets and variables → Actions).
- The webhook URL is NOT needed in GHA (reconcile + tax-log do not publish signals; they only read stats/payouts via REST).

**Rotation policy:**
- Operator rotates 3Commas API key + secret **annually** or on any suspicious platform alert.
- On rotation: update `.env` locally + update GitHub secret; no code change needed.

**Leak detection:**
- Ruff rule `S105` / secret-scanning pattern in CI.
- Manual `git log -p | rg 'THREECOMMAS\|TELEGRAM'` before any push.

---

## 11. Test Plan (Specific Files + Fixtures)

### Test Framework

`pytest` + `pytest-asyncio` (matches parent) + `respx` for httpx mocking. Target coverage: 80%+ on `publisher_3commas` subpackage (matches parent convention).

### Shared Fixtures (`tests/publisher_3commas/conftest.py`)

```python
@pytest.fixture
def sample_signal() -> Signal:
    """A well-formed spot Signal with conviction 0.75."""

@pytest.fixture
def sample_signal_futures() -> Signal:
    """Futures signal — must be filtered out (spot-only)."""

@pytest.fixture
def mocked_3c_webhook(respx_mock) -> respx.Route:
    """Mocks https://api.3commas.io/signal_bots/webhooks responses."""

@pytest.fixture
def tmp_journal(tmp_path) -> Path:
    """Temp journal JSONL for watcher tests."""

@pytest.fixture
def tmp_publish_state(tmp_path) -> Path:
    """Temp publish-state.json tracking watcher offset."""

@pytest.fixture
def live_config(tmp_path) -> Config:
    """Config with all gates satisfied (live mode)."""

@pytest.fixture
def dry_run_config(tmp_path) -> Config:
    """Config with gates deliberately unsatisfied; dry-run mode bypasses them."""
```

### CI-Hard-Gate Test (NFR-E6-001 enforcement)

`tests/publisher_3commas/test_e2e_spot_only_gate.py`:
```python
def test_derivative_signal_never_reaches_webhook(
    sample_signal_futures, live_config, mocked_3c_webhook
):
    """NFR-E6-001: a derivative signal must be rejected before any HTTP call."""
    publisher = Publisher(live_config)
    result = publisher.process_signal(sample_signal_futures)
    assert result.outcome == "rejected_filter"
    assert result.error_field == "execution_venue"
    assert mocked_3c_webhook.call_count == 0  # critical: no HTTP call made
```

This test **must pass in CI**. Marked with `@pytest.mark.nfr_critical` and included in the default CI job; a failing run blocks merge.

### Other Critical Tests

| Test file | Key cases |
|---|---|
| `test_schemas.py` | Missing field → `ValidationError`; SL on wrong side; TP on wrong side; volumes don't sum to 100; bad pair format |
| `test_gates.py` | hộ kinh doanh flag false in live mode → exit; validation-gate file missing → exit; dry-run bypasses both |
| `test_formatter.py` | `BTC/USDT` → `USDT_BTC`; entry-zone midpoint for long vs short; even TP volume split for 3 targets; symbol with number (`1INCH/USDT`) |
| `test_adapter.py` | Webhook 201 → success; 500 → retry×3 → terminal; 400 → no retry → terminal; rate-limit backoff |
| `test_reconcile.py` | Matched signals with 0% divergence; 10% divergence → critical alert; unmatched journal signal; unmatched platform signal |
| `test_fmv.py` | CoinGecko success; CoinGecko 500 → CMC fallback; both fail → parity assumption + warning |
| `test_tax_log.py` | Synthetic payouts → log entries with FMVs; append-only (append to existing); atomic write survives KeyboardInterrupt |

### Integration Smoke Test

`tests/publisher_3commas/test_integration_dry_run.py`:
Runs the full pipeline (watcher → filter → format → mocked-adapter → audit) on 10 synthetic journal signals (7 spot, 3 futures). Asserts: 7 `success` audit records, 3 `rejected_filter` records, 0 HTTP calls for derivs, 7 HTTP calls for spot.

---

## 12. Acceptance Criteria (tech-spec-level)

- [ ] `caimts.publisher_3commas` subpackage exists with the directory tree above.
- [ ] `OutboundSignal` pydantic schema matches §2 exactly; all 4 validators present + tested.
- [ ] CI-hard-gate test for NFR-E6-001 is present and passing.
- [ ] All three startup gates (hộ kinh doanh, validation-gate, config non-empty) refuse live-mode startup when unmet.
- [ ] Adapter publishes via webhook POST; retries 5xx/timeout; no retry on 4xx.
- [ ] Reconciliation job runs end-to-end on synthetic data with correct divergence math.
- [ ] Tax-log job ingests payouts with USD + VND FMVs; atomic append preserves prior entries.
- [ ] FMV failover chain works: CoinGecko primary → fallback → parity-with-warning.
- [ ] Three GitHub Actions workflows present + linted (`actionlint`).
- [ ] `.env.example` committed; `.env` gitignored.
- [ ] `docs/runbook-epic6.md` covers all alert classes from §5.
- [ ] `docs/infra-inventory.md` lists every external service + marks each "Free".
- [ ] Test coverage on `publisher_3commas` ≥ 80%.
- [ ] `uv run python -m caimts.publisher_3commas --dry-run` completes cleanly.

---

## 13. Dependencies, Risks, Timeline

### Dependencies

**Internal:**
- Parent stories STORY-008 through STORY-018 (analyst MCP producing signals).
- Parent STORY-019+ (validation gate file present, returning "pass").
- `caimts.common.models.Signal` (existing) — consumed, not modified.
- `caimts.common.atomic_io` (existing) — used for append-only logs.
- `caimts.common.rate_limit.TokenBucket` (existing) — used for 3Commas publish throttle.
- `caimts.common.config` (existing) — YAML loader pattern.
- `caimts.journal` (existing) — read-only input.
- `caimts.validation` (existing) — gate-state reader.

**External (all free tier):**
- 3Commas (API + Marketplace).
- GitHub Actions (CI + scheduled jobs).
- GitHub Pages (static hosting).
- Telegram Bot API.
- CoinGecko (FMV primary).
- SBV website (FMV primary for VND).
- CoinMarketCap / Vietcombank / ExchangeRate-API (FMV fallbacks).

**Operational (out-of-band; not code):**
- Hộ kinh doanh registration at district DPI (operator task; ~2 weeks, ~VND 500k).
- 3Commas Marketplace Provider application (operator task; pending approval SLA).
- 3Commas Signal Bot creation + Marketplace listing (operator task; UI).
- Support inquiry to 3Commas on §1 ambiguities.

### Risks (tech-spec level; brief-level risks already captured in product brief)

| Risk | Mitigation |
|---|---|
| 3Commas support inquiry reveals publish mechanics fundamentally different from webhook model | Adapter is abstracted behind `publish_signal()` — rewrite the one function, everything else unchanged |
| `take_profits.volume` field turns out not to be supported, or sums to something other than 100 | Schema validator already tolerates; update via config override; affects formatter only |
| SBV reference-rate page changes structure / goes offline | Failover chain (Vietcombank → ExchangeRate-API → cache-with-warning) |
| GitHub Actions free-tier quota exhausted | Currently ~100 min/month vs 2,000 budget; monitor monthly via `gh api /repos/:owner/:repo/actions/usage` |
| `publish-events.jsonl` local file grows unbounded | Monthly rotation: `publish-events-YYYY-MM.jsonl`; rotation is atomic (rename) |

### Timeline

Aligned with Epic 6 sprint slot per the brief:

| Week | Milestone |
|---|---|
| Oct 2026 W1 | `caimts.publisher_3commas` subpackage scaffold + gates + schemas + filter (STORY-022) |
| Oct 2026 W2 | Adapter + webhook POST + retry + audit log (STORY-023) |
| Oct 2026 W3 | Reconciliation job + tax-log module + FMV with failover (STORY-024 + STORY-026 in parallel) |
| Oct 2026 W4 | Profile page + GHA workflows + Telegram alerts + runbook (STORY-025 + STORY-027) |
| Nov 2026 W1 | Pre-launch: hộ kinh doanh registration; 3Commas support inquiry results; Marketplace bot created |
| Nov 2026 W2 | 3Commas Provider application submitted (waiting for approval) |
| Nov/Dec 2026 | Provider approved → first live signals (depends on approval SLA) |

---

## 14. Non-Functional Requirements (Brief)

- **Performance:** p95 publish latency < 10 s (NFR-E6-007); validated via `publish-events.jsonl` instrumentation.
- **Security:** secrets in `.env` / GHA secrets only; no secrets in code, config, or logs; TLS on all outbound calls; pydantic strict validation everywhere.
- **Reliability:** daily reconciliation + monthly tax-log + alerting → any incident is surfaced within 24h; retries with backoff on transient failures.
- **Compatibility:** Python 3.11+ (matches parent); macOS / Linux (operator's primary dev machine); Windows untested but not deliberately broken.
- **Maintainability:** 80%+ test coverage; `ruff` + `mypy` strict mode; all modules ≤ 250 LOC target.
- **Cost:** $0/mo recurring (NFR-E6-006); enforced via `docs/infra-inventory.md` audit.

---

## 15. Out of Scope (v1)

Carried from PRD + brief — listed here for completeness of the tech-spec:

- US LLC / W-9 / Schedule C / CFTC / SEC / MTL — not applicable to Vietnamese operator.
- Elite futures-tier copy-trade — no Vietnamese legal blocker; v1.5+ product decision.
- Discord / Telegram direct-to-retail community — v2+.
- Cornix / Bitsgap integration — v2+.
- Whop / Stripe billing — never on this path.
- Elite archive dashboard — v2+.
- Intelligence Output Framing Conventions (scenario framing) — incompatible with copy-trade; v2+ Discord path.
- Vietnamese retail-subscriber domestic crypto payment — legally prohibited in VN.
- Custodial services — never.
- Subscriber PII ingress — NFR-E6-009.

---

## Recommended Next Workflow

**Next:** `bmad:create-story` — break EPIC-006 into 5–6 implementation-ready stories (STORY-022 through STORY-027) using the directory tree, acceptance criteria, and test plan above.

After that: `bmad:sprint-planning` → `bmad:solutioning-gate-check` → `bmad:dev-story`.

---

*Generated by BMAD Method v6 — Product Manager*
*Tech-spec duration: ~40 minutes (resolved 5 open questions; specified file tree + deps + CI; flagged 6 pre-launch support inquiries)*
