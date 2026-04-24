"""Pydantic I/O models for News MCP tool responses (STORY-005).

Tools return dicts (via `.model_dump(mode="json")`) rather than the model
instances themselves — the MCP SDK stays on JSON primitives and datetime
fields serialize to ISO-8601 strings automatically. No `author` field on
`RedditPost` by design (see STORY-005 Security / Secret Handling).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NewsItem(BaseModel):
    """One RSS-sourced news item returned by `get_recent_news`."""

    model_config = ConfigDict(extra="forbid")

    source: str
    timestamp: datetime
    headline: str
    url: str
    summary: str


class RedditPost(BaseModel):
    """Sample post shown alongside a sentiment score.

    Deliberately no `author` field — Reddit usernames are public but
    archiving them into snapshot JSON creates unnecessary PII in the
    forward-test corpus. `permalink` is enough for analyst follow-up.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    permalink: str
    score: int
    num_comments: int
    created_utc: datetime


class SentimentScore(BaseModel):
    """Aggregated sentiment score returned by `get_social_sentiment`."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(ge=-1.0, le=1.0)
    sample_count: int = Field(ge=0)
    sample_posts: list[RedditPost] = Field(default_factory=list)


class TrendingTopic(BaseModel):
    """One subreddit topic returned inside `get_trending_topics`."""

    model_config = ConfigDict(extra="forbid")

    topic: str
    mentions: int = Field(ge=0)
    sample_permalink: str | None = None


class FearGreedReading(BaseModel):
    """Latest fear/greed reading — embedded in `get_trending_topics`."""

    model_config = ConfigDict(extra="forbid")

    value: int = Field(ge=0, le=100)
    classification: str
    timestamp: datetime


class TrendingTopics(BaseModel):
    """Market-wide trending data returned by `get_trending_topics`."""

    model_config = ConfigDict(extra="forbid")

    top_subreddit_topics: list[TrendingTopic] = Field(default_factory=list)
    fear_greed_index: int | None = None
    fear_greed_category: str | None = None
    fear_greed_reason: str | None = None
