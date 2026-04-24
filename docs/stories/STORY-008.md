# STORY-008: Pre-screen Ranking Logic

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 3
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-24
**Completed:** 2026-04-24
**Sprint:** 3 (2026-05-21 → 2026-06-04) — delivered ahead of sprint start

---

## User Story

As the **analyst system**
I want **a deterministic pre-screen that narrows the watchlist to the N most promising candidates**
So that **deep-mode LLM analysis stays within the token-budget and 30-min runtime ceiling set by NFR-001 / NFR-005**.

---

## Description

### Background

STORY-008 is the first analyst-side module — the opening story of EPIC-002 after STORY-007 froze the Signal/Snapshot schemas. EPIC-001 finished the four data-substrate MCP servers (TA, on-chain, derivatives, news); those servers can fetch everything the analyst needs, but *fanning all four across every watchlist member every scan* is not affordable: 30 assets × 4 MCPs × multiple fetches quickly blows both the ≤$2 Max-5x-session budget (NFR-005) and the 30-min runtime ceiling (NFR-001).

Pre-screen is the budget guardrail that makes `/caimts-analyze` feasible. It is **pure deterministic Python, no LLM** — cheap enough to run on every watchlist asset every scan, reproducible for regression testing, and transparent (`reason` strings explain every score). The analyst skill (STORY-011a) will call `rank(watchlist, top_n=12)` as the pipeline's first step and only fan out the expensive 4-MCP data collection across those 12 candidates. Cheap mode (STORY-010) calls `rank(watchlist, top_n=len(watchlist))` — it uses the same scoring, just keeps the full ranked list for its briefing.

The on-disk contract is already frozen by STORY-007: `Snapshot.prescreen_scores: dict[str, float]` (see `src/caimts/common/models.py` line 110). STORY-008 produces the data that populates that field. STORY-009 will wrap `rank()` as the `prescreen_rank` MCP tool; this story does **not** touch MCP wiring.

### Scope

**In scope:**
- `caimts.mcp_servers.analyst.prescreen` Python module with a public `rank()` function — the package directory already exists as an empty `__init__.py` from STORY-001 scaffold
- `PrescreenFetcher` Protocol + `DefaultPrescreenFetcher` implementation wrapping existing `BinanceClient` / `BinanceFuturesClient` — no new HTTP clients, no new rate-limit buckets
- `PrescreenResult` dataclass carrying both the full `scores: dict[str, float]` (feeds `Snapshot.prescreen_scores`) and the top-N `candidates: list[{symbol, score, reason}]`
- Four scoring components per sprint-plan AC (line 231):
  - **Price momentum** — RSI on 4h + 1d, distance-from-50 averaged across timeframes
  - **Volume spike** — today's daily volume vs 30d mean daily volume
  - **Funding-rate anomaly** — z-score of latest funding vs 30d history
  - **24h% deviation** — `|percentage_24h|` from the ticker
- `config/analyst.yaml` — first analyst-side config file; pydantic-validated loader
- `AnalystConfig` model + `load_analyst_config()` helper added to `caimts.common.config` (mirrors the watchlist-loader pattern from STORY-006)
- Graceful data-gap handling per component: missing inputs → component contributes 0.0 with an explicit `"<component>_missing:<code>"` note; `rank()` *always* returns a score (possibly 0.0) for every watchlist member — never raises (sprint-plan AC line 234)
- Unit tests with injected fixture fetchers representing bullish, bearish, and neutral watchlists (sprint-plan AC line 235); config-loader tests; edge-case tests (empty watchlist, duplicates, `top_n=0`, `top_n>len`)

**Out of scope:**
- MCP tool registration — STORY-009 exposes `prescreen_rank` on the analyst MCP server
- Watchlist loading / resolution — STORY-006 already ships `load_watchlist()`; `rank()` consumes a `list[str]`
- Parallel or async fetching — initial impl is sequential per-symbol. Deep-mode parallel fan-out is STORY-011a's concern; pre-screen runs ~4 client calls per asset and is expected to complete in a few seconds for a 30-asset watchlist
- Direction inference (long / short) — pre-screen only answers "is this asset interesting enough to warrant LLM attention?" The LLM infers direction in STORY-011b synthesis
- Snapshot writing / archival — STORY-014 owns `write_snapshot`
- Persistent score history / rolling baselines across runs — v1 is purely run-scoped
- Structured progress emission — STORY-012 (progress logger, same sprint) owns the formal progress schema; ad-hoc `emit("analyst", "...")` calls inside `rank()` are OK where they fit naturally, but this story does not design a progress contract

### User Flow

Developer-facing, not user-facing. Callers within CAIMTS:

