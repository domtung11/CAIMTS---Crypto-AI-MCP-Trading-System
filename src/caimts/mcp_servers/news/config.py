"""Loader for `config/news.yaml` (STORY-005).

Mirrors the `WatchlistFile` pattern: pydantic-validated shape, clear
errors on malformed files, cheap to load. The News MCP server loads this
once at startup; tests can override via `load_news_config(path=...)`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_NEWS_CONFIG_PATH = Path("config/news.yaml")


class RSSFeed(BaseModel):
    """One RSS feed entry."""

    model_config = ConfigDict(extra="forbid")

    name: str
    url: str

    @field_validator("name")
    @classmethod
    def _name_non_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("feed name must be non-empty")
        return v

    @field_validator("url")
    @classmethod
    def _url_non_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("feed url must be non-empty")
        return v


class NewsConfig(BaseModel):
    """Resolved news & sentiment config."""

    model_config = ConfigDict(extra="forbid")

    rss_feeds: list[RSSFeed] = Field(default_factory=list)
    subreddits: list[str] = Field(default_factory=list)
    trending_topic_window_hours: int = 24
    asset_keywords: dict[str, list[str]] = Field(default_factory=dict)

    @field_validator("subreddits")
    @classmethod
    def _subreddits_non_empty_strings(cls, v: list[str]) -> list[str]:
        cleaned = [s.strip().lstrip("/").removeprefix("r/") for s in v]
        cleaned = [s for s in cleaned if s]
        return cleaned

    @field_validator("asset_keywords")
    @classmethod
    def _normalize_keywords(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for ticker, kws in v.items():
            ticker_clean = ticker.strip().upper()
            if not ticker_clean:
                raise ValueError("asset_keywords has an empty ticker key")
            if not isinstance(kws, list) or not kws:
                raise ValueError(
                    f"asset_keywords[{ticker_clean}] must be a non-empty list"
                )
            cleaned = [k.strip() for k in kws if k and k.strip()]
            if not cleaned:
                raise ValueError(
                    f"asset_keywords[{ticker_clean}] has no non-empty keywords"
                )
            out[ticker_clean] = cleaned
        return out

    @field_validator("trending_topic_window_hours")
    @classmethod
    def _positive_window(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("trending_topic_window_hours must be positive")
        return v


def load_news_config(path: Path | str = DEFAULT_NEWS_CONFIG_PATH) -> NewsConfig:
    """Read + validate `config/news.yaml` (or an override path).

    Raises `FileNotFoundError` if the file is missing, `ValueError` on a
    non-mapping root, and `pydantic.ValidationError` on schema violations.
    """
    p = Path(path)
    with p.open(encoding="utf-8") as f:
        raw: Any = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ValueError(f"news config at {p} must be a YAML mapping")
    return NewsConfig.model_validate(raw)
