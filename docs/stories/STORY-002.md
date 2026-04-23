# STORY-002: TA/Price MCP Server

**Epic:** EPIC-001 — Data Foundation (MCP Layer)
**Priority:** Must Have
**Story Points:** 5
**Status:** Defined
**Assigned To:** Unassigned
**Created:** 2026-04-23
**Sprint:** 1 (2026-04-23 → 2026-05-07)

---

## User Story

As an **analyst (Claude)**
I want **a TA MCP server that exposes Binance price and indicator tools**
So that **I can query spot prices, OHLCV candles, technical indicators, market summaries, and orderbook depth during analysis runs without bespoke glue code in each skill**.

---

## Description

### Background

CAIMTS is built around MCP servers as the data substrate — every external API call made by the analyst flows through an MCP tool. STORY-001 delivered the project scaffold (pydantic schemas, token-bucket, atomic I/O, progress helper). STORY-002 delivers the first real MCP server: the TA/Price server, backed by ccxt (Binance spot) and pandas-ta for indicator computation.

This is also the team's first hands-on contact with the official Python MCP SDK. The sprint plan flags this explicitly (sprint-plan line 594) — expect MCP-SDK-specific friction to eat into the point estimate.

### Scope

**In scope:**
- `caimts.mcp_servers.ta` Python package with a FastMCP-style stdio server
- Four tools: `get_ohlcv`, `get_indicators`, `get_market_summary`, `get_orderbook_depth`
- ccxt client for Binance spot (no Futures — that's STORY-004)
- pandas-ta for indicators: RSI, MACD, EMA(20/50), SMA(50/200), Bollinger Bands, ATR
- Per-service token-bucket rate limiting (Binance: 60/min, CoinGecko: 30/min)
- Within-run 60-second TTL response cache
- CoinGecko market-cap lookup for `get_market_summary` (degrades to `null` on failure)
- `.mcp.json` at project root registering the server with Claude Code
- Unit tests against OHLCV fixtures; integration test marked `@pytest.mark.network`

**Out of scope:**
- Binance Futures endpoints (funding, OI, liquidations → STORY-004)
- Batch/multi-symbol tool variants (flagged as a future optimization in architecture line 1239)
- Derived signals or recommendations (the server returns raw data + indicators; reasoning is the analyst's job)
- Cross-run caching or on-disk persistence (intentionally within-run only per architecture line 868–870)
- Non-Binance exchange support (ccxt makes this cheap to add later)

### User Flow

Driven by Claude during an analysis run — not a human-facing flow. The analyst skill invokes tools like:

1. `get_market_summary("BTC/USDT")` → spot price, 24h change, 24h volume, market cap
2. `get_ohlcv("BTC/USDT", "1d", 200)` → 200 daily candles as JSON-safe rows
3. `get_indicators("BTC/USDT", "1d", ["rsi", "macd", "ema50", "ema200", "bbands", "atr"])` → latest value + full series for each indicator
4. `get_orderbook_depth("BTC/USDT", 20)` → top 20 bids/asks snapshot

When Binance is rate-limited, tools return a structured `{status: "rate_limited", retry_after: N}` envelope — never raise — so the analyst skill can treat that as a data gap (per FR-007) and continue with partial information. CoinGecko rate-limiting specifically degrades `market_cap` to `null` without failing the whole `get_market_summary` call.

---

## Acceptance Criteria

- [ ] Server launches via `uv run python -m caimts.mcp_servers.ta.server` and blocks on stdio without error
- [ ] `.mcp.json` at project root registers the server; Claude Code picks it up on session start
- [ ] `get_ohlcv(symbol, timeframe, limit)` returns `{status: "ok", data: list[{timestamp_ms, open, high, low, close, volume}]}` with fully JSON-safe values (no numpy types)
- [ ] Timeframes `4h`, `1d`, `1w` supported at minimum; additional timeframes gated by a `SUPPORTED_TIMEFRAMES` constant
- [ ] Invalid timeframes return `{status: "error", reason: "unknown_timeframe"}` — no exception
- [ ] `get_indicators(symbol, timeframe, indicators[])` returns a dict keyed by indicator name, value `{latest: float, series: list[float]}`, computed via pandas-ta from cached OHLCV
- [ ] Indicator set supports: `rsi`, `macd`, `ema20`, `ema50`, `sma50`, `sma200`, `bbands`, `atr`
- [ ] `get_market_summary(symbol)` returns `{last, percentage_24h, base_volume, quote_volume, market_cap, market_cap_reason}`; `market_cap_reason` is `null` on success, otherwise one of `"no_coingecko_match" | "ambiguous_coingecko_match" | "rate_limited"`
- [ ] `get_orderbook_depth(symbol, depth)` returns `{bids, asks, timestamp_ms}` with `bids`/`asks` as `list[[price, size]]`
- [ ] Per-service token buckets in place: Binance 60/min, CoinGecko 30/min; drain produces structured `rate_limited` envelopes (never raises)
- [ ] Within-run cache: repeated calls with identical args within 60s hit memory, verified by a unit test counting ccxt fetches
- [ ] Fixture-based unit tests cover: cache expiry, each indicator's output shape/bounds, rate-limit envelopes, OHLCV JSON-safety, CoinGecko match/ambiguous/rate-limit paths
- [ ] Network-gated integration test hits real Binance + CoinGecko; passes only when `@pytest.mark.network` is selected
- [ ] `uv run ruff check .` and `uv run mypy src/caimts` pass clean on the new code

---

## Technical Notes

### Components

- **New package:** `src/caimts/mcp_servers/ta/`
  - `server.py` — FastMCP instance, tool registrations, `main()`
  - `client.py` — lazy-init ccxt Binance client + its TokenBucket + cache
  - `coingecko.py` — httpx client + symbol→id map + market-cap lookup + its own TokenBucket
  - `indicators.py` — pure pandas-ta wrappers
  - `cache.py` — in-memory TTL dict (`time.monotonic`-based)
  - `schemas.py` — pydantic I/O models
- **Reused:** `caimts.common.rate_limit.TokenBucket`, `caimts.common.progress.emit`
- **Config:** `.mcp.json` at project root

### MCP Tools Exposed

| Tool | Signature |
|---|---|
| `get_ohlcv` | `(symbol: str, timeframe: str, limit: int = 200) → dict` |
| `get_indicators` | `(symbol: str, timeframe: str, indicators: list[str], limit: int = 200) → dict` |
| `get_market_summary` | `(symbol: str) → dict` |
| `get_orderbook_depth` | `(symbol: str, depth: int = 20) → dict` |

All tools return a JSON envelope:
```python
{"status": "ok", "data": ...}
{"status": "rate_limited", "retry_after": 1.0}
{"status": "error", "reason": "unknown_timeframe"}
```

### Third-Party Services

- **Binance** (via ccxt, spot endpoints) — public, no auth. Per-IP weight limit ~1200/min; we cap at 60 calls/min conservatively.
- **CoinGecko** (via httpx) — free-tier, no auth. ~30 calls/min. Only used by `get_market_summary` for market cap.

### Data Handling

- OHLCV: ccxt returns `list[[ts_ms, o, h, l, c, v]]`; convert to keyed dicts before returning so tool callers never deal with positional tuples.
- Indicators: compute on pandas DataFrame; convert any numpy scalar / NaN to plain `float` / `None` before serialization.
- Cache key: `(tool_name, *args)` tuple; values carry a monotonic expiry timestamp.

### Rate Limiting & Error Handling

- Every outbound call calls `bucket.acquire()` first; on `False` the tool returns a `rate_limited` envelope immediately (retry_after = 1.0s for the Binance bucket, matching 60-token/60s refill cadence).
- ccxt exceptions are caught and mapped to `{status: "error", reason: <exception_class_name>}` — no raw exception messages leak into tool output (NFR-004).
- CoinGecko failures (network, rate-limit, unknown symbol) degrade to `market_cap: null` with a populated `market_cap_reason`. The Binance-sourced fields always populate.

### Security / Secret Handling

- No API keys required for this story (both Binance public + CoinGecko free-tier are unauthenticated).
- Future-proofing: if authenticated endpoints are added later, read keys from env only (per NFR-004); never log them; never include them in tool output.

### Edge Cases

- Unknown symbol on Binance → ccxt raises `BadSymbol`; map to `{status: "error", reason: "BadSymbol"}`.
- Empty orderbook response (illiquid market) → return `{status: "ok", data: {bids: [], asks: [], timestamp_ms: ...}}`.
- CoinGecko symbol collision (e.g., multiple coins share the `BTT` ticker) → `market_cap_reason: "ambiguous_coingecko_match"`.
- Server restart mid-scan → cache is in-memory only; next call after restart is a cache miss. Acceptable (within-run TTL is a best-effort optimization, not a correctness guarantee).

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): provides `TokenBucket`, `emit`, pyproject skeleton.

**Blocks:**
- **STORY-008** — Pre-screen Ranking Logic (calls `get_ohlcv` / `get_indicators` internally)
- **STORY-009** — Analyst MCP Server (pre-screen helper surfaces the TA tools)
- **STORY-010** — Cheap-Mode Skill (quick mode pulls TA basics)
- **STORY-011a / b** — Deep-Mode Orchestration & Synthesis (deep mode fans out TA calls per candidate)

**New External Dependencies:**
- `mcp>=1.0` — official MCP Python SDK
- `ccxt>=4` — exchange abstraction
- `pandas>=2`, `pandas-ta>=0.3` — indicators
- `httpx>=0.27` — CoinGecko HTTP client
- Dev: `pytest-asyncio>=0.23`, `respx>=0.21`

**External Services:**
- Binance public API (no auth, no signup)
- CoinGecko free-tier (no auth, no signup)

---

## Definition of Done

- [ ] All 5 source modules (`server.py`, `client.py`, `coingecko.py`, `indicators.py`, `cache.py`, `schemas.py`) implemented
- [ ] `.mcp.json` committed at project root
- [ ] `pyproject.toml` updated with new dependencies; `uv sync` succeeds on a clean checkout
- [ ] Unit tests written and passing (target ≥80% coverage on new modules):
  - [ ] `test_ta_cache.py`
  - [ ] `test_ta_indicators.py` (fixture-based)
  - [ ] `test_ta_coingecko.py` (respx-mocked)
  - [ ] `test_ta_server.py` (cache, rate-limit, error envelopes, CoinGecko degradation paths)
- [ ] Integration test `test_ta_integration.py` marked `@pytest.mark.network`, green on live run
- [ ] `uv run pytest -m "not network"` passes
- [ ] `uv run ruff check .` passes
- [ ] `uv run mypy src/caimts` passes
- [ ] Manual end-to-end: fresh Claude Code session picks up the server, `get_market_summary("BTC/USDT")` returns `status=ok` with `market_cap > 0`
- [ ] `docs/sprint-status.yaml` updated: STORY-002 → `done`
- [ ] Committed to `develop` with a descriptive commit message

---

## Story Points Breakdown

- **ccxt client + rate-limited wrapper:** 1 point
- **CoinGecko client + symbol map:** 1 point
- **pandas-ta indicator module:** 1 point
- **FastMCP server wiring + 4 tools + `.mcp.json`:** 1 point
- **Fixture + unit tests + integration test:** 1 point
- **Total:** 5 points

**Rationale:** The risk note on MCP SDK learning curve is baked into the estimate — the SDK-wiring line-item is 1 full point even though the surface area is small. If the SDK trips us up, buffer comes from the integration-test item (which is straightforward if the unit tests are solid).

---

## Additional Notes

- **Exchange portability:** keep ccxt-specific calls isolated in `client.py`. The rest of the package should only see `get_ohlcv_raw()`, `fetch_ticker_raw()`, `fetch_orderbook_raw()` wrappers — swapping to Bybit/Coinbase later means editing one file.
- **Cache single-threadedness:** stdio MCP is single-threaded by the SDK's default event loop. No explicit locking in `cache.py`. If we ever switch to a streamable-HTTP transport with concurrent dispatch, revisit.
- **Indicator defaults:** `ema20/ema50`, `sma50/sma200`, `bbands(20, 2)`, `rsi(14)`, `macd(12, 26, 9)`, `atr(14)` — standard parameters; avoid exposing per-indicator knobs in v1 to keep the tool surface compact.

---

## Progress Tracking

**Status History:**
- 2026-04-23: Created by Scrum Master (BMAD create-story workflow)

**Actual Effort:** TBD (captured during dev-story)

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
