"""Reddit clients + NewsProvider (STORY-005).

Two access paths:

1. **OAuth2** (RedditClient) — traditional app-credentials flow.
   Requires REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT.
   Higher rate limit (100/min), cached token lifecycle, `oauth.reddit.com`.

2. **Keyless** (KeylessRedditClient) — public JSON feeds, no auth.
   Fetches `www.reddit.com/r/<sub>/hot.json` with a plain User-Agent
   header.  Same response shape as OAuth2, identical parsing.  Zero
   credential friction — works immediately with no setup.

`build_reddit_or_stub()` falls through: OAuth2 → keyless → stub.
The keyless tier is the architectural preference (matches the project's
keyless-first philosophy established in the 2026-04-28 provider
rationalization: DeFiLlama over Santiment, CoinMetrics over Alchemy).

Only `get_social_sentiment` and `get_trending_topics` have coverage.
`get_recent_news` returns `no_coverage` unless the caller passes
`include_reddit=True`.
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.news.cache import TTLCache
from caimts.mcp_servers.news.provider import NewsResult
from caimts.mcp_servers.news.sentiment import KeywordMatcher, SentimentScorer

logger = logging.getLogger(__name__)

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API_BASE = "https://oauth.reddit.com"

# Reddit's authenticated cap is 100/min. Stay at 60/min so concurrent
# scans + token refreshes never push us near the ceiling.
_DEFAULT_RATE_PER_MIN = 60
_DEFAULT_CACHE_TTL_SECONDS = 300.0  # 5 min — Reddit feeds change slowly.
_DEFAULT_HTTP_TIMEOUT = 15.0

# Minimum engagement filter — weeds out the score-0 spam/shill floor
# typical of /r/cryptocurrency without biasing the sentiment away from
# legit early posts. Easy to tune if it proves too strict.
_MIN_POST_SCORE = 1

# Hard cap on posts fetched per subreddit per call.
_POSTS_PER_SUBREDDIT = 100

# Token refresh happens at `expiry - now <= SKEW_SECONDS` so a mid-call
# refresh never 401s.
_TOKEN_EXPIRY_SKEW_SECONDS = 60.0


# ---------- exceptions ------------------------------------------------------


class RedditAuthError(Exception):
    """Missing env creds or upstream 401/403."""


class RedditRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class RedditHTTPError(Exception):
    """Non-auth, non-rate-limit HTTP failure."""


# ---------- client ---------------------------------------------------------


class RedditClient:
    """OAuth2 client-credentials + cached access token.

    Constructor raises `RedditAuthError` if `REDDIT_CLIENT_ID` or
    `REDDIT_CLIENT_SECRET` is empty — `build_reddit_or_stub()` catches
    this and swaps in a stub so the composite still returns structured
    envelopes.
    """

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        user_agent: str | None = None,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        cid = client_id if client_id is not None else os.environ.get("REDDIT_CLIENT_ID", "")
        csec = (
            client_secret
            if client_secret is not None
            else os.environ.get("REDDIT_CLIENT_SECRET", "")
        )
        ua = (
            user_agent
            if user_agent is not None
            else os.environ.get("REDDIT_USER_AGENT", "caimts/0.1 news MCP")
        )
        if not cid or not csec:
            raise RedditAuthError("REDDIT_CLIENT_ID and/or REDDIT_CLIENT_SECRET unset")
        self._client_id = cid
        self._client_secret = csec
        self._user_agent = ua
        self._http = http or httpx.Client(timeout=_DEFAULT_HTTP_TIMEOUT)
        self._bucket = bucket or TokenBucket(
            capacity=_DEFAULT_RATE_PER_MIN,
            refill_rate=_DEFAULT_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)
        self._access_token: str | None = None
        self._token_expiry_monotonic: float = 0.0

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise RedditRateLimitedError("local_bucket_drained")

    def _fetch_token(self) -> tuple[str, float]:
        """Return `(token, expires_in_seconds)` from Reddit's auth endpoint."""
        try:
            resp = self._http.post(
                TOKEN_URL,
                data={"grant_type": "client_credentials"},
                auth=(self._client_id, self._client_secret),
                headers={"User-Agent": self._user_agent},
            )
        except httpx.HTTPError as exc:
            raise RedditHTTPError(type(exc).__name__) from exc

        if resp.status_code in (401, 403):
            raise RedditAuthError(f"status={resp.status_code}")
        if resp.status_code == 429:
            raise RedditRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise RedditHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise RedditHTTPError(f"status={resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise RedditHTTPError("non_json_response") from exc
        if not isinstance(payload, dict):
            raise RedditHTTPError("unexpected_shape")

        token = payload.get("access_token")
        expires_in_raw = payload.get("expires_in")
        if not isinstance(token, str) or not token:
            raise RedditAuthError("missing_access_token")
        try:
            expires_in = float(expires_in_raw) if expires_in_raw is not None else 3600.0
        except (TypeError, ValueError):
            expires_in = 3600.0  # Reddit's standard default.
        return token, expires_in

    def ensure_token(self) -> str:
        """Return a fresh (or still-valid) access token.

        Refresh happens when `expiry - now <= SKEW_SECONDS`, i.e. 60s
        before the real expiry — guards against a token going stale
        mid-call.
        """
        now = time.monotonic()
        if (
            self._access_token is not None
            and (self._token_expiry_monotonic - now) > _TOKEN_EXPIRY_SKEW_SECONDS
        ):
            return self._access_token
        token, expires_in = self._fetch_token()
        self._access_token = token
        self._token_expiry_monotonic = now + expires_in
        return token

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.ensure_token()}",
            "User-Agent": self._user_agent,
        }

    def fetch_subreddit_hot(
        self, subreddit: str, limit: int = _POSTS_PER_SUBREDDIT
    ) -> list[dict[str, Any]]:
        """Fetch the /r/{sub}/hot listing (up to `limit` posts, cached 5m).

        Returns a list of flattened post dicts:
            {title, selftext, permalink, score, num_comments, created_utc}

        `permalink` is fully qualified (`https://reddit.com/...`) so the
        analyst can follow it without joining a base URL.
        """
        if limit <= 0:
            raise ValueError(f"limit must be positive (got {limit})")
        limit = min(limit, 100)

        cache_key = ("reddit_hot", subreddit.lower(), limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        try:
            resp = self._http.get(
                f"{API_BASE}/r/{subreddit}/hot",
                params={"limit": str(limit)},
                headers=self._auth_headers(),
            )
        except httpx.HTTPError as exc:
            raise RedditHTTPError(type(exc).__name__) from exc

        if resp.status_code in (401, 403):
            # Token may have flipped invalid; force refresh on next call.
            self._access_token = None
            raise RedditAuthError(f"status={resp.status_code}")
        if resp.status_code == 429:
            raise RedditRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise RedditHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise RedditHTTPError(f"status={resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise RedditHTTPError("non_json_response") from exc
        if not isinstance(payload, dict):
            raise RedditHTTPError("unexpected_shape")
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise RedditHTTPError("unexpected_data_shape")
        children = data.get("children") or []
        if not isinstance(children, list):
            raise RedditHTTPError("unexpected_children_shape")

        posts: list[dict[str, Any]] = []
        for child in children:
            if not isinstance(child, dict):
                continue
            row = child.get("data")
            if not isinstance(row, dict):
                continue
            title = str(row.get("title", "")).strip()
            if not title:
                continue
            permalink_raw = row.get("permalink", "")
            permalink = (
                f"https://reddit.com{permalink_raw}"
                if isinstance(permalink_raw, str) and permalink_raw.startswith("/")
                else str(permalink_raw)
            )
            try:
                score = int(row.get("score", 0))
            except (TypeError, ValueError):
                score = 0
            try:
                num_comments = int(row.get("num_comments", 0))
            except (TypeError, ValueError):
                num_comments = 0
            try:
                created_utc = float(row.get("created_utc", 0))
            except (TypeError, ValueError):
                continue

            posts.append(
                {
                    "title": title,
                    "selftext": str(row.get("selftext", "") or ""),
                    "permalink": permalink,
                    "score": score,
                    "num_comments": num_comments,
                    "created_utc": created_utc,
                }
            )

        self._cache.set(cache_key, posts)
        return posts

    def close(self) -> None:
        self._http.close()


# ---------- keyless client --------------------------------------------------

PUBLIC_API_BASE = "https://www.reddit.com"
_KEYLESS_USER_AGENT = "caimts/0.1 (keyless; read-only public feeds)"
_KEYLESS_CACHE_TTL = 300.0
_KEYLESS_HTTP_TIMEOUT = 15.0


class KeylessRedditClient:
    """Fetch Reddit public JSON feeds — no OAuth2, no API key, no policy gate.

    Uses ``www.reddit.com/r/<sub>/hot.json`` which Reddit exposes as a
    public endpoint with no authentication.  The response JSON shape is
    identical to the OAuth2 endpoint, so post-parsing logic is shared.

    No rate-limit bucket — the public endpoint is practically unthrottled
    at our scan cadence (3 subreddits every few hours).  Reddit returns
    429 with a ``Retry-After`` header if we ever hit it, surfaced as
    ``RedditRateLimitedError``.
    """

    def __init__(
        self,
        http: httpx.Client | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        self._http = http or httpx.Client(timeout=_KEYLESS_HTTP_TIMEOUT)
        self._cache = cache or TTLCache(default_ttl=_KEYLESS_CACHE_TTL)

    def fetch_subreddit_hot(
        self, subreddit: str, limit: int = _POSTS_PER_SUBREDDIT
    ) -> list[dict[str, Any]]:
        """Fetch ``/r/{sub}/hot.json`` (cached 5 min).  Same output shape as OAuth2."""
        if limit <= 0:
            raise ValueError(f"limit must be positive (got {limit})")
        limit = min(limit, 100)

        cache_key = ("reddit_keyless_hot", subreddit.lower(), limit)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        try:
            resp = self._http.get(
                f"{PUBLIC_API_BASE}/r/{subreddit}/hot.json",
                params={"limit": str(limit)},
                headers={"User-Agent": _KEYLESS_USER_AGENT},
            )
        except httpx.HTTPError as exc:
            raise RedditHTTPError(type(exc).__name__) from exc

        if resp.status_code == 429:
            raise RedditRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise RedditHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise RedditHTTPError(f"status={resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise RedditHTTPError("non_json_response") from exc
        if not isinstance(payload, dict):
            raise RedditHTTPError("unexpected_shape")
        data = payload.get("data") or {}
        if not isinstance(data, dict):
            raise RedditHTTPError("unexpected_data_shape")
        children = data.get("children") or []
        if not isinstance(children, list):
            raise RedditHTTPError("unexpected_children_shape")

        posts: list[dict[str, Any]] = []
        for child in children:
            if not isinstance(child, dict):
                continue
            row = child.get("data")
            if not isinstance(row, dict):
                continue
            title = str(row.get("title", "")).strip()
            if not title:
                continue
            permalink_raw = row.get("permalink", "")
            permalink = (
                f"https://reddit.com{permalink_raw}"
                if isinstance(permalink_raw, str) and permalink_raw.startswith("/")
                else str(permalink_raw)
            )
            try:
                score = int(row.get("score", 0))
            except (TypeError, ValueError):
                score = 0
            try:
                num_comments = int(row.get("num_comments", 0))
            except (TypeError, ValueError):
                num_comments = 0
            try:
                created_utc = float(row.get("created_utc", 0))
            except (TypeError, ValueError):
                continue

            posts.append(
                {
                    "title": title,
                    "selftext": str(row.get("selftext", "") or ""),
                    "permalink": permalink,
                    "score": score,
                    "num_comments": num_comments,
                    "created_utc": created_utc,
                }
            )

        self._cache.set(cache_key, posts)
        return posts

    def close(self) -> None:
        self._http.close()


# ---------- topic extraction -----------------------------------------------


# Pulled out for unit-testability. Filters English stopwords + noisy
# single-character tokens before counting.
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "you",
        "are",
        "was",
        "this",
        "that",
        "with",
        "from",
        "have",
        "has",
        "had",
        "but",
        "not",
        "its",
        "your",
        "all",
        "any",
        "can",
        "why",
        "who",
        "what",
        "when",
        "will",
        "would",
        "could",
        "should",
        "they",
        "them",
        "their",
        "there",
        "these",
        "those",
        "just",
        "been",
        "being",
        "into",
        "over",
        "under",
        "more",
        "most",
        "some",
        "such",
        "about",
        "only",
        "than",
        "even",
        "also",
        "here",
        "after",
        "before",
        "while",
        "where",
        "how",
        "new",
        "now",
        "get",
        "got",
        "out",
        "one",
        "two",
        "don",
        "didn",
        "doesn",
        "isn",
        "wasn",
        "aren",
        "won",
        "off",
        "our",
        "ours",
        "yours",
        "him",
        "her",
        "his",
        "hers",
        "let",
        "lets",
        "via",
        "per",
    }
)
_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9\-]{2,}")


def extract_topics(posts: list[dict[str, Any]], top_n: int = 10) -> list[dict[str, Any]]:
    """Return top-N repeating tokens across post titles with a sample permalink."""
    counter: Counter[str] = Counter()
    permalinks: dict[str, str] = {}
    for post in posts:
        title = str(post.get("title", "") or "")
        permalink = str(post.get("permalink", "") or "")
        seen_in_title: set[str] = set()
        for match in _TOKEN_RE.finditer(title):
            token = match.group(0).lower()
            if token in _STOPWORDS or len(token) < 3:
                continue
            if token in seen_in_title:
                continue
            seen_in_title.add(token)
            counter[token] += 1
            permalinks.setdefault(token, permalink)

    topics: list[dict[str, Any]] = []
    for token, mentions in counter.most_common(top_n):
        topics.append(
            {
                "topic": token,
                "mentions": mentions,
                "sample_permalink": permalinks.get(token),
            }
        )
    return topics


# ---------- provider -------------------------------------------------------


class RedditProvider:
    """Implements `NewsProvider` for sentiment + trending topics."""

    name = "reddit"

    def __init__(
        self,
        client: RedditClient,
        subreddits: list[str],
        keyword_matcher: KeywordMatcher,
        scorer: SentimentScorer,
        min_post_score: int = _MIN_POST_SCORE,
        posts_per_subreddit: int = _POSTS_PER_SUBREDDIT,
    ) -> None:
        self._client = client
        self._subreddits = [s for s in subreddits if s]
        self._matcher = keyword_matcher
        self._scorer = scorer
        self._min_post_score = min_post_score
        self._posts_per_subreddit = posts_per_subreddit

    def _miss(self, reason: str) -> NewsResult:
        return NewsResult(value=None, reason=reason, provider=self.name)

    def _post_created(self, post: dict[str, Any]) -> datetime:
        created = post.get("created_utc")
        try:
            return datetime.fromtimestamp(float(created), tz=UTC)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return datetime.now(tz=UTC)

    def _pull_posts(self) -> tuple[list[dict[str, Any]], str | None]:
        """Fetch hot posts across all subreddits; return `(posts, error_reason)`."""
        all_posts: list[dict[str, Any]] = []
        any_success = False
        for sub in self._subreddits:
            try:
                posts = self._client.fetch_subreddit_hot(sub, self._posts_per_subreddit)
            except RedditRateLimitedError:
                return [], "rate_limited"
            except RedditAuthError:
                return [], "reddit_auth_failed"
            except RedditHTTPError:
                # Single-subreddit HTTP failure isn't fatal — skip it
                # and note the gap if every subreddit fails.
                continue
            any_success = True
            all_posts.extend(posts)
        if not any_success:
            return [], "http_error"
        return all_posts, None

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        if not include_reddit:
            return self._miss("no_coverage")
        if not self._matcher.has_keywords(symbol):
            return NewsResult(value=None, reason="no_keywords", provider="config")
        if hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=hours)

        items: list[dict[str, Any]] = []
        for post in posts:
            if post.get("score", 0) < self._min_post_score:
                continue
            created = self._post_created(post)
            if created < cutoff:
                continue
            combined = f"{post.get('title', '')} {post.get('selftext', '')}"
            if not self._matcher.matches(combined, symbol):
                continue
            items.append(
                {
                    "source": "reddit",
                    "timestamp": created,
                    "headline": post.get("title", ""),
                    "url": post.get("permalink", ""),
                    "summary": str(post.get("selftext", "") or "")[:500],
                }
            )
        items.sort(
            key=lambda r: r["timestamp"] if isinstance(r.get("timestamp"), datetime) else cutoff,
            reverse=True,
        )
        return NewsResult(value=items, reason=None, provider=self.name)

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        if not self._matcher.has_keywords(symbol):
            return NewsResult(value=None, reason="no_keywords", provider="config")
        if window_hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=window_hours)

        matched: list[dict[str, Any]] = []
        for post in posts:
            if post.get("score", 0) < self._min_post_score:
                continue
            created = self._post_created(post)
            if created < cutoff:
                continue
            combined = f"{post.get('title', '')} {post.get('selftext', '')}"
            if not self._matcher.matches(combined, symbol):
                continue
            matched.append(post)

        if not matched:
            return self._miss("no_matching_posts")

        texts = [f"{p.get('title', '')} {p.get('selftext', '')}" for p in matched]
        score = self._scorer.aggregate(texts)

        # Top 5 by score for `sample_posts` — gives the analyst the most
        # visible reddit context without flooding the response.
        matched_sorted = sorted(matched, key=lambda p: int(p.get("score", 0)), reverse=True)[:5]
        sample_posts: list[dict[str, Any]] = []
        for post in matched_sorted:
            sample_posts.append(
                {
                    "title": post.get("title", ""),
                    "permalink": post.get("permalink", ""),
                    "score": int(post.get("score", 0)),
                    "num_comments": int(post.get("num_comments", 0)),
                    "created_utc": self._post_created(post),
                }
            )

        data = {
            "score": score,
            "sample_count": len(matched),
            "sample_posts": sample_posts,
        }
        return NewsResult(value=data, reason=None, provider=self.name)

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        if window_hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=window_hours)

        recent_posts = [
            p
            for p in posts
            if p.get("score", 0) >= self._min_post_score and self._post_created(p) >= cutoff
        ]
        topics = extract_topics(recent_posts)
        if not topics:
            return self._miss("no_matching_posts")

        data = {
            "top_subreddit_topics": topics,
            "fear_greed_index": None,
            "fear_greed_category": None,
            "fear_greed_reason": None,
        }
        return NewsResult(value=data, reason=None, provider=self.name)


