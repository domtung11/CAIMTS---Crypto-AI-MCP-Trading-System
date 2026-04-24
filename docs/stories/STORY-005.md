# STORY-005: News & Sentiment MCP Server

**Epic:** EPIC-001 — Data Foundation (MCP Layer)
**Priority:** Must Have
**Story Points:** 5
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-24
**Completed:** 2026-04-24
**Sprint:** 3 (2026-05-21 → 2026-06-04) — delivered ahead of sprint start

---

## User Story

As an **analyst (Claude)**
I want **a news/sentiment MCP server exposing recent news, social sentiment, and trending topics**
So that **I can factor narrative shifts and market mood into deep-mode reasoning without bespoke scraping code in each skill**.

---

## Description

### Background

STORY-005 is the last MCP server in EPIC-001 — the fourth and final data-substrate server after TA/Price (STORY-002), On-Chain (STORY-003/003b/003c/003d), and Derivatives (STORY-004). The analyst skill's deep-mode path (STORY-011a/b) consumes `AssetSnapshot.news_sentiment`, which is currently frozen as `dict | null` in the STORY-007 schema contract; STORY-005 populates that sub-panel.

Signals driven purely by TA + on-chain + derivatives miss narrative-driven moves — SEC rulings, exchange collapses, protocol exploits, and macro headlines routinely override technical setups. FR-004 mandates a news/sentiment substrate so the analyst can flag "price and narrative disagree" or "both point the same way" in deep mode. This story delivers that substrate, introducing the first non-numeric data surface to CAIMTS — text with sentiment scoring — which needs disciplined shape control so the archival JSON contract (STORY-014) stays sane.

The free-tier-first iteration philosophy established by STORY-003c/003d (CoinMetrics-keyless + Alchemy-low-quota over plan-gated Santiment) applies here too: Reddit's 60/min authenticated quota is ample at CAIMTS scan cadence, RSS feeds are unlimited and unauthenticated, and `alternative.me`'s Fear & Greed endpoint is keyless. No paid dependencies required for MVP.

### Scope

**In scope:**
- `caimts.mcp_servers.news` Python package with a FastMCP stdio server
- Three tools: `get_recent_news`, `get_social_sentiment`, `get_trending_topics`
- RSS provider: 5+ free crypto news feeds via `feedparser` with ETag/Last-Modified per-feed caching, content-hash dedup, HTML-stripped summaries
- Reddit provider: OAuth2 client-credentials flow via httpx, 60/min TokenBucket, token caching with expiry-minus-60s refresh, sampling from `/r/{sub}/hot` (score-biased) rather than `/r/{sub}/new` (noise-heavy)
- Fear & Greed Index provider: keyless fetch from `alternative.me/fng` as a trending-topic sidecar
- VADER-based sentiment scoring with a crypto-slang lexicon booster (HODL, moon, rekt, rug, etc.)
- `NewsProvider` Protocol + `CompositeNewsProvider` + `NullNewsProvider` mirroring the `OnChainProvider` pattern so paid providers (CryptoPanic Pro, LunarCrush) slot in later without tool-signature changes
- `build_reddit_or_stub` helper returning a `RedditAuthErrorProvider` stub when `REDDIT_CLIENT_ID`/`REDDIT_CLIENT_SECRET` are unset (mirrors `build_alchemy_or_stub`)
- `config/news.yaml` — RSS feeds, subreddits, asset→keyword map
- Word-boundary `KeywordMatcher` (regex, case-insensitive) so "ETH" doesn't match "METHOD"
- Per-asset keyword filtering for Reddit posts (sentiment) and RSS items (news)
- `.mcp.json` update registering the server with Claude Code
- Unit tests with respx-mocked Reddit + committed RSS/Reddit fixture files; integration test marked `@pytest.mark.network`

