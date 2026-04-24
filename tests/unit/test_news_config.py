"""Unit tests for `news/config.py` — YAML loading + pydantic validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from caimts.mcp_servers.news.config import (
    NewsConfig,
    RSSFeed,
    load_news_config,
)


def _write(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "news.yaml"
    p.write_text(content, encoding="utf-8")
    return p


# ---------- RSSFeed validator ---------------------------------------------


def test_rss_feed_strips_whitespace() -> None:
    feed = RSSFeed(name="  coindesk ", url="  https://x.com/rss ")
    assert feed.name == "coindesk"
    assert feed.url == "https://x.com/rss"


def test_rss_feed_rejects_empty_name() -> None:
    with pytest.raises(ValidationError):
        RSSFeed(name="   ", url="https://x.com/rss")


def test_rss_feed_rejects_empty_url() -> None:
    with pytest.raises(ValidationError):
        RSSFeed(name="coindesk", url="  ")


# ---------- NewsConfig ----------------------------------------------------


def test_load_valid_config(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
rss_feeds:
  - name: coindesk
    url: https://www.coindesk.com/rss
subreddits:
  - cryptocurrency
  - /r/bitcoin
trending_topic_window_hours: 48
asset_keywords:
  BTC:
    - bitcoin
    - btc
  ETH:
    - ethereum
""",
    )
    cfg = load_news_config(p)
    assert isinstance(cfg, NewsConfig)
    assert len(cfg.rss_feeds) == 1
    assert cfg.rss_feeds[0].name == "coindesk"
    # `/r/` prefix stripped.
    assert cfg.subreddits == ["cryptocurrency", "bitcoin"]
    assert cfg.trending_topic_window_hours == 48
    assert cfg.asset_keywords == {"BTC": ["bitcoin", "btc"], "ETH": ["ethereum"]}


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_news_config(tmp_path / "nope.yaml")


def test_load_non_mapping_root_raises(tmp_path: Path) -> None:
    p = _write(tmp_path, "- just\n- a\n- list\n")
    with pytest.raises(ValueError, match="must be a YAML mapping"):
        load_news_config(p)


def test_asset_keywords_uppercase_ticker(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
asset_keywords:
  btc:
    - bitcoin
""",
    )
    cfg = load_news_config(p)
    assert "BTC" in cfg.asset_keywords
    assert "btc" not in cfg.asset_keywords


def test_asset_keywords_empty_list_rejected(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
asset_keywords:
  BTC: []
""",
    )
    with pytest.raises(ValidationError):
        load_news_config(p)


def test_asset_keywords_all_whitespace_rejected(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
asset_keywords:
  BTC:
    - '   '
    - ''
""",
    )
    with pytest.raises(ValidationError):
        load_news_config(p)


def test_trending_window_must_be_positive(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
trending_topic_window_hours: 0
""",
    )
    with pytest.raises(ValidationError):
        load_news_config(p)


def test_unknown_top_level_key_rejected(tmp_path: Path) -> None:
    p = _write(
        tmp_path,
        """
unknown_setting: 5
""",
    )
    with pytest.raises(ValidationError):
        load_news_config(p)


def test_default_empty_config_loads(tmp_path: Path) -> None:
    p = _write(tmp_path, "{}\n")
    cfg = load_news_config(p)
    assert cfg.rss_feeds == []
    assert cfg.subreddits == []
    assert cfg.asset_keywords == {}


def test_real_repo_config_loads() -> None:
    """The committed `config/news.yaml` must parse cleanly."""
    cfg = load_news_config(Path("config/news.yaml"))
    assert len(cfg.rss_feeds) >= 5  # STORY-005 AC: 5+ feeds
    assert len(cfg.subreddits) >= 3
    # Watchlist majors must have keywords (foot-gun guard).
    for ticker in ("BTC", "ETH", "SOL"):
        assert ticker in cfg.asset_keywords