# ---------- keyless provider -------------------------------------------------


class KeylessRedditProvider:
    """Implements `NewsProvider` via the public `.json` endpoint — no credentials."""

    name = "reddit"

    def __init__(
        self,
        client: KeylessRedditClient | None = None,
        subreddits: list[str] | None = None,
        keyword_matcher: KeywordMatcher | None = None,
        scorer: SentimentScorer | None = None,
        min_post_score: int = _MIN_POST_SCORE,
        posts_per_subreddit: int = _POSTS_PER_SUBREDDIT,
    ) -> None:
        self._client = client or KeylessRedditClient()
        self._subreddits = [s for s in (subreddits or []) if s]
        self._matcher = keyword_matcher or KeywordMatcher({})
        self._scorer = scorer or SentimentScorer()
        self._min_post_score = min_post_score
        self._posts_per_subreddit = posts_per_subreddit

    def _miss(self, reason: str) -> NewsResult:
        return NewsResult(value=None, reason=reason, provider=self.name)

    def _post_created(self, post: dict[str, Any]) -> datetime:
        created = post.get("created_utc")
        try:
            return datetime.fromtimestamp(float(created), tz=UTC)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return datetime.now(tz=UTC)

    def _pull_posts(self) -> tuple[list[dict[str, Any]], str | None]:
        all_posts: list[dict[str, Any]] = []
        any_success = False
        for sub in self._subreddits:
            try:
                posts = self._client.fetch_subreddit_hot(sub, self._posts_per_subreddit)
            except RedditRateLimitedError:
                return [], "rate_limited"
            except RedditHTTPError:
                continue
            any_success = True
            all_posts.extend(posts)
        if not any_success:
            return [], "http_error"
        return all_posts, None

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        if not include_reddit:
            return self._miss("no_coverage")
        if not self._matcher.has_keywords(symbol):
            return NewsResult(value=None, reason="no_keywords", provider="config")
        if hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=hours)

        items: list[dict[str, Any]] = []
        for post in posts:
            if post.get("score", 0) < self._min_post_score:
                continue
            created = self._post_created(post)
            if created < cutoff:
                continue
            combined = f"{post.get('title', '')} {post.get('selftext', '')}"
            if not self._matcher.matches(combined, symbol):
                continue
            items.append(
                {
                    "source": "reddit",
                    "timestamp": created,
                    "headline": post.get("title", ""),
                    "url": post.get("permalink", ""),
                    "summary": str(post.get("selftext", "") or "")[:500],
                }
            )
        items.sort(
            key=lambda r: r["timestamp"] if isinstance(r.get("timestamp"), datetime) else cutoff,
            reverse=True,
        )
        return NewsResult(value=items, reason=None, provider=self.name)

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        if not self._matcher.has_keywords(symbol):
            return NewsResult(value=None, reason="no_keywords", provider="config")
        if window_hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=window_hours)

        matched: list[dict[str, Any]] = []
        for post in posts:
            if post.get("score", 0) < self._min_post_score:
                continue
            created = self._post_created(post)
            if created < cutoff:
                continue
            combined = f"{post.get('title', '')} {post.get('selftext', '')}"
            if not self._matcher.matches(combined, symbol):
                continue
            matched.append(post)

        if not matched:
            return self._miss("no_matching_posts")

        texts = [f"{p.get('title', '')} {p.get('selftext', '')}" for p in matched]
        score = self._scorer.aggregate(texts)

        matched_sorted = sorted(matched, key=lambda p: int(p.get("score", 0)), reverse=True)[:5]
        sample_posts: list[dict[str, Any]] = []
        for post in matched_sorted:
            sample_posts.append(
                {
                    "title": post.get("title", ""),
                    "permalink": post.get("permalink", ""),
                    "score": int(post.get("score", 0)),
                    "num_comments": int(post.get("num_comments", 0)),
                    "created_utc": self._post_created(post),
                }
            )

        data = {
            "score": score,
            "sample_count": len(matched),
            "sample_posts": sample_posts,
        }
        return NewsResult(value=data, reason=None, provider=self.name)

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        if window_hours <= 0:
            return self._miss("invalid_window")

        posts, err = self._pull_posts()
        if err is not None:
            return self._miss(err)
        cutoff = datetime.now(tz=UTC) - timedelta(hours=window_hours)

        recent_posts = [
            p
            for p in posts
            if p.get("score", 0) >= self._min_post_score and self._post_created(p) >= cutoff
        ]
        topics = extract_topics(recent_posts)
        if not topics:
            return self._miss("no_matching_posts")

        data = {
            "top_subreddit_topics": topics,
            "fear_greed_index": None,
            "fear_greed_category": None,
            "fear_greed_reason": None,
        }
        return NewsResult(value=data, reason=None, provider=self.name)