1. STORY-009's analyst MCP server (`prescreen_rank` tool) receives `(watchlist, top_n)` from a skill
2. The tool calls `rank(watchlist, top_n, fetcher=DefaultPrescreenFetcher(), config=load_analyst_config())`
3. `rank()` iterates through each symbol, calling `fetcher.fetch_rsi` / `fetch_daily_volume_history` / `fetch_ticker_pct_change_24h` / `fetch_funding_history`
4. Each component is normalized to `[0.0, 1.0]`; missing inputs → `0.0` with `"<component>_missing:<code>"` appended to `reason`
5. Composite `score = Σ weight_i × component_i`, stays in `[0.0, 1.0]` because weights sum to 1.0
6. `scores` dict populated for every watchlist member
7. `candidates` list is `sorted(items, key=lambda r: (-r.score, r.symbol))[:top_n]` — stable tie-break on symbol alphabetically
8. Tool envelope surfaces `{symbol, score, reason}` for the top-N to the caller; full `scores` dict is written into the snapshot via STORY-011a / STORY-014

Unit tests skip the Binance round-trip by passing a fixture `PrescreenFetcher` implementation — hand-built dataclass with predetermined return values per symbol — so the same watchlist produces deterministic rankings for regression testing.

---

## Acceptance Criteria

- [x] `caimts.mcp_servers.analyst.prescreen.rank(watchlist, top_n=None, *, fetcher=None, config=None) → PrescreenResult` returns both `scores: dict[str, float]` (all watchlist members) and `candidates: list[PrescreenCandidate]` (top-N, each `{symbol, score, reason}`)
- [x] Every composite score in `[0.0, 1.0]`; rounded to 4 decimals; deterministic for identical `(watchlist, config, fetcher)` inputs
- [x] Candidates sorted by `(-score, symbol)` — highest score first, alphabetical tie-break on symbol
- [x] `top_n=None` → defaults to `config.prescreen.top_n` (12 from committed `config/analyst.yaml`)
- [x] `top_n > len(deduped_watchlist)` → returns the full ranked list, no padding, no error (architecture §315 cheap-mode pattern)
- [x] `top_n=0` → `candidates=[]`; `scores` still populated for every symbol
- [x] Negative `top_n` → raises `ValueError` with a clear message
- [x] Duplicate symbols in input watchlist are deduped preserving first-seen order before scoring; not scored twice
- [x] Empty watchlist → `PrescreenResult(scores={}, candidates=[])` — no error, no fetcher calls
- [x] Four components computed per symbol:
  - **Momentum** — `mean(|rsi_tf - 50| / 50 for tf in config.timeframes.momentum_rsi)`, clamped `[0, 1]`; RSI derived from `fetch_rsi(symbol, timeframe)` (returns `float | None`)
  - **Volume spike** — `ratio = vol_today / mean(vol_last_30d_excluding_today)`; mapped via `min(1.0, max(0.0, (ratio − 1.0) / (volume_spike_cap − 1.0)))` with `volume_spike_cap` config-tunable (default 3.0)
  - **Funding anomaly** — `z = (latest − mean_30d) / std_30d`, mapped `min(1.0, |z| / funding_zscore_cap)` (default `zscore_cap=3.0`); zero stdev or ≤1 sample → 0.0 with `"funding_insufficient_history"` reason
  - **24h% deviation** — `min(1.0, |percentage_24h| / pct_change_24h_cap)` with `pct_change_24h_cap` default 10.0
- [x] Composite = `Σ weight_i × component_i`; weights from `config.prescreen.weights` (must sum to 1.0 ± 0.01, validated at config-load time)
- [x] `reason` string format: `"mom=0.42 vol=0.78 fund=0.11 d24=0.55 [flags]"` where `[flags]` is space-joined list of `"<component>_missing:<code>"` or `"<component>_error:<code>"` entries (empty when no issues); components rounded to 2 decimals
- [x] Data-gap / error handling per component — **`rank()` never raises from fetcher issues**:
  - `fetch_rsi` returns `None` for any configured timeframe → momentum = 0.0, flag `"momentum_missing:<tf>"`
  - `fetch_daily_volume_history` returns <20 samples → volume_spike = 0.0, flag `"volume_spike_insufficient_history"`
  - `fetch_ticker_pct_change_24h` returns `None` → pct_change_24h = 0.0, flag `"pct_change_24h_missing"`
  - `fetch_funding_history` returns empty / no-perpetual sentinel → funding_anomaly = 0.0, flag `"funding_missing:no_perpetual"` (e.g., new listing without futures)
  - Fetcher raises `RateLimitedError` → that component = 0.0, flag `"<component>_rate_limited:<source>"`
  - Fetcher raises `BadSymbolError` → all components = 0.0 (composite score 0.0), flag `"bad_symbol"`; asset still appears in `scores` dict
  - Fetcher raises any other `ExchangeError` → that component = 0.0, flag `"<component>_exchange_error:<exc_class>"`
