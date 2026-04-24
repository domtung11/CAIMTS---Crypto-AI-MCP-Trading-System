"""alternative.me Fear & Greed Index client + NewsProvider impl (STORY-005).

Keyless. The Fear & Greed Index refreshes once per day at 00:00 UTC, so
we cache responses aggressively (15 min) — cheap hedge against transient
network blips without returning a stale value to the analyst across the
daily rollover.

Only `get_trending_topics` has real coverage; the other two methods
return `no_coverage` so a composite falls through to RSS / Reddit.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.news.cache import TTLCache
from caimts.mcp_servers.news.provider import NewsResult

logger = logging.getLogger(__name__)

API_URL = "https://api.alternative.me/fng/"

# Very loose bucket — the endpoint is hit at most once per 15 min in
# practice thanks to the cache. Keeping a bucket at all is more about
# guarding against an accidentally invalidated cache firing a tight loop.
_DEFAULT_RATE_PER_MIN = 60
_DEFAULT_CACHE_TTL_SECONDS = 900.0  # 15 min


class FearGreedRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class FearGreedHTTPError(Exception):
    """Non-rate-limit HTTP / parse failure."""


class FearGreedClient:
    """Thin wrapper around https://api.alternative.me/fng/?limit=1.

    Response shape (abbreviated):
        {"data": [{"value": "42", "value_classification": "Fear",
                   "timestamp": "1714000000", "time_until_update": "3600"}],
         "metadata": {"error": null}}

    Values come back as strings. The client casts them before returning
    a typed dict.
    """

    def __init__(
        self,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        self._http = http or httpx.Client(timeout=10.0)
        self._bucket = bucket or TokenBucket(
            capacity=_DEFAULT_RATE_PER_MIN,
            refill_rate=_DEFAULT_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise FearGreedRateLimitedError("local_bucket_drained")

    def fetch_latest(self) -> dict[str, Any]:
        """Return `{value: int, classification: str, timestamp_unix: int}`.

        Caches for 15 min. Raises `FearGreedRateLimitedError` on bucket /
        upstream 429; `FearGreedHTTPError` on any other failure.
        """
        cached = self._cache.get("fng_latest")
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        self._acquire_or_raise()
        try:
            resp = self._http.get(API_URL, params={"limit": "1"})
        except httpx.HTTPError as exc:
            raise FearGreedHTTPError(type(exc).__name__) from exc

        if resp.status_code == 429:
            raise FearGreedRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise FearGreedHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise FearGreedHTTPError(f"status={resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise FearGreedHTTPError("non_json_response") from exc

        if not isinstance(payload, dict):
            raise FearGreedHTTPError("unexpected_shape")
        data = payload.get("data")
        if not isinstance(data, list) or not data:
            raise FearGreedHTTPError("empty_data")
        first = data[0]
        if not isinstance(first, dict):
            raise FearGreedHTTPError("unexpected_row_shape")

        try:
            value = int(first.get("value", ""))
        except (TypeError, ValueError) as exc:
            raise FearGreedHTTPError("bad_value") from exc
        if not 0 <= value <= 100:
            raise FearGreedHTTPError(f"value_out_of_range:{value}")

        classification = str(first.get("value_classification", "")).strip()
        if not classification:
            raise FearGreedHTTPError("missing_classification")

        try:
            timestamp_unix = int(first.get("timestamp", ""))
        except (TypeError, ValueError) as exc:
            raise FearGreedHTTPError("bad_timestamp") from exc

        out: dict[str, Any] = {
            "value": value,
            "classification": classification,
            "timestamp_unix": timestamp_unix,
        }
        self._cache.set("fng_latest", out)
        return out

    def close(self) -> None:
        self._http.close()


class FearGreedProvider:
    """Implements `NewsProvider` for `get_trending_topics` (fear/greed sidecar).

    Only `get_trending_topics` has coverage; the other methods return
    `no_coverage`. The server layer combines the fear/greed reading with
    Reddit-sourced subreddit topics — this provider reports only the
    fear/greed portion, so the server composes them.
    """

    name = "feargreed"

    def __init__(self, client: FearGreedClient | None = None) -> None:
        self._client = client if client is not None else FearGreedClient()

    def _miss(self, reason: str) -> NewsResult:
        return NewsResult(value=None, reason=reason, provider=self.name)

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        return self._miss("no_coverage")

    def get_social_sentiment(
        self, symbol: str, window_hours: int = 24
    ) -> NewsResult:
        return self._miss("no_coverage")

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        try:
            latest = self._client.fetch_latest()
        except FearGreedRateLimitedError:
            return self._miss("rate_limited")
        except FearGreedHTTPError:
            return self._miss("http_error")

        data = {
            "top_subreddit_topics": [],
            "fear_greed_index": latest["value"],
            "fear_greed_category": latest["classification"],
            "fear_greed_reason": None,
            "fear_greed_timestamp_unix": latest["timestamp_unix"],
        }
        return NewsResult(value=data, reason=None, provider=self.name)
