"""News provider abstraction (STORY-005).

Mirrors `onchain/provider.py` — defines the three News MCP tool
signatures, the uniform `NewsResult` envelope, and a composite that
chains providers returning the first non-None result. Concrete providers
(RSS, Reddit, Fear & Greed; later paid ones like CryptoPanic Pro or
LunarCrush) plug in here without touching the server or the tool surface.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(slots=True)
class NewsResult:
    """Result of a News MCP tool lookup.

    On success: `value` populated (dict or list), `reason` is None.
    On miss:    `value=None`, `reason` is a short code (e.g.
                `"no_keywords"`, `"reddit_auth_missing"`,
                `"rate_limited"`, `"no_coverage"`, `"http_error"`,
                `"no_matching_posts"`, `"all_feeds_failed"`).
    `provider` identifies which source produced or attempted the result.
    """

    value: Any | None
    reason: str | None
    provider: str


@runtime_checkable
class NewsProvider(Protocol):
    """Interface every news provider implements.

    Not every provider covers every method: RSSProvider implements only
    `get_recent_news`; RedditProvider implements the other two.
    Unsupported methods return `no_coverage` so a `CompositeNewsProvider`
    can fall through cleanly to the next provider in the chain.
    """

    name: str

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult: ...

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult: ...

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult: ...


class NullNewsProvider:
    """Last-resort provider that always returns `no_coverage`.

    Safety net so a composite still returns a structured envelope when
    every upstream provider fails.
    """

    name = "null"

    def _miss(self) -> NewsResult:
        return NewsResult(value=None, reason="no_coverage", provider=self.name)

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        return self._miss()

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        return self._miss()

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        return self._miss()


class CompositeNewsProvider:
    """Chains providers; returns the first with a non-None value.

    Typical wiring (per STORY-005):
        CompositeNewsProvider([
            RSSProvider(...),
            build_reddit_or_stub(...),
            FearGreedProvider(...),
        ])

    Each provider answers only the methods it owns; the others return
    `no_coverage`. The composite walks the list and returns the first
    result whose `value` is not None. If every provider returns None, the
    LAST attempted result is returned so the caller still sees a
    concrete reason code from a real attempt.

    Raises `ValueError` at construction time if given an empty list.
    """

    name = "composite"

    def __init__(self, providers: list[NewsProvider]) -> None:
        if not providers:
            raise ValueError("CompositeNewsProvider requires >=1 provider")
        self._providers = list(providers)

    def _try(self, method: str, *args: Any, **kwargs: Any) -> NewsResult:
        last: NewsResult | None = None
        most_specific_miss: NewsResult | None = None
        for provider in self._providers:
            last = getattr(provider, method)(*args, **kwargs)
            if last.value is not None:
                return last
            if last.reason is not None and last.reason != "no_coverage":
                most_specific_miss = last
        assert last is not None
        if most_specific_miss is not None:
            return most_specific_miss
        return last

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        return self._try("get_recent_news", symbol, hours, include_reddit)

    def get_social_sentiment(self, symbol: str, window_hours: int = 24) -> NewsResult:
        return self._try("get_social_sentiment", symbol, window_hours)

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        return self._try("get_trending_topics", window_hours)
