"""Tests for caimts.common.config (watchlist loader, STORY-001 + STORY-006)."""

from __future__ import annotations

from pathlib import Path

import pytest

from caimts.common.config import WatchlistConfig, load_watchlist
from caimts.common.watchlist_cache import WatchlistTopNCache

# --------- fakes -------------------------------------------------------------


class FakeCoinGecko:
    """Minimal CoinGeckoClient substitute honoring list_top_n_by_market_cap."""

    def __init__(self, result: list[str] | None) -> None:
        self.result = result
        self.calls: list[int] = []

    def list_top_n_by_market_cap(self, n: int) -> list[str] | None:
        self.calls.append(n)
        return self.result


def _market(base: str, quote: str = "USDT", *, active: bool = True, spot: bool = True) -> dict:
    return {"base": base, "quote": quote, "active": active, "spot": spot}


class FakeExchange:
    """Stand-in for ccxt.binance — only implements load_markets()."""

    def __init__(self, markets: dict[str, dict]) -> None:
        self._markets = markets

    def load_markets(self) -> dict[str, dict]:
        return self._markets


def _binance_markets_fixture() -> dict[str, dict]:
    """A small fixture of Binance markets covering the tests' symbols."""
    return {
        "BTC/USDT": _market("BTC"),
        "ETH/USDT": _market("ETH"),
        "SOL/USDT": _market("SOL"),
        "DOGE/USDT": _market("DOGE"),
        "XRP/USDT": _market("XRP"),
        "ADA/USDT": _market("ADA"),
        # Inactive market — should be filtered out.
        "DEAD/USDT": _market("DEAD", active=False),
        # Non-spot market — should be filtered out.
        "BTC/USDT:USDT": _market("BTC", spot=False),
        # Non-USDT quote — should be filtered out.
        "BTC/BUSD": _market("BTC", quote="BUSD"),
    }


