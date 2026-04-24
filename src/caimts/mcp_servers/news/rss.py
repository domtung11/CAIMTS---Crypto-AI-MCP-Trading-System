"""RSS client + NewsProvider implementation (STORY-005).

feedparser does the heavy lifting for format normalization (RSS 1.0, 2.0,
and Atom all land on the same entry shape). We just wrap it with:

- HTTP fetch via httpx so we control timeouts + User-Agent
- Per-feed ETag / Last-Modified state so polite clients don't re-parse
  unchanged feeds
- 5-minute in-memory TTL fallback for feeds without ETag support
- Stdlib HTMLStripper so summaries reach the analyst as plain text
- Per-run content-hash dedup (blake2b over `(source, normalized_headline,
  url)`) so the same article doesn't appear twice in one tool call
- Keyword filtering via `KeywordMatcher` so `BTC` doesn't match "the
  method"
- Per-feed failure isolation — one broken URL doesn't fail the whole call

Only `get_recent_news` has coverage; the other two methods return
`no_coverage` so a composite falls through to Reddit / Fear & Greed.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from typing import Any

import feedparser
import httpx

from caimts.common.progress import emit
from caimts.mcp_servers.news.provider import NewsResult
from caimts.mcp_servers.news.sentiment import KeywordMatcher

logger = logging.getLogger(__name__)

_DEFAULT_USER_AGENT = "caimts/0.1 (+https://github.com/) news MCP server"
_DEFAULT_FEED_TTL_SECONDS = 300.0  # 5 min fallback for feeds without ETag
_DEFAULT_HTTP_TIMEOUT = 10.0


# ---------- HTML stripping ---------------------------------------------------


class _HTMLTextExtractor(HTMLParser):
    """Collapse HTML into whitespace-separated plain text.

    Strips tags, decodes entities, and inserts a single space between
    block-level elements so "foo<br>bar" becomes "foo bar" not "foobar".
    """

    _BLOCK_TAGS = frozenset({"p", "br", "div", "li", "tr", "h1", "h2", "h3",
                              "h4", "h5", "h6", "article", "section"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self._BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        joined = "".join(self._parts)
        # Collapse runs of whitespace to a single space.
        return " ".join(joined.split()).strip()


def strip_html(text: str) -> str:
    """Return plain-text version of an HTML fragment."""
    if not text:
        return ""
    parser = _HTMLTextExtractor()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 — best-effort fallback
        return text
    return parser.get_text()


# ---------- per-feed state ----------------------------------------------------


@dataclass
class _FeedState:
    """Bookkeeping per feed URL.

    `etag` / `modified` are echoed from the server's conditional-request
    headers. `last_fetched_monotonic` drives the 5-min TTL fallback used
    when a feed doesn't support conditional requests. `cached_entries`
    holds the last parsed entry list so a 304 response doesn't lose the
    content — we simply re-use what we already have.
    """

    etag: str | None = None
    modified: str | None = None
    last_fetched_monotonic: float | None = None
    cached_entries: list[dict[str, Any]] | None = None


# ---------- entry normalization ----------------------------------------------


def _entry_timestamp(entry: Any) -> datetime | None:
    """Extract a tz-aware UTC datetime from a feedparser entry.

    Tries `published_parsed` then `updated_parsed`. Returns None if both
    are missing or malformed — the caller filters such rows out.
    """
    struct = getattr(entry, "published_parsed", None) or getattr(
        entry, "updated_parsed", None
    )
    if struct is None:
        return None
    try:
        ts = time.mktime(struct) - time.timezone  # struct is UTC already
        return datetime.fromtimestamp(ts, tz=UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def _entry_headline(entry: Any) -> str:
    title = getattr(entry, "title", None)
    return str(title).strip() if title else ""


def _entry_url(entry: Any) -> str:
    link = getattr(entry, "link", None)
    return str(link).strip() if link else ""


def _entry_summary(entry: Any) -> str:
    for attr in ("summary", "description"):
        val = getattr(entry, attr, None)
        if val:
            return strip_html(str(val))
    return ""


def _entry_to_dict(entry: Any, source: str) -> dict[str, Any] | None:
    """Normalize a feedparser entry. Returns None on missing fields."""
    timestamp = _entry_timestamp(entry)
    headline = _entry_headline(entry)
    url = _entry_url(entry)
    if timestamp is None or not headline or not url:
        return None
    return {
        "source": source,
        "timestamp": timestamp,
        "headline": headline,
        "url": url,
        "summary": _entry_summary(entry),
    }


def _dedup_key(source: str, headline: str, url: str) -> str:
    """Stable 64-bit content hash for within-run dedup."""
    canonical = f"{source}\0{headline.strip().lower()}\0{url.strip()}"
    return hashlib.blake2b(canonical.encode("utf-8"), digest_size=8).hexdigest()


# ---------- client ----------------------------------------------------------


class RSSClient:
    """Polls a configured list of RSS feeds.

    Each feed gets its own `_FeedState` so conditional requests stay
    accurate across calls. `fetch_entries(feed_name, feed_url)` returns
    a list of normalized entry dicts (possibly empty). Failures are
    confined to that feed — they don't raise — and emit a progress
    warning so the analyst sees the gap.
    """

    def __init__(
        self,
        http: httpx.Client | None = None,
        user_agent: str = _DEFAULT_USER_AGENT,
        feed_ttl_seconds: float = _DEFAULT_FEED_TTL_SECONDS,
    ) -> None:
        self._http = http or httpx.Client(
            timeout=_DEFAULT_HTTP_TIMEOUT,
            headers={"User-Agent": user_agent},
        )
        self._feed_ttl = feed_ttl_seconds
        self._states: dict[str, _FeedState] = {}

    def _state(self, url: str) -> _FeedState:
        state = self._states.get(url)
        if state is None:
            state = _FeedState()
            self._states[url] = state
        return state

    def fetch_entries(self, feed_name: str, feed_url: str) -> list[dict[str, Any]]:
        """Fetch + parse one feed. Returns normalized entries (possibly []).

        Honours ETag / Last-Modified and the 5-min TTL fallback so polite
        clients don't hammer the upstream. Any failure is logged and
        returns `[]` (or the cached entries from the last successful
        fetch, if any).
        """
        state = self._state(feed_url)

        now = time.monotonic()
        if (
            state.cached_entries is not None
            and state.last_fetched_monotonic is not None
            and (now - state.last_fetched_monotonic) < self._feed_ttl
            and state.etag is None
            and state.modified is None
        ):
            # Pure-TTL fallback for feeds that don't echo conditional
            # headers — avoid re-fetching inside the TTL window.
            return list(state.cached_entries)

        headers: dict[str, str] = {}
        if state.etag:
            headers["If-None-Match"] = state.etag
        if state.modified:
            headers["If-Modified-Since"] = state.modified

        try:
            resp = self._http.get(feed_url, headers=headers)
        except httpx.HTTPError as exc:
            emit(
                "news",
                f"rss fetch failed feed={feed_name} error={type(exc).__name__}",
            )
            return list(state.cached_entries or [])

        if resp.status_code == 304 and state.cached_entries is not None:
            state.last_fetched_monotonic = now
            return list(state.cached_entries)
        if resp.status_code >= 400:
            emit(
                "news",
                f"rss non-ok feed={feed_name} status={resp.status_code}",
            )
            return list(state.cached_entries or [])

        parsed: Any = feedparser.parse(resp.content)
        entries_raw = getattr(parsed, "entries", None) or []

        normalized: list[dict[str, Any]] = []
        for entry in entries_raw:
            row = _entry_to_dict(entry, feed_name)
            if row is not None:
                normalized.append(row)

        new_etag = resp.headers.get("ETag")
        new_modified = resp.headers.get("Last-Modified")
        state.etag = new_etag or None
        state.modified = new_modified or None
        state.last_fetched_monotonic = now
        state.cached_entries = list(normalized)
        return normalized

    def close(self) -> None:
        self._http.close()


# ---------- provider --------------------------------------------------------


class RSSProvider:
    """Implements `NewsProvider` for `get_recent_news` only."""

    name = "rss"

    def __init__(
        self,
        client: RSSClient,
        feeds: list[tuple[str, str]],
        keyword_matcher: KeywordMatcher,
    ) -> None:
        """`feeds` is a list of `(name, url)` tuples (from `NewsConfig`)."""
        self._client = client
        self._feeds = list(feeds)
        self._matcher = keyword_matcher

    def _miss(self, reason: str) -> NewsResult:
        return NewsResult(value=None, reason=reason, provider=self.name)

    def get_recent_news(
        self, symbol: str, hours: int = 24, include_reddit: bool = False
    ) -> NewsResult:
        if not self._matcher.has_keywords(symbol):
            return NewsResult(
                value=None, reason="no_keywords", provider="config"
            )
        if hours <= 0:
            return self._miss("invalid_window")

        cutoff = datetime.now(tz=UTC) - timedelta(hours=hours)
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        any_success = False
        total_feeds = len(self._feeds)
        failed_feeds = 0

        for feed_name, feed_url in self._feeds:
            try:
                entries = self._client.fetch_entries(feed_name, feed_url)
            except Exception as exc:  # noqa: BLE001 — isolate per-feed failures
                emit(
                    "news",
                    f"rss provider failure feed={feed_name} error={type(exc).__name__}",
                )
                failed_feeds += 1
                continue
            any_success = True
            for row in entries:
                ts = row.get("timestamp")
                if not isinstance(ts, datetime) or ts < cutoff:
                    continue
                headline = row.get("headline", "") or ""
                summary = row.get("summary", "") or ""
                if not (
                    self._matcher.matches(headline, symbol)
                    or self._matcher.matches(summary, symbol)
                ):
                    continue
                key = _dedup_key(
                    feed_name, headline, row.get("url", "") or ""
                )
                if key in seen:
                    continue
                seen.add(key)
                items.append(row)

        if total_feeds > 0 and failed_feeds == total_feeds:
            return self._miss("all_feeds_failed")
        if not any_success:
            return self._miss("all_feeds_failed")

        # Sort newest-first so the analyst reads the freshest headlines
        # at index 0.
        items.sort(
            key=lambda r: r["timestamp"] if isinstance(r.get("timestamp"), datetime) else cutoff,
            reverse=True,
        )
        return NewsResult(value=items, reason=None, provider=self.name)

    def get_social_sentiment(
        self, symbol: str, window_hours: int = 24
    ) -> NewsResult:
        return self._miss("no_coverage")

    def get_trending_topics(self, window_hours: int = 24) -> NewsResult:
        return self._miss("no_coverage")