# ---------- auth-missing stub + factory ------------------------------------


class RedditAuthErrorProvider:
    """Sentinel provider returned when Reddit creds are missing.

    Every method returns `reddit_auth_missing` so the analyst sees the
    cause clearly instead of a silent `no_coverage`.
    """

    name = "reddit"

    def _miss(self) -> NewsResult:
        return NewsResult(value=None, reason="reddit_auth_missing", provider=self.name)

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        return self._miss()

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        return self._miss()

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        return self._miss()


def build_reddit_or_stub(
    subreddits: list[str],
    keyword_matcher: KeywordMatcher,
    scorer: SentimentScorer,
) -> RedditProvider | KeylessRedditProvider | RedditAuthErrorProvider:
    """Return a Reddit provider following the credential availability chain.

    Three-tier fallthrough:
    1. OAuth2 (RedditClient) — used when REDDIT_CLIENT_ID + SECRET are set
    2. Keyless (KeylessRedditProvider) — public .json feeds, zero setup
    3. Stub (RedditAuthErrorProvider) — network-down / catastrophic failure

    Tier 2 is the architectural preference — matches the project's
    keyless-first philosophy (DeFiLlama, CoinMetrics, public RSS).
    """
    try:
        client = RedditClient()
    except RedditAuthError:
        pass
    else:
        return RedditProvider(
            client=client,
            subreddits=subreddits,
            keyword_matcher=keyword_matcher,
            scorer=scorer,
        )

    try:
        keyless = KeylessRedditClient()
        return KeylessRedditProvider(
            client=keyless,
            subreddits=subreddits,
            keyword_matcher=keyword_matcher,
            scorer=scorer,
        )
    except Exception:
        return RedditAuthErrorProvider()