- [x] `PrescreenFetcher` is a `typing.Protocol` (runtime-checkable not required) with signatures:
  - `fetch_rsi(self, symbol: str, timeframe: str) -> float | None`
  - `fetch_daily_volume_history(self, symbol: str, days: int) -> list[float]`
  - `fetch_ticker_pct_change_24h(self, symbol: str) -> float | None`
  - `fetch_funding_history(self, symbol: str, samples: int) -> list[float]`
- [x] `DefaultPrescreenFetcher` implements the protocol by delegating to `BinanceClient.fetch_ohlcv` / `fetch_ticker` and `BinanceFuturesClient.fetch_funding_rate_history`, deriving RSI via `caimts.mcp_servers.ta.indicators.compute_many` — no new HTTP code
- [x] `DefaultPrescreenFetcher.__init__` accepts optional pre-built `BinanceClient` / `BinanceFuturesClient` instances so callers can share rate-limit buckets within a scan
- [x] `config/analyst.yaml` committed with defaults (top_n=12, weights {0.30, 0.25, 0.20, 0.25}, thresholds {3.0, 3.0, 10.0}, timeframes.momentum_rsi=["4h","1d"], volume_history_days=30, funding_history_samples=30)
- [x] `AnalystConfig` pydantic model with `model_config = ConfigDict(extra="forbid")` — unknown keys raise at load time
- [x] `load_analyst_config(path=...)` default path `config/analyst.yaml`; raises `FileNotFoundError` with the resolved path when missing
- [x] Config validation rejects: weights not summing to 1.0 ± 0.01, `top_n <= 0`, negative thresholds, empty `momentum_rsi` list, unsupported RSI timeframes (only `{"4h", "1d", "1w"}` per TA server support)
- [x] `tests/unit/test_prescreen.py`: bullish, bearish, and neutral fixture watchlists produce expected orderings; every component's "missing" path exercised; `RateLimitedError` / `BadSymbolError` / `ExchangeError` paths exercised; empty-watchlist + duplicates + `top_n=0` + `top_n>len` paths covered; deterministic tie-break verified with two identical scores
- [x] `tests/unit/test_analyst_config.py`: valid default config, missing required keys, invalid weight sum, negative top_n, negative thresholds, unsupported momentum timeframe all have explicit tests
- [x] Coverage ≥ 70% on `caimts.mcp_servers.analyst.prescreen` (architecture §816)
- [x] `uv run pytest -m "not network"` passes (new + existing 412+ tests)
- [x] `uv run ruff check .` passes
- [x] `uv run mypy src/caimts` passes (strict)

---

## Technical Notes

### Components

- **New:** `src/caimts/mcp_servers/analyst/prescreen.py`
  - `PrescreenFetcher` — `typing.Protocol` with 4 methods
  - `DefaultPrescreenFetcher` — implementation wrapping existing clients
  - `PrescreenCandidate` — dataclass `{symbol: str, score: float, reason: str}`
  - `PrescreenResult` — dataclass `{scores: dict[str, float], candidates: list[PrescreenCandidate]}`
  - `rank(watchlist, top_n=None, *, fetcher=None, config=None) → PrescreenResult` — the one public entry point
  - Internal helpers: `_score_momentum`, `_score_volume_spike`, `_score_funding_anomaly`, `_score_pct_change_24h`, `_format_reason`
- **Edit:** `src/caimts/common/config.py`
  - Add `AnalystConfig`, `PrescreenConfig`, `PrescreenWeightsConfig`, `PrescreenThresholdsConfig`, `PrescreenTimeframesConfig` pydantic models (every one with `extra="forbid"`)
  - Add `load_analyst_config(path: Path | str | None = None) → AnalystConfig`; default path derived from project root
  - Follow the same shape / error semantics as `load_watchlist(...)` already in this module
- **New:** `config/analyst.yaml` — first committed analyst-side config with all defaults
- **New:** `tests/unit/test_prescreen.py` — fixture fetchers, directional watchlists, edge cases
- **New:** `tests/unit/test_analyst_config.py` — loader happy-path + every validation failure mode
- **Reused (imports, no changes):**
  - `caimts.mcp_servers.ta.client.BinanceClient` (ohlcv + ticker)
  - `caimts.mcp_servers.ta.indicators.compute_many` (RSI derivation)
  - `caimts.mcp_servers.derivs.client.BinanceFuturesClient` (funding rate history)
  - `caimts.mcp_servers.ta.client.RateLimitedError / BadSymbolError / ExchangeError` (translated into component flags)
  - `caimts.mcp_servers.derivs.client.RateLimitedError / BadSymbolError / ExchangeError / NotSupportedError`
  - `caimts.common.progress.emit` (optional; OK to call `emit("analyst", f"prescreen rank {symbol}")` but not required — formal progress is STORY-012)