**Out of scope:**
- CryptoPanic / NewsAPI / GDELT / LunarCrush (punted to STORY-005b if post-Sprint-3 signal is thin — CryptoPanic free-tier is 100/day, NewsAPI has 24h delay, GDELT is huge and unfocused)
- On-disk persistence of RSS ETag state across MCP-server restarts (single-run in-memory only, per architecture §868)
- CoinGecko-derived asset-keyword fallback (scope creep; punt to follow-up if the config-only foot-gun bites)
- Twitter/X sentiment (paid API, not needed for MVP)
- Historical news search (Reddit's search endpoint is weak and rate-limited; deferred until demanded)
- Summarization or classification of news items (that's the analyst's job — the server returns raw text)
- Author handles in `sample_posts` (deliberately stripped — Reddit usernames are public but archiving them into the forward-test corpus is a needless privacy concern)

### User Flow

Driven by Claude during deep-mode analysis — not human-facing. The analyst skill invokes:

1. `get_recent_news("BTC", 24)` → list of `{source, timestamp, headline, url, summary}` items from RSS feeds in the last 24h mentioning BTC (via `KeywordMatcher`)
2. `get_social_sentiment("BTC", 24)` → `{score: -0.3, sample_count: 47, sample_posts: [{title, permalink, score, num_comments, created_utc}, ...]}` from r/bitcoin + r/cryptocurrency
3. `get_trending_topics(24)` → `{top_subreddit_topics: [{topic, mentions, sample_permalink}], fear_greed_index: 42, fear_greed_category: "fear"}` market-wide

When Reddit is rate-limited, the two Reddit-backed tools return `{status: "rate_limited", retry_after: N}` — never raise. When `REDDIT_CLIENT_ID` is unset, they return `{status: "ok", data: null, reason: "reddit_auth_missing", provider: "reddit"}` — same null-with-reason shape STORY-003c/003d established. RSS feed failures degrade per-feed (skip + `emit()` a warning); if every feed fails, `get_recent_news` returns `{status: "ok", data: null, reason: "all_feeds_failed", provider: "rss"}`.

---

## Acceptance Criteria

- [ ] Server launches via `uv run python -m caimts.mcp_servers.news.server` and blocks on stdio without error
- [ ] `.mcp.json` at project root registers the server; Claude Code picks it up on session start
- [ ] `get_recent_news(symbol, hours)` returns `{status: "ok", data: list[{source, timestamp, headline, url, summary}]}` — summaries HTML-stripped to plain text
- [ ] RSS items dedup via `blake2b((source, normalized_headline, url))` within a single run; repeated items skipped
- [ ] At least 5 RSS feeds configured in `config/news.yaml` by default (CoinDesk, Cointelegraph, The Block, Decrypt, Bitcoin Magazine); invalid feed URLs fail individually without breaking the call
- [ ] Per-feed ETag/Last-Modified state tracked on the `RSSProvider` instance; feeds without ETag support get a 5-minute in-memory TTL fallback
- [ ] `get_social_sentiment(symbol, window_hours)` returns `{status: "ok", data: {score: float ∈ [-1.0, 1.0], sample_count: int, sample_posts: list[dict]}}`
- [ ] `sample_posts` entries contain `{title, permalink, score, num_comments, created_utc}` — no `author` field
- [ ] Sentiment score computed via VADER `SentimentIntensityAnalyzer` on concatenated title + selftext, averaged across samples; crypto-slang lexicon booster applied at module load
- [ ] Reddit posts sampled from `/r/{sub}/hot` (engagement-filtered), capped at 100 per subreddit, filtered by `KeywordMatcher.matches(post_text, symbol)` before scoring
- [ ] `KeywordMatcher` uses case-insensitive word-boundary regex — "ETH" does **not** match "METHOD", "BTC" does **not** match "ABTCX"
- [ ] Symbols without config-level keywords return `{status: "ok", data: null, reason: "no_keywords", provider: "config"}` (foot-gun surfaced explicitly, not silently empty)
- [ ] `get_trending_topics(window_hours)` returns `{status: "ok", data: {top_subreddit_topics: list[dict], fear_greed_index: int | null, fear_greed_category: str | null, fear_greed_reason: str | null}}`
- [ ] Fear-greed endpoint failure degrades to `fear_greed_index: null` with populated `fear_greed_reason`; subreddit topics still populate
- [ ] Reddit TokenBucket: 60/min; drain produces `{status: "rate_limited", retry_after: 1.0}` envelopes (never raises)
- [ ] OAuth2 token cached on `RedditClient` with 60-second skew before expiry; refresh on demand, not per request
- [ ] `build_reddit_or_stub` returns `RedditAuthErrorProvider` when `REDDIT_CLIENT_ID` or `REDDIT_CLIENT_SECRET` is unset — tools return null-with-reason `"reddit_auth_missing"` on the Reddit-backed paths
- [ ] `NewsProvider` Protocol + `CompositeNewsProvider` + `NullNewsProvider` implemented; composite wires `[RSSProvider, RedditProvider, FearGreedProvider]` with each provider returning `no_coverage` for methods it doesn't own
- [ ] Within-run response cache (60s TTL, `time.monotonic`-based) verified by unit test counting upstream calls
- [ ] Unit tests (respx-mocked): RSS fetch + parse + dedup + HTML strip, Reddit OAuth token-refresh, Reddit post-fetch + keyword filter + VADER scoring, Fear & Greed fetch + degradation, keyword-matcher boundary behavior, server envelope coverage per tool
- [ ] Committed fixtures: `tests/fixtures/rss_coindesk_sample.xml`, `tests/fixtures/reddit_cryptocurrency_hot_sample.json`, `tests/fixtures/fear_greed_sample.json`
- [ ] Integration test `test_news_integration.py` marked `@pytest.mark.network`, green on live RSS + Reddit + Fear & Greed
- [ ] `uv run pytest -m "not network"` passes; `uv run ruff check .` and `uv run mypy src/caimts` pass clean on new code

---

## Technical Notes

### Components

- **New package:** `src/caimts/mcp_servers/news/`
  - `server.py` — FastMCP instance, tool registrations, `main()`, envelope helpers
  - `provider.py` — `NewsProvider` Protocol + `NewsResult` dataclass + `CompositeNewsProvider` + `NullNewsProvider` (mirrors `onchain/provider.py`)
  - `rss.py` — `RSSClient` (httpx + feedparser + ETag state + HTML stripper) + `RSSProvider` implementing `get_recent_news` only
  - `reddit.py` — `RedditClient` (OAuth2 client-credentials + token cache) + `RedditProvider` implementing `get_social_sentiment` + `get_trending_topics` + `RedditAuthErrorProvider` stub + `build_reddit_or_stub(token_bucket)` factory
  - `fear_greed.py` — keyless `alternative.me/fng` client + `FearGreedProvider` feeding `get_trending_topics`
  - `sentiment.py` — VADER wrapper with crypto-slang lexicon booster + `KeywordMatcher` class (word-boundary regex)
  - `config.py` — loads `config/news.yaml`, pydantic-validated (mirror `WatchlistFile` pattern from STORY-006)
  - `cache.py` — in-memory TTL cache (reuse the pattern from `ta/cache.py`; consider extracting to `caimts.common.cache` if it converges with the TA version during implementation)
  - `schemas.py` — pydantic I/O models: `NewsItem`, `SentimentScore`, `TrendingTopics`, `RedditPost`, `FearGreedReading`
- **New config:** `config/news.yaml` — RSS feeds + subreddits + asset_keywords + trending_topic_window_hours
- **Reused:** `caimts.common.rate_limit.TokenBucket`, `caimts.common.progress.emit`, `caimts.common.env` (autoloads `.env`)
- **Config:** `.mcp.json` — add `caimts-news` entry alongside existing servers

### MCP Tools Exposed

| Tool | Signature |
|---|---|
| `get_recent_news` | `(symbol: str, hours: int = 24, include_reddit: bool = False) → dict` |
| `get_social_sentiment` | `(symbol: str, window_hours: int = 24) → dict` |
| `get_trending_topics` | `(window_hours: int = 24) → dict` |

`include_reddit` on `get_recent_news` is cheap future-proofing — defaults false (RSS-only per sprint-plan AC); if the analyst later wants Reddit posts folded into the news feed, no schema change needed.

All tools return a JSON envelope:
```python
{"status": "ok", "data": ...}
{"status": "ok", "data": None, "reason": "reddit_auth_missing", "provider": "reddit"}
{"status": "rate_limited", "retry_after": 1.0}
{"status": "error", "reason": "invalid_hours_window"}
```

### Third-Party Services

- **RSS feeds** (keyless, unlimited): CoinDesk, Cointelegraph, The Block, Decrypt, Bitcoin Magazine. No auth, no signup. Individual feed outages are first-class (skip + `emit` warning, continue with remaining feeds).
- **Reddit API** (free with OAuth2 client-credentials app). Register a "script" app at https://www.reddit.com/prefs/apps. 60 req/min authenticated is conservative vs Reddit's 100/min cap. Token TTL ~1h; refresh proactively at expiry-minus-60s.
- **alternative.me Fear & Greed** (keyless). Single endpoint: `https://api.alternative.me/fng/?limit=1`. Aggressive 15-minute TTL cache (it's a once-daily index anyway).

### Data Handling

- **RSS items:** normalize via feedparser's entry iteration; extract `title`, `published_parsed`, `link`, `summary`; HTML-strip `summary` via stdlib `html.parser.HTMLParser` subclass (~15 lines, no extra deps).
- **Dedup:** `blake2b((source_name, normalized_headline_lower, url))` → 64-bit hex in an in-process `set` per tool invocation. Cross-feed re-syndications (Cointelegraph mirroring CoinDesk) not caught at v1; documented as a known miss.
- **Reddit posts:** fetch via `/r/{sub}/hot?limit=100`, flatten the `data.children` array, coerce `created_utc` to ISO-8601, strip HTML from `selftext_html` if present.
- **Sentiment score:** VADER's `polarity_scores()["compound"]` in [-1, 1], averaged across sampled posts, rounded to 3 decimals for JSON cleanliness.
- **Keyword matching:** `re.compile(rf"\b(?:{'|'.join(map(re.escape, keywords))})\b", re.IGNORECASE)` — compiled once per symbol and cached on the `KeywordMatcher` instance.

### Rate Limiting & Error Handling

- Reddit: single shared `TokenBucket(rate=60, per=60.0)` at module-init; every `RedditClient.request()` calls `bucket.acquire()` first. Drained → tool returns `rate_limited` envelope immediately (retry_after = 1.0s matching the 60/60s refill cadence).
- RSS: no bucket — ETag-driven caching is the real rate-limiter. Per-feed fallback TTL 5 min for feeds without ETag support.
- Fear & Greed: 15-min TTL cache; upstream failures degrade to `fear_greed_index: null` + `fear_greed_reason: "http_error"` (or `"rate_limited"`/`"timeout"`), not a tool-level error.
- httpx exceptions → `{status: "error", reason: <exception_class_name>}`; never leak raw exception messages (NFR-004).
- OAuth 401 after token refresh failure → bubble as `{status: "error", reason: "reddit_auth_failed"}` (distinct from `reddit_auth_missing` which is the unset-env case).

### Security / Secret Handling

- Reddit OAuth credentials read from env only: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`. Already slotted in `.env.example` (STORY-005 section at lines 16–22).
- Access tokens live on the `RedditClient` instance in memory — never logged, never included in tool output, never written to disk.
- `sample_posts` deliberately exclude `author` to avoid archiving random redditors' usernames into `snapshots/*.json` via the STORY-014 archive (privacy over completeness — the permalink is sufficient for analyst follow-up).
- RSS URLs treated as trusted (configured by author in `news.yaml`). No arbitrary URL fetching — feeds are a fixed allowlist.

### Edge Cases

- Symbol not in `config/news.yaml` asset_keywords → `{status: "ok", data: null, reason: "no_keywords", provider: "config"}`. Documented foot-gun; surfacing it beats silent empty-list returns.
- All RSS feeds fail in one call → `{status: "ok", data: null, reason: "all_feeds_failed", provider: "rss"}`.
- Reddit API returns empty posts for a subreddit (new sub, transient glitch) → included in `sample_count` as 0; doesn't abort the call.
- VADER returns 0.0 for empty/unmatched corpus → `sample_count` decides whether 0.0 is "neutral" or "no data": `sample_count == 0 → data: null, reason: "no_matching_posts"`.
- Fear & Greed endpoint returns stale data (>24h old) → include raw value but add `fear_greed_reason: "stale"` so the analyst can discount it.
- MCP server restart → all caches (RSS ETag state, Reddit token, VADER analyzer) reload from scratch. First few calls are cold; acceptable.
- Unicode in headlines (emojis, non-Latin scripts) → ensure `model_dump(mode="json")` emits UTF-8; test with a fixture containing `"₿"` and Cyrillic.

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): provides `TokenBucket`, `emit`, `atomic_write_json`, `.env` autoload.
- **STORY-007** — Signal Schema & Models (done): froze `AssetSnapshot.news_sentiment` shape as `dict | null`.

**Blocks:**
- **STORY-008** — Pre-screen Ranking Logic (pre-screen doesn't consume news, but sprint 3 runs 005 + 008 + 012 together).
- **STORY-011a** — Deep-Mode Orchestration + Snapshot Assembly (fans out `get_recent_news`/`get_social_sentiment`/`get_trending_topics` per candidate).
- **STORY-011b** — Deep-Mode Synthesis + Signal Emission (reasoning-by-source includes `news_sentiment`).

**New External Dependencies:**
- `feedparser>=6.0,<7` — RSS parsing (sprint-plan-specified)
- `vaderSentiment>=3.3,<4` — sentiment scoring (MIT, pure Python, ~100KB)
- `types-feedparser` (dev) — if available; otherwise add a targeted `[[tool.mypy.overrides]]` entry

**External Services:**
- Reddit OAuth2 "script" app — register at https://www.reddit.com/prefs/apps; creds go in `.env`
- RSS feeds (CoinDesk, Cointelegraph, The Block, Decrypt, Bitcoin Magazine) — no signup
- `api.alternative.me/fng` — no signup

---

## Definition of Done

- [ ] All source modules implemented: `server.py`, `provider.py`, `rss.py`, `reddit.py`, `fear_greed.py`, `sentiment.py`, `config.py`, `cache.py`, `schemas.py`
- [ ] `config/news.yaml` committed with 5+ RSS feeds, 3+ subreddits, asset_keywords for watchlist's top 20 assets
- [ ] `.mcp.json` updated with `caimts-news` entry
- [ ] `pyproject.toml` updated: `feedparser>=6.0,<7` + `vaderSentiment>=3.3,<4` in `dependencies`; `uv sync` succeeds on clean checkout
- [ ] Unit tests written and passing (target ≥80% coverage on new modules):
  - [ ] `test_news_config.py` — yaml load, schema validation, missing-key behavior
  - [ ] `test_news_keyword_matcher.py` — word-boundary correctness (ETH/METHOD, BTC/ABTCX, case insensitivity, special chars)
  - [ ] `test_news_rss.py` — respx-mocked fetch, feedparser parsing, HTML strip, dedup, ETag state, per-feed failure isolation
  - [ ] `test_news_reddit.py` — respx-mocked OAuth token fetch + refresh at expiry-minus-60s, post fetch, keyword filter, rate-limit envelope
  - [ ] `test_news_sentiment.py` — VADER sanity (positive/negative/neutral samples), crypto-slang booster takes effect (e.g. "rekt" is negative)
  - [ ] `test_news_fear_greed.py` — respx-mocked fetch + 15-min cache + degradation
  - [ ] `test_news_server.py` — envelope shapes per tool, null-with-reason paths, `build_reddit_or_stub` branch
- [ ] Committed RSS + Reddit + Fear & Greed fixture files under `tests/fixtures/`
- [ ] Integration test `test_news_integration.py` marked `@pytest.mark.network`, green on live run
- [ ] `uv run pytest -m "not network"` passes (new + existing)
- [ ] `uv run ruff check .` passes
- [ ] `uv run mypy src/caimts` passes (strict)
- [ ] Manual end-to-end: fresh Claude Code session picks up the server, `get_recent_news("BTC", 24)` returns `status=ok` with at least one RSS item, `get_social_sentiment("BTC", 24)` returns a bounded score, `get_trending_topics(24)` returns a Fear & Greed reading
- [ ] `docs/sprint-status.yaml` updated: STORY-005 → `done`, `last_updated` refreshed
- [ ] Committed to `develop` with a descriptive commit message (e.g. `STORY-005: News & Sentiment MCP server (RSS + Reddit + Fear/Greed)`)

---

## Story Points Breakdown

- **RSS client + ETag state + HTML strip + dedup:** 1 point
- **Reddit OAuth2 client + token refresh + TokenBucket:** 1.5 points
- **VADER sentiment + crypto-slang booster + KeywordMatcher:** 1 point
- **FastMCP wiring + 3 tools + envelope helpers + `.mcp.json`:** 0.5 points
- **Fear & Greed provider + config.py + `config/news.yaml`:** 0.5 points
- **Unit + integration tests + committed fixtures:** 0.5 points
- **Total:** 5 points

**Rationale:** The Reddit OAuth line-item is 1.5 points because the token-refresh-at-expiry-minus-60s pattern has a latent bug class (token stays valid forever in tests, starts 401ing after an hour in prod) that's worth testing deliberately. If that part runs long, buffer comes from deferring Fear & Greed to a scope-reduction sub-story (STORY-005b) — the two Reddit-backed tools alone satisfy FR-004's "narrative shift" language, Fear & Greed is additive.

---

## Additional Notes

- **Why VADER over a hand-rolled lexicon:** VADER is the de-facto standard for short, informal social-media text (Reddit comments are literally its design target). Pure-Python, MIT, ~100KB, zero API cost, deterministic. A hand-rolled lexicon means endless "should HODL score +2 or +3?" bikeshedding. The crypto-slang booster (`SentimentIntensityAnalyzer.lexicon.update({"rekt": -3.0, "moon": +2.5, "rug": -3.5, ...})`) gives us domain tuning without rewriting the scorer.
- **Why `hot` not `new` for Reddit sampling:** `/r/{sub}/new` surfaces bots, shill posts, and price-target spam indiscriminately. `/r/{sub}/hot` is engagement-filtered by Reddit's own ranker — rough, but good enough to cut 80% of the obvious noise without building our own spam classifier.
- **Why strip `author` from `sample_posts`:** Reddit usernames are public, but archiving them into `snapshots/*.json` (STORY-014) creates a forward-test corpus with random redditors' handles baked in indefinitely. Permalink is sufficient for analyst follow-up; author identity isn't signal.
- **Why config-only asset keywords (no CoinGecko fallback in MVP):** Deterministic, PR-reviewable, testable. The foot-gun — new watchlist asset silently returns `no_keywords` — is surfaced by the explicit `reason: "no_keywords"` envelope, not hidden. If this bites in practice, a STORY-005b follow-up can wire the existing `ta/coingecko.py` client as a fallback lookup without schema changes.
- **Why defer CryptoPanic/NewsAPI/GDELT:** CryptoPanic free-tier is 100/day (exhausted in an hour at CAIMTS cadence), NewsAPI has 24h delay (defeats "narrative shift"), GDELT is huge and unfocused. All three are STORY-005b candidates if Sprint 3 signal is thin.
- **Cross-feed dedup is best-effort, not exhaustive:** `(source, headline, url)` won't catch Cointelegraph-mirrors-CoinDesk re-syndications. A trigram-Jaccard approach would catch these but is a v1.5 enhancement.
- **The `NewsProvider` Protocol preserves paid-provider swap-in** — the composite pattern proven by STORY-003c/003d. If we ever add LunarCrush or a paid Twitter sentiment firehose, it slots into the composite ahead of Reddit, returns `no_coverage` for methods it doesn't own, and no tool signature changes.
- **Keep filename naming conventions in sync** — STORY-003/c/d used `alchemy.py`, `coinmetrics.py`, `defillama.py` flat under the package. Mirror that: `rss.py`, `reddit.py`, `fear_greed.py` (not `rss/`, `reddit/` subpackages).
- **Cache consolidation note:** `ta/cache.py` and `news/cache.py` will likely converge. During implementation, if the TTL-cache logic is literally identical, extract to `caimts.common.cache`. Don't pre-optimize — ship the copy first, consolidate on the second duplicate.

---

## Verification

**Run locally (cold):**
```bash
# ensure REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET / REDDIT_USER_AGENT are set in .env
uv sync
uv run ruff check .
uv run mypy src/caimts
uv run pytest -m "not network"
uv run pytest -m network   # live RSS + Reddit + Fear/Greed
```

**Manual end-to-end via Claude Code:**
1. Start fresh session in the project dir — `.mcp.json` picks up `caimts-news`
2. From a user turn, invoke the news MCP tools and verify envelopes:
   - `get_recent_news("BTC", 24)` → `status=ok`, `data` is a non-empty list with `source`, `timestamp`, `headline`, `url`, `summary` keys
   - `get_social_sentiment("BTC", 24)` → `status=ok`, `data.score` in [-1, 1], `data.sample_count > 0`, `data.sample_posts` capped list with no `author` key
   - `get_trending_topics(24)` → `status=ok`, `data.fear_greed_index` is an int 0–100, `data.top_subreddit_topics` is a non-empty list

**Degradation drills:**
- Temporarily rename `REDDIT_CLIENT_ID` in `.env` → re-invoke `get_social_sentiment` and verify `{status: "ok", data: null, reason: "reddit_auth_missing", provider: "reddit"}`
- Temporarily point a feed URL in `config/news.yaml` at `http://localhost:1` (unroutable) → verify the tool still returns the other feeds' items and emits a warning via `caimts.common.progress.emit`
- Pick a symbol not in `asset_keywords` (e.g., "XYZ") → verify `{status: "ok", data: null, reason: "no_keywords"}` for both news and sentiment tools

**Forward-test fit check:**
- Run a real deep-mode analysis (once STORY-011a lands) and confirm `AssetSnapshot.news_sentiment` populates with well-shaped nested JSON — no type errors when the archival layer (STORY-014) serializes it.

---

## Progress Tracking

**Status History:**
- 2026-04-24: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-24: Started by Developer (BMAD dev-story workflow)
- 2026-04-24: Code complete — 124 news unit tests + 4 integration tests; 412 total unit tests pass; ruff + mypy strict clean
- 2026-04-24: Completed by Developer

**Actual Effort:** 5 points (matched estimate)

**Implementation Notes:**
- Nine new modules under `src/caimts/mcp_servers/news/`: `server.py`, `provider.py`, `rss.py`, `reddit.py`, `fear_greed.py`, `sentiment.py`, `config.py`, `cache.py`, `schemas.py`. Plus `config/news.yaml` with 5 RSS feeds, 3 subreddits, and 22 assets' keywords.
- `NewsProvider` Protocol + `CompositeNewsProvider` + `NullNewsProvider` mirrors `onchain/provider.py` 1:1 — same `NewsResult(value, reason, provider)` dataclass, same fall-through semantics, same Null safety net.
- `build_reddit_or_stub` mirrors `build_alchemy_or_stub` — missing creds return `RedditAuthErrorProvider` whose tools surface `reddit_auth_missing` null-with-reason.
- VADER scoring wrapped in `SentimentScorer` with a ~30-word crypto-slang lexicon booster (rekt, moon, rug, wagmi, hodl, shitcoin, ngmi, ...). Lexicon keys lowercased because VADER lowercases tokens internally.
- `KeywordMatcher` uses compiled word-boundary regex per symbol (one compile per unique ticker, cached on the instance). ETH does NOT match "method"; BTC does NOT match "abtcx". Pinned by 20+ regression tests.
- RSS uses `feedparser` for format normalization + stdlib `html.parser.HTMLParser` subclass for HTML-to-text. Per-feed ETag / Last-Modified state so polite clients don't re-parse unchanged feeds; 5-min TTL fallback for feeds without conditional support.
- Reddit OAuth2 client-credentials with token cached on the instance, refreshed at `expiry - 60s` (the latent-bug class the story called out). 60/min TokenBucket + 5-min listing cache. `sample_posts` entries deliberately exclude `author` — permalinks are enough for analyst follow-up, archiving random usernames into forward-test corpus would be unnecessary PII.
- Sampling from `/r/{sub}/hot` (engagement-filtered) not `/r/{sub}/new` (spam-heavy); `score >= 1` floor trims the obvious shill.
- Fear & Greed sidecar via `alternative.me/fng` (keyless), 15-min TTL cache. Server merges Reddit subreddit topics with F&G in `get_trending_topics` so either sub-panel can degrade independently.
- Envelope shapes identical to onchain server: `{status: ok, data, provider}`, `{status: ok, data: null, reason, provider}`, `{status: rate_limited, retry_after}`, `{status: error, reason}`.
- `.mcp.json` updated with `caimts-news` entry; server launches via `uv run python -m caimts.mcp_servers.news.server`.
- `pyproject.toml` adds `feedparser>=6.0,<7` and `vaderSentiment>=3.3,<4` to dependencies; mypy overrides for both (neither ships types).
- Coverage: 85% on news package (schemas.py at 0% because tool calls use dicts rather than instantiating models — schemas stay as documentation for downstream consumers).
- 124 unit tests across 7 files: `test_news_config.py`, `test_news_keyword_matcher.py`, `test_news_sentiment.py`, `test_news_fear_greed.py`, `test_news_rss.py`, `test_news_reddit.py`, `test_news_provider.py`, `test_news_server.py`. Plus 4 `@pytest.mark.network` integration tests covering live RSS + Reddit + Fear & Greed (Reddit tests skip gracefully when creds unset).
- Committed fixtures: `tests/fixtures/rss_coindesk_sample.xml`, `tests/fixtures/reddit_cryptocurrency_hot_sample.json`, `tests/fixtures/fear_greed_sample.json`.
- `uv run ruff check .` passes; `uv run mypy src/caimts` passes strict.
- No code modifications to pre-existing modules outside `pyproject.toml` + `.mcp.json` + sprint-status.yaml.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
