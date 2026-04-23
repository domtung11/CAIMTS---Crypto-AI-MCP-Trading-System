"""Tests for WatchlistTopNCache (STORY-006)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from caimts.common.watchlist_cache import WatchlistTopNCache


def test_get_returns_none_when_cache_file_missing(tmp_path: Path) -> None:
    cache = WatchlistTopNCache(path=tmp_path / "missing.json")
    assert cache.get(30, "USDT") is None


def test_put_then_get_round_trip(tmp_path: Path) -> None:
    cache = WatchlistTopNCache(path=tmp_path / "wl.json")
    cache.put(30, "USDT", ["BTC/USDT", "ETH/USDT"])
    assert cache.get(30, "USDT") == ["BTC/USDT", "ETH/USDT"]


def test_get_returns_none_on_missing_key(tmp_path: Path) -> None:
    cache = WatchlistTopNCache(path=tmp_path / "wl.json")
    cache.put(30, "USDT", ["BTC/USDT"])
    assert cache.get(50, "USDT") is None
    assert cache.get(30, "BUSD") is None


def test_stale_entry_returns_none_when_allow_stale_false(tmp_path: Path) -> None:
    cache_path = tmp_path / "wl.json"
    stale_ts = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    cache_path.write_text(
        json.dumps({"top_30_USDT": {"symbols": ["BTC/USDT"], "cached_at": stale_ts}}),
        encoding="utf-8",
    )
    cache = WatchlistTopNCache(path=cache_path, ttl_seconds=3600.0)
    assert cache.get(30, "USDT") is None


def test_stale_entry_returned_with_allow_stale_true(tmp_path: Path) -> None:
    cache_path = tmp_path / "wl.json"
    stale_ts = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    cache_path.write_text(
        json.dumps({"top_30_USDT": {"symbols": ["BTC/USDT"], "cached_at": stale_ts}}),
        encoding="utf-8",
    )
    cache = WatchlistTopNCache(path=cache_path, ttl_seconds=3600.0)
    assert cache.get(30, "USDT", allow_stale=True) == ["BTC/USDT"]


def test_corrupted_cache_file_treated_as_empty(tmp_path: Path) -> None:
    cache_path = tmp_path / "wl.json"
    cache_path.write_text("not valid json{{{", encoding="utf-8")
    cache = WatchlistTopNCache(path=cache_path)
    assert cache.get(30, "USDT") is None
    # Writing over a corrupt file should still succeed.
    cache.put(30, "USDT", ["BTC/USDT"])
    assert cache.get(30, "USDT") == ["BTC/USDT"]


def test_put_preserves_other_entries(tmp_path: Path) -> None:
    cache = WatchlistTopNCache(path=tmp_path / "wl.json")
    cache.put(30, "USDT", ["BTC/USDT"])
    cache.put(50, "USDT", ["ETH/USDT"])
    assert cache.get(30, "USDT") == ["BTC/USDT"]
    assert cache.get(50, "USDT") == ["ETH/USDT"]


def test_put_overwrites_same_key_with_new_timestamp(tmp_path: Path) -> None:
    cache_path = tmp_path / "wl.json"
    cache = WatchlistTopNCache(path=cache_path)
    cache.put(30, "USDT", ["BTC/USDT"])
    cache.put(30, "USDT", ["BTC/USDT", "ETH/USDT"])
    assert cache.get(30, "USDT") == ["BTC/USDT", "ETH/USDT"]


def test_malformed_entry_shape_returns_none(tmp_path: Path) -> None:
    cache_path = tmp_path / "wl.json"
    cache_path.write_text(
        json.dumps({"top_30_USDT": "not a dict"}),
        encoding="utf-8",
    )
    cache = WatchlistTopNCache(path=cache_path)
    assert cache.get(30, "USDT") is None


def test_quote_normalization_is_case_insensitive(tmp_path: Path) -> None:
    cache = WatchlistTopNCache(path=tmp_path / "wl.json")
    cache.put(30, "usdt", ["BTC/USDT"])
    # Reading with uppercase quote returns the same entry.
    assert cache.get(30, "USDT") == ["BTC/USDT"]
