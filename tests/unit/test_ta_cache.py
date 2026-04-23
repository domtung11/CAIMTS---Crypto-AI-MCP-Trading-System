"""Tests for caimts.mcp_servers.ta.cache.TTLCache."""

from __future__ import annotations

import pytest

from caimts.mcp_servers.ta.cache import TTLCache


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    fake = _Clock()
    monkeypatch.setattr("caimts.mcp_servers.ta.cache.time.monotonic", fake)
    return fake


def test_set_and_get_roundtrip(clock: _Clock) -> None:
    cache: TTLCache = TTLCache(default_ttl=60)
    cache.set(("ohlcv", "BTC/USDT", "1d", 50), [{"ok": True}])
    assert cache.get(("ohlcv", "BTC/USDT", "1d", 50)) == [{"ok": True}]


def test_miss_returns_none(clock: _Clock) -> None:
    cache = TTLCache(default_ttl=60)
    assert cache.get("nope") is None


def test_entry_expires_after_ttl(clock: _Clock) -> None:
    cache = TTLCache(default_ttl=60)
    cache.set("k", "v")
    clock.now = 59.999
    assert cache.get("k") == "v"
    clock.now = 60.0
    assert cache.get("k") is None


def test_expired_entry_is_evicted(clock: _Clock) -> None:
    cache = TTLCache(default_ttl=10)
    cache.set("k", "v")
    clock.now = 100
    assert cache.get("k") is None
    assert len(cache) == 0


def test_per_call_ttl_overrides_default(clock: _Clock) -> None:
    cache = TTLCache(default_ttl=60)
    cache.set("k", "v", ttl=1.0)
    clock.now = 0.5
    assert cache.get("k") == "v"
    clock.now = 1.1
    assert cache.get("k") is None


def test_clear_empties_store(clock: _Clock) -> None:
    cache = TTLCache(default_ttl=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.clear()
    assert cache.get("a") is None
    assert len(cache) == 0


def test_invalid_ttl_rejected() -> None:
    with pytest.raises(ValueError):
        TTLCache(default_ttl=0)
    cache = TTLCache(default_ttl=60)
    with pytest.raises(ValueError):
        cache.set("k", "v", ttl=0)