def _write_yaml(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "watchlist.yaml"
    p.write_text(body, encoding="utf-8")
    return p


# --------- backward compatibility (STORY-001) --------------------------------


def test_backward_compat_simple_symbols_list(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        """
version: "1.0"
symbols:
  - BTC/USDT
  - ETH/USDT
  - SOL/USDT
""",
    )
    cfg = load_watchlist(p)
    assert isinstance(cfg, WatchlistConfig)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert len(cfg.version) == 12  # sha256 first 12 chars


def test_version_hash_is_order_independent(tmp_path: Path) -> None:
    p1 = _write_yaml(tmp_path, "symbols:\n  - BTC/USDT\n  - ETH/USDT\n")
    p2 = _write_yaml(tmp_path, "symbols:\n  - ETH/USDT\n  - BTC/USDT\n")
    assert load_watchlist(p1).version == load_watchlist(p2).version


def test_symbols_normalized_to_uppercase(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "symbols:\n  - btc/usdt\n  - Eth/Usdt\n")
    cfg = load_watchlist(p)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


# --------- top-N resolution (STORY-006) --------------------------------------


def test_top_n_resolves_via_coingecko_and_filters_binance_markets(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 5\n")
    # CoinGecko returns 5 top coins; FakeExchange supports 4 as active spot/USDT.
    cg = FakeCoinGecko(result=["BTC", "ETH", "USDT", "SOL", "BNB"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)

    # USDT self-quoted and BNB not in the fixture → filtered out.
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert cg.calls == [5]


def test_top_n_plus_include_adds_explicit_pair(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 3\ninclude:\n  - DOGE/USDT\n")
    cg = FakeCoinGecko(result=["BTC", "ETH", "SOL"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "SOL/USDT", "DOGE/USDT"]


def test_top_n_plus_exclude_removes_pair(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 3\nexclude:\n  - SOL/USDT\n")
    cg = FakeCoinGecko(result=["BTC", "ETH", "SOL"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_top_n_include_and_exclude_combined(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 3\ninclude:\n  - DOGE/USDT\n  - XRP/USDT\nexclude:\n  - SOL/USDT\n",
    )
    cg = FakeCoinGecko(result=["BTC", "ETH", "SOL"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "DOGE/USDT", "XRP/USDT"]


def test_include_overlapping_top_n_is_deduped(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 2\ninclude:\n  - BTC/USDT\n")
    cg = FakeCoinGecko(result=["BTC", "ETH"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_exclude_wins_over_include(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 2\ninclude:\n  - DOGE/USDT\nexclude:\n  - DOGE/USDT\n",
    )
    cg = FakeCoinGecko(result=["BTC", "ETH"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_include_exclude_are_case_insensitive(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 2\ninclude:\n  - doge/usdt\nexclude:\n  - Eth/Usdt\n",
    )
    cg = FakeCoinGecko(result=["BTC", "ETH"])
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "DOGE/USDT"]


# --------- cache fallback ----------------------------------------------------


def test_coingecko_success_populates_cache(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 2\n")
    cache_path = tmp_path / "cache.json"
    cg = FakeCoinGecko(result=["BTC", "ETH"])
    cache = WatchlistTopNCache(path=cache_path)
    exchange = FakeExchange(_binance_markets_fixture())

    load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cache.get(2, "USDT") == ["BTC/USDT", "ETH/USDT"]


def test_coingecko_down_falls_back_to_fresh_cache(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 2\n")
    cache_path = tmp_path / "cache.json"
    cache = WatchlistTopNCache(path=cache_path)
    cache.put(2, "USDT", ["BTC/USDT", "ETH/USDT"])

    cg = FakeCoinGecko(result=None)  # simulates API failure
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_coingecko_down_falls_back_to_stale_cache(tmp_path: Path) -> None:
    """If the cache TTL is small enough to expire, stale fallback still works."""
    import json
    from datetime import UTC, datetime, timedelta

    p = _write_yaml(tmp_path, "top: 2\n")
    cache_path = tmp_path / "cache.json"
    # Seed cache with a stale timestamp (2 days ago).
    stale_ts = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    cache_path.write_text(
        json.dumps(
            {"top_2_USDT": {"symbols": ["BTC/USDT", "ETH/USDT"], "cached_at": stale_ts}}
        ),
        encoding="utf-8",
    )
    cache = WatchlistTopNCache(path=cache_path, ttl_seconds=3600.0)

    cg = FakeCoinGecko(result=None)
    exchange = FakeExchange(_binance_markets_fixture())

    cfg = load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_coingecko_down_and_no_cache_raises(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 2\n")
    cg = FakeCoinGecko(result=None)
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    with pytest.raises(RuntimeError, match="unable to resolve top-"):
        load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)


# --------- validation errors -------------------------------------------------


def test_error_when_neither_symbols_nor_top(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "version: '1.0'\n")
    with pytest.raises(Exception, match="either `symbols` or `top`"):
        load_watchlist(p)


def test_error_when_both_symbols_and_top(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "symbols: [BTC/USDT]\ntop: 10\n")
    with pytest.raises(Exception, match="cannot define both"):
        load_watchlist(p)


def test_error_when_symbols_combined_with_include(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "symbols: [BTC/USDT]\ninclude: [ETH/USDT]\n")
    with pytest.raises(Exception, match="only valid alongside `top`"):
        load_watchlist(p)


def test_error_when_symbols_empty_list(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "symbols: []\n")
    with pytest.raises(Exception, match="empty list"):
        load_watchlist(p)


def test_error_when_top_out_of_range(tmp_path: Path) -> None:
    p_low = _write_yaml(tmp_path, "top: 0\n")
    p_high = tmp_path / "high.yaml"
    p_high.write_text("top: 500\n", encoding="utf-8")

    with pytest.raises(Exception, match="`top` must be in 1..250"):
        load_watchlist(p_low)
    with pytest.raises(Exception, match="`top` must be in 1..250"):
        load_watchlist(p_high)


def test_error_on_unknown_field(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "symbols: [BTC/USDT]\nnonsense: true\n")
    with pytest.raises(Exception, match="extra_forbidden|not permitted"):
        load_watchlist(p)


def test_error_when_yaml_not_mapping(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "- BTC/USDT\n- ETH/USDT\n")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_watchlist(p)


def test_error_when_resolved_list_is_empty(tmp_path: Path) -> None:
    """top-N returns symbols but none match Binance markets, no include fills in."""
    p = _write_yaml(tmp_path, "top: 2\n")
    cg = FakeCoinGecko(result=["FAKECOIN1", "FAKECOIN2"])  # not in fixture
    cache = WatchlistTopNCache(path=tmp_path / "cache.json")
    exchange = FakeExchange(_binance_markets_fixture())

    with pytest.raises(Exception, match="empty symbol list|unable to resolve"):
        load_watchlist(p, coingecko=cg, cache=cache, exchange=exchange)


# --------- re-read on every call (FR-005 acceptance) -------------------------


def test_file_reread_reflects_changes(tmp_path: Path) -> None:
    """No process-level caching — editing the file between calls is picked up."""
    p = _write_yaml(tmp_path, "symbols: [BTC/USDT]\n")
    v1 = load_watchlist(p)
    assert v1.symbols == ["BTC/USDT"]

    p.write_text("symbols: [BTC/USDT, ETH/USDT]\n", encoding="utf-8")
    v2 = load_watchlist(p)
    assert v2.symbols == ["BTC/USDT", "ETH/USDT"]
    assert v1.version != v2.version