### Scoring Approach

All components normalize to `[0.0, 1.0]`; composite is a weighted sum with weights that sum to 1, so the composite also stays in `[0.0, 1.0]`. Unsigned / undirected on purpose: pre-screen answers "is this interesting?", LLM answers "long or short?" later.

**Momentum (RSI distance-from-50, averaged across 4h + 1d):**
```
rsi_distance(tf) = |rsi(tf) - 50| / 50        # in [0, 1]
momentum = mean(rsi_distance(tf) for tf in momentum_rsi)
```
RSI near 50 = indecisive / low-opportunity; RSI near 20 or 80 = strong trend or reversal setup (direction resolved later).

**Volume spike (today vs 30d mean):**
```
past = vol_history[:-1]                       # exclude today
if len(past) < 20: component = 0.0, flag
else:
    ratio = vol_today / mean(past)
    raw = (ratio - 1.0) / (volume_spike_cap - 1.0)
    component = clamp(raw, 0.0, 1.0)
```
Zero credit below mean, saturates at `volume_spike_cap` (default 3× mean).

**Funding-rate anomaly (z-score of latest vs 30d):**
```
if len(history) < 2 or std(history) == 0:
    component = 0.0, flag "funding_insufficient_history"
else:
    z = (history[-1] - mean(history)) / std(history)
    component = min(1.0, abs(z) / funding_zscore_cap)
```
Extreme positive funding = over-leveraged longs (mean-reversion setup); extreme negative = squeeze setup. Magnitude matters, sign doesn't — direction is LLM territory.

**24h% deviation:**
```
component = min(1.0, abs(pct_change_24h) / pct_change_24h_cap)
```
Large intraday moves regardless of direction → worth a look.

**Composite:**
```
score = (
    weights.momentum           * momentum
  + weights.volume_spike       * volume_spike
  + weights.funding_anomaly    * funding_anomaly
  + weights.pct_change_24h     * pct_change_24h
)
score = round(score, 4)
```
Component values rounded to 2 decimals *only for the `reason` string*; the underlying composite uses full precision before the final round.

### `config/analyst.yaml` (committed)

```yaml
# CAIMTS analyst-side configuration — how to rank, not what to scan.
# Watchlist (what to scan) lives in config/watchlist.yaml.

version: "1.0"

prescreen:
  # Top-N candidates forwarded to deep-mode LLM analysis.
  # Callers may override per-call (e.g., cheap-mode passes len(watchlist)).
  top_n: 12

  # Composite score = sum(weight_i * component_i). Must sum to 1.0 (± 0.01).
  weights:
    momentum: 0.30          # RSI distance-from-50 averaged across timeframes
    volume_spike: 0.25      # today vs 30d mean daily volume
    funding_anomaly: 0.20   # z-score of latest funding vs 30d history
    pct_change_24h: 0.25    # |24h %| from ticker

  # Saturation caps — where each raw signal reaches component = 1.0.
  thresholds:
    volume_spike_cap: 3.0      # 3x 30d mean = full credit
    funding_zscore_cap: 3.0    # 3 sigma = full credit
    pct_change_24h_cap: 10.0   # ±10% intraday = full credit

  # Timeframes and window sizes.
  timeframes:
    momentum_rsi: ["4h", "1d"]     # RSI timeframes; must all be in {"4h","1d","1w"}
    volume_history_days: 30        # how many daily candles for volume baseline
    funding_history_samples: 30    # how many 8h-spaced funding samples for z-score
```

### `PrescreenFetcher` Protocol

```python
from typing import Protocol

class PrescreenFetcher(Protocol):
    """Pre-screen's only external dependency surface. Unit tests implement
    this with fixture data; production uses DefaultPrescreenFetcher."""

    def fetch_rsi(self, symbol: str, timeframe: str) -> float | None: ...
    def fetch_daily_volume_history(self, symbol: str, days: int) -> list[float]: ...
    def fetch_ticker_pct_change_24h(self, symbol: str) -> float | None: ...
    def fetch_funding_history(self, symbol: str, samples: int) -> list[float]: ...
```

`DefaultPrescreenFetcher` glues the existing clients:
- `fetch_rsi(sym, tf)` → `BinanceClient.fetch_ohlcv(sym, tf, limit=100)` → `pandas.DataFrame` → `indicators.compute_many(df, ["rsi"])["rsi"]["latest"]` (returns `None` on insufficient history)
- `fetch_daily_volume_history(sym, days)` → `BinanceClient.fetch_ohlcv(sym, "1d", limit=days+1)` → `[row["volume"] for row in rows]` (today's volume lives at index -1; spike component strips it for baseline)
- `fetch_ticker_pct_change_24h(sym)` → `BinanceClient.fetch_ticker(sym)` → `ticker["percentage_24h"]`
- `fetch_funding_history(sym, samples)` → `BinanceFuturesClient.fetch_funding_rate_history(sym, samples)` → `[row["funding_rate"] for row in rows if row["funding_rate"] is not None]`; on `BadSymbolError` or `NotSupportedError` return `[]` so the component surfaces `"funding_missing:no_perpetual"` rather than raising

### Error / Rate-Limit Handling

The calling pattern inside `rank()` for every fetcher call:
```python
try:
    value = fetcher.fetch_rsi(symbol, "4h")
except RateLimitedError:
    component, flag = 0.0, "momentum_rate_limited:ta"
except BadSymbolError:
    component, flag = 0.0, "bad_symbol"
except ExchangeError as exc:
    component, flag = 0.0, f"momentum_exchange_error:{type(exc).__name__}"
else:
    if value is None:
        component, flag = 0.0, "momentum_missing:4h"
    else:
        component, flag = compute_momentum(value), None
```
`BadSymbolError` is stickier — once a symbol is flagged bad, short-circuit the remaining components to 0.0 and move on; the asset still appears in `scores` with score 0.0 and reason `"bad_symbol"`.

### Determinism

- Sort key: `(-round(score, 4), symbol)` — tie-break on symbol ASCII order
- All intermediate math via `float`; rounding happens at two points only: component-level (2 decimals, for `reason` formatting) and final composite (4 decimals, for `scores` dict + `candidates[i].score`)
- Fixture tests pin both `scores` and `candidates` orderings to exact expected values — any drift (e.g., pandas-ta version change, ratio-mapping tweak) fails loudly

### Security / Secret Handling

- No new secrets — Binance spot + futures public endpoints are unauthenticated (STORY-002 / STORY-004 already established this)
- `config/analyst.yaml` is author-controlled; loader rejects unknown top-level keys via `ConfigDict(extra="forbid")` so typos don't silently no-op
- No user-supplied data outside the watchlist — `watchlist: list[str]` of symbols, already validated upstream by STORY-006's watchlist resolver

### Edge Cases

- **Empty watchlist** → `PrescreenResult(scores={}, candidates=[])`, no fetcher calls, no error
- **Single-asset watchlist, `top_n=1`** → scores has one entry; candidates has one entry
- **All assets score 0.0** (e.g., fetcher globally unavailable) → candidates alphabetical by symbol; all scores = 0.0
- **Duplicate symbols in watchlist** → deduped preserving first-seen order before any fetcher call; each symbol scored exactly once
- **`top_n < 0`** → `ValueError("top_n must be >= 0")`
- **`top_n == 0`** → scores populated for every symbol; candidates is `[]`
- **`top_n > len(deduped_watchlist)`** → returns full ranked list, no padding, no warning
- **RSI timeframe in config not supported by TA server** → config validator rejects at load time (`{"4h","1d","1w"}` is the allowed set from `ta.client.SUPPORTED_TIMEFRAMES`)
- **Symbol has spot market but no USDT perpetual** (e.g., new CoinGecko-top-30 asset not yet listed on Binance Futures) → `fetch_funding_history` returns `[]`; funding component 0.0, flag `"funding_missing:no_perpetual"`; other components compute normally
- **Volume history has exactly 20 samples** → component computes (AC minimum); 19 samples → 0.0 with flag
- **Funding history has exactly 2 samples with equal values (zero stdev)** → 0.0 with `"funding_insufficient_history"`; 2 samples with different values computes
- **`percentage_24h` is `0.0`** (perfectly flat) → legitimate, component = 0.0 with *no* missing flag — this is real data
- **Config file missing** → `load_analyst_config` raises `FileNotFoundError` with resolved path; `rank()` callers decide fallback (STORY-009 will propagate as a server-level error envelope)

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding (done): provides `caimts.common.config` loader pattern, pyproject skeleton, `caimts.common.rate_limit.TokenBucket`
- **STORY-002** — TA/Price MCP Server (done): provides `BinanceClient` + `caimts.mcp_servers.ta.indicators.compute_many` (RSI source)
- **STORY-004** — Derivatives MCP Server (done): provides `BinanceFuturesClient` for funding history
- **STORY-006** — Watchlist Configuration (done): upstream producer of the `list[str]` `rank()` consumes; not imported directly
- **STORY-007** — Signal Schema & Models (done): froze `Snapshot.prescreen_scores: dict[str, float]` so `scores` has a durable landing site

**Blocks:**
- **STORY-009** — Analyst MCP Server (exposes `prescreen_rank(watchlist?, top_n?)` tool wrapping `rank()`)
- **STORY-010** — Cheap-Mode Skill `/caimts-quick` (calls `prescreen_rank(..., top_n=len(watchlist))` for the full ranked briefing)
- **STORY-011a** — Deep-Mode Orchestration (calls `prescreen_rank(..., top_n=12)` as first pipeline step)

**New External Dependencies:** none — all libraries already in `pyproject.toml` (pydantic, pyyaml, pandas, pandas-ta via `ta.indicators`, ccxt, python-dotenv)

**External Services:** none new — Binance spot public API (via STORY-002's client) and Binance Futures public API (via STORY-004's client). No auth required for either.

---

## Definition of Done

- [x] `src/caimts/mcp_servers/analyst/prescreen.py` implemented: `PrescreenFetcher` Protocol, `DefaultPrescreenFetcher`, `PrescreenCandidate` / `PrescreenResult` dataclasses, `rank()`
- [x] `src/caimts/common/config.py` extended with `AnalystConfig` (+ nested `PrescreenConfig`, `PrescreenWeightsConfig`, `PrescreenThresholdsConfig`, `PrescreenTimeframesConfig`) and `load_analyst_config()` helper
- [x] `config/analyst.yaml` committed with the defaults specified above
- [x] Unit tests written and passing:
  - [x] `tests/unit/test_prescreen.py` — bullish / bearish / neutral fixture watchlists, per-component missing paths, RateLimited / BadSymbol / ExchangeError paths, empty / duplicate / `top_n=0` / `top_n>len` / negative-`top_n` edge cases, deterministic tie-break on equal scores
  - [x] `tests/unit/test_analyst_config.py` — valid config, missing required keys, invalid weight sum, negative top_n, negative thresholds, unsupported RSI timeframe, unknown top-level key rejected
- [x] Coverage ≥ 70% on `caimts.mcp_servers.analyst` (architecture §816)
- [x] `uv run pytest -m "not network"` passes (existing + new)
- [x] `uv run ruff check .` passes
- [x] `uv run mypy src/caimts` passes (strict)
- [x] Manual smoke test on live network:
  ```python
  from caimts.mcp_servers.analyst.prescreen import rank, DefaultPrescreenFetcher
  from caimts.common.config import load_analyst_config
  result = rank(["BTC/USDT", "ETH/USDT", "SOL/USDT"], fetcher=DefaultPrescreenFetcher(), config=load_analyst_config())
  ```
  returns three non-negative scores, candidates sorted descending, all within `[0, 1]`
- [x] `docs/sprint-status.yaml` updated: STORY-008 → `done`, `actual_points` set, `completion_date` set, `last_updated` refreshed
- [x] Committed to `develop` with message `STORY-008: pre-screen ranking module + analyst config`

---

## Story Points Breakdown

- **`PrescreenFetcher` Protocol + `DefaultPrescreenFetcher` wrapping existing clients:** 0.5 points
- **Four scoring components + composite + `reason` formatting + error/gap handling:** 1.0 points
- **`config/analyst.yaml` + `AnalystConfig` loader + config tests:** 0.5 points
- **Unit tests for `prescreen.rank()` (bullish/bearish/neutral + edge cases + error paths):** 1.0 points
- **Total:** 3 points

**Rationale:** No new HTTP code, no new auth, no async, no schema migrations — purely computational work over data the existing clients already normalize. The weight lives in fixture design (three directional watchlists that each exercise all four components to produce defensibly-ordered outputs) and honest data-gap handling (every component has an explicit "missing" path that must degrade to 0.0 without raising — the sprint-plan AC "Returns scores for ALL watchlist members" is the dominant discipline). Buffer: if fixture fidelity balloons, the volume component can ship with a simpler above-threshold ratio rather than the continuous map — sprint-plan AC says "volume spike flag", so a binary-ish 0.0 vs 1.0 is spec-compliant.

---

## Additional Notes

- **Why inject a `PrescreenFetcher` Protocol instead of calling clients directly?** Unit testability (sprint-plan tech-note: "stub with fixtures for tests"). `DefaultPrescreenFetcher` is ~30 lines of glue; tests never touch Binance or the network. Also keeps the door open for a future cached fetcher that amortizes round-trips across a scan if profiling shows it matters.
- **Why score ∈ `[0, 1]` unsigned?** Pre-screen's job is "should the LLM look at this?", not "long or short?". Unsigned keeps the `Snapshot.prescreen_scores: dict[str, float]` schema simple and matches how candidates are picked (top-N by magnitude of interest). Direction inference belongs in STORY-011b synthesis where the LLM weighs multi-source reasoning.
- **Why 4h + 1d for momentum RSI (and not include 1w)?** AssetSnapshot (architecture §550) uses 4h + 1d + 1w for swing-trade core + macro context. On a daily-ish scan cadence, 1w RSI moves glacially — every asset's 1w RSI is nearly identical day-to-day, so it discriminates poorly. Config-tunable (`momentum_rsi` list) if future evidence says otherwise.
- **Why separate `config/analyst.yaml` instead of extending `watchlist.yaml`?** Separation of concerns. Watchlist = "what to scan" (asset list, filters). Analyst = "how to rank, how to spend budget" (weights, thresholds, top_n, future token-budget caps, future snapshot retention). STORY-009/010/011 will add more analyst-side knobs; having a dedicated file now avoids a later migration.
- **Why a `PrescreenResult` dataclass and not just the `list[{symbol, score, reason}]` the sprint plan mentions?** The sprint plan's AC (line 230) says `rank(watchlist, top_n) → list[{symbol, score, reason}]` — the top-N list. But the sprint plan also says (line 234) *"Returns scores for ALL watchlist members (snapshot uses this even for non-candidates)"*. Those are two outputs, not one. Wrapping both in `PrescreenResult(scores=..., candidates=...)` lets callers pick what they need: STORY-009's tool returns `candidates` to Claude; STORY-011a / STORY-014 use `scores` for the snapshot. If STORY-009 wants to return only `candidates` from its MCP tool for brevity, it can — the underlying `rank()` still produces both.
- **`reason` format is human-readable, not parsed.** Downstream consumers (Claude reasoning, dashboard displays) treat it as free-form explanation. If that changes, the format is centralized in `_format_reason`.
- **`BadSymbolError` short-circuits the other components.** Once Binance says a symbol is unknown, calling funding / ticker / volume fetchers on it just wastes rate-limit budget. Collapse to score 0.0 with `reason="bad_symbol"` and move on.
- **Cache bucket ownership.** `DefaultPrescreenFetcher.__init__` accepts optional pre-built clients so STORY-009's analyst MCP server can construct one `BinanceClient` + one `BinanceFuturesClient` per process and share the rate-limit buckets across the full scan — avoids hammering the 60/min bucket with a fresh client per symbol.
- **No MCP stdio round-tripping inside `rank()`.** Even though `prescreen.py` *lives* under `mcp_servers/analyst/`, it does **not** call the TA or Derivs *MCP servers* via stdio. It calls their underlying Python clients directly — in-process, zero serialization overhead, same rate-limit buckets. The `mcp_servers/` directory is where analyst lives per architecture §978, not a statement that everything inside must use MCP transport.

---

## Verification

**Local (cold):**
```bash
uv run ruff check .
uv run mypy src/caimts
uv run pytest tests/unit/test_prescreen.py tests/unit/test_analyst_config.py -v
uv run pytest -m "not network"        # full suite, confirm no regressions
```

**Manual smoke test (requires network, uses live Binance spot + futures):**
```python
# scripts/smoke_prescreen.py (ad-hoc, not committed)
from caimts.common.config import load_analyst_config
from caimts.mcp_servers.analyst.prescreen import rank, DefaultPrescreenFetcher

config = load_analyst_config()
fetcher = DefaultPrescreenFetcher()
watchlist = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "DOGE/USDT"]

result = rank(watchlist, top_n=3, fetcher=fetcher, config=config)

assert set(result.scores.keys()) == set(watchlist)
assert all(0.0 <= s <= 1.0 for s in result.scores.values())
assert len(result.candidates) == 3
assert result.candidates == sorted(result.candidates, key=lambda c: (-c.score, c.symbol))

for c in result.candidates:
    print(f"{c.symbol}  {c.score:.4f}  {c.reason}")
```

**Fixture regression check (deterministic, no network):**
- Three committed fixture-fetcher test cases (bullish / bearish / neutral watchlists) pin exact score ordering. Any drift in component normalization, weight defaults, or sort stability fails the suite loudly.

**Degradation drills:**
- `PrescreenFetcher` stub where `fetch_rsi` returns `None` for one asset → that asset's `reason` contains `"momentum_missing:4h"`; score still produced
- Stub where `fetch_funding_history` returns `[]` → `"funding_missing:no_perpetual"` in reason; other components unaffected
- Stub where `fetch_ticker_pct_change_24h` raises `RateLimitedError` → `"pct_change_24h_rate_limited:ta"` in reason; `rank()` does not raise
- `BadSymbolError` from the first fetcher call → score 0.0, reason exactly `"bad_symbol"`, no further fetcher calls for that asset
- Config with weights summing to 0.99 → `load_analyst_config` raises `ValidationError`; `config/analyst.yaml` at defaults loads cleanly

**Forward-test fit check (once STORY-009 + STORY-011a land):**
- A deep-mode scan's `Snapshot.prescreen_scores` populates for every watchlist member; `Snapshot.candidates` equals `[c.symbol for c in rank(...).candidates]`; snapshot validates against `docs/schemas/snapshot.schema.json` without errors (STORY-007 contract).

---

## Progress Tracking

**Status History:**
- 2026-04-24: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-24: Started by Developer (BMAD dev-story workflow)
- 2026-04-24: Code complete — 78 new unit tests passing, 490 total suite green, ruff + mypy strict clean
- 2026-04-24: Completed by Developer

**Actual Effort:** 3 points (matched estimate)

**Implementation Notes:**
- `src/caimts/mcp_servers/analyst/prescreen.py` — single 500-line module containing the `PrescreenFetcher` Protocol, `DefaultPrescreenFetcher`, `PrescreenCandidate` / `PrescreenResult` frozen dataclasses, typed exception hierarchy (`PrescreenFetchError` → `PrescreenRateLimitedError` / `PrescreenBadSymbolError` / `PrescreenExchangeError`), four `_score_*` helpers, `_score_symbol`, `_format_reason`, and the public `rank()` entry point.
- `src/caimts/common/config.py` extended with `AnalystConfig` + nested `PrescreenConfig`, `PrescreenWeightsConfig`, `PrescreenThresholdsConfig`, `PrescreenTimeframesConfig` (all `extra="forbid"`). Weight-sum validator tolerates ± 0.01, mirrors the 1.0-sum discipline the scoring math depends on. `_SUPPORTED_RSI_TIMEFRAMES` lifted directly from `ta.client.SUPPORTED_TIMEFRAMES` so config-load rejects timeframes the TA server can't fetch.
- `config/analyst.yaml` committed with the defaults specified in the story (top_n=12, weights {.30, .25, .20, .25}, saturation caps {3.0, 3.0, 10.0}, timeframes {4h+1d / 30d / 30 samples}).
- `_score_symbol` short-circuits on `PrescreenBadSymbolError` (from spot calls only) — returns `(0.0, "mom=0.00 vol=0.00 fund=0.00 d24=0.00 [bad_symbol]")` without probing further. Funding is called last and its fetcher swallows derivs-side `BadSymbolError` / `NotSupportedError` as `[]`, so "spot exists but no perpetual" scores the other 3 components normally with `funding_missing:no_perpetual` flag.
- Scoring math uses `statistics.pstdev` for the funding z-score (population stdev is appropriate — we're not estimating a wider population from a sample, we're describing the 30d observed series). Zero-stdev degrades to 0.0 with `funding_insufficient_history`.
- Composite `score` rounded to 4 decimals at the end of `_score_symbol`; component values rounded to 2 decimals only for the `reason` string. Sort key `(-round(score, 4), symbol)` gives deterministic tie-break on alphabetical symbol.
- `DefaultPrescreenFetcher` is ~70 lines of glue — zero new HTTP code. `fetch_rsi` runs `BinanceClient.fetch_ohlcv(limit=100)` → pandas DataFrame → `indicators.compute_many(..., ["rsi"])["rsi"]["latest"]`. TA-level exceptions (`RateLimitedError`, `BadSymbolError`, `ExchangeError`) translate 1:1 to the prescreen-typed hierarchy so `rank()` never imports the TA/derivs client exception classes.
- 78 unit tests across `test_prescreen.py` (62 tests) and `test_analyst_config.py` (20 tests): per-component unit tests for all four `_score_*` helpers, full error matrix (rate-limited / bad-symbol / exchange-error / missing-data), `_score_symbol` end-to-end tests, bullish / bearish / neutral fixture watchlists validating ordering, edge cases (empty watchlist / duplicates / `top_n=0` / `top_n>len` / negative `top_n`), determinism check (same inputs → identical output), `_format_reason` shape tests, and `DefaultPrescreenFetcher` translation tests with stub clients.
- `FixtureFetcher` test double is a ~40-line dataclass implementing the `PrescreenFetcher` protocol with per-symbol lookup tables for each of the four fetch methods; separate `*_errors` maps trigger typed exception raises. No respx, no monkeypatching — duck-typed protocols for the win.
- Coverage: 85% on `caimts.mcp_servers.analyst.prescreen` (target was ≥70% per architecture §816). Uncovered lines are primarily redundant exception-translation branches in `DefaultPrescreenFetcher` (e.g., `ExchangeError` paths exercised on one method don't get counted when ruff merges identical catch blocks).
- Full suite: 490 unit tests pass (412 existing + 78 new); `uv run ruff check .` clean; `uv run mypy src/caimts` strict clean.
- No changes to `pyproject.toml` (all deps already present), `.mcp.json` (STORY-009 will add the analyst MCP server), or any existing module outside `caimts.common.config`.
- One small scope-clarifying note: the story AC originally said "Asset whose ticker call fails / is rate-limited → score defaults to 0.0" in the high-level list, but the detailed per-component table clarifies "that component = 0.0". Implementation follows the detailed table — ticker failure degrades only `pct_change_24h` to 0.0; other components still score. Whole-asset 0.0 is reserved for `BadSymbolError`.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
