"""Tests for caimts.common.config (watchlist loader, STORY-001 + STORY-006).

2026-04-28 update: CoinGecko removed from top-N resolution. ``_resolve_top_n_symbols``
now slices ``CURATED_TOP_30`` and filters to active Binance spot markets — no
external API required. Tests that previously mocked CoinGecko + WatchlistTopNCache
have been replaced with curated-list–aware equivalents. Cache fallback tests are
removed (nothing to fall back from when the source is a hardcoded constant).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from caimts.common.config import CURATED_TOP_30, WatchlistConfig, load_watchlist

# --------- fakes -------------------------------------------------------------


def _market(base: str, quote: str = "USDT", *, active: bool = True, spot: bool = True) -> dict:
    return {"base": base, "quote": quote, "active": active, "spot": spot}


class FakeExchange:
    """Stand-in for ccxt.binance — only implements load_markets()."""

    def __init__(self, markets: dict[str, Any]) -> None:
        self._markets = markets

    def load_markets(self) -> dict[str, Any]:
        return self._markets


def _binance_markets_fixture() -> dict[str, dict]:
    """Fixture covering the first 10 CURATED_TOP_30 entries + edge cases."""
    return {
        # First 10 curated symbols — all active spot /USDT.
        "BTC/USDT":    _market("BTC"),
        "ETH/USDT":    _market("ETH"),
        "XRP/USDT":    _market("XRP"),
        "BNB/USDT":    _market("BNB"),
        "SOL/USDT":    _market("SOL"),
        "DOGE/USDT":   _market("DOGE"),
        "ADA/USDT":    _market("ADA"),
        "TRX/USDT":    _market("TRX"),
        "LINK/USDT":   _market("LINK"),
        "TON/USDT":    _market("TON"),
        # Edge cases: inactive, non-spot, wrong quote — must be filtered out.
        "DEAD/USDT":   _market("DEAD", active=False),
        "BTC/USDT:USDT": _market("BTC", spot=False),
        "BTC/BUSD":    _market("BTC", quote="BUSD"),
    }


def _write_yaml(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "watchlist.yaml"
    p.write_text(body, encoding="utf-8")
    return p


# --------- CURATED_TOP_30 sanity checks --------------------------------------


def test_curated_top_30_has_exactly_30_entries() -> None:
    """CURATED_TOP_30 must stay at exactly 30 entries."""
    assert len(CURATED_TOP_30) == 30, (
        f"CURATED_TOP_30 has {len(CURATED_TOP_30)} entries, expected 30. "
        "If you added or removed an asset, update this test too."
    )


def test_curated_top_30_has_no_stablecoins() -> None:
    """Stablecoins must never appear in the curated list."""
    stablecoins = {"USDT", "USDC", "BUSD", "DAI", "FDUSD", "TUSD", "USDS", "PYUSD", "LUSD"}
    overlap = stablecoins & set(CURATED_TOP_30)
    assert not overlap, (
        f"Stablecoin(s) found in CURATED_TOP_30: {overlap}. "
        "Remove them — stablecoins carry no directional trading signal."
    )


def test_curated_top_30_has_no_duplicates() -> None:
    assert len(CURATED_TOP_30) == len(set(CURATED_TOP_30)), (
        "CURATED_TOP_30 contains duplicate entries."
    )


def test_curated_top_30_starts_with_btc_eth() -> None:
    """BTC and ETH must remain the top 2 — they anchor the curated order."""
    assert CURATED_TOP_30[0] == "BTC"
    assert CURATED_TOP_30[1] == "ETH"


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


# --------- top-N resolution via curated list (STORY-006) ---------------------


def test_top_n_resolves_from_curated_list_filtered_to_binance(tmp_path: Path) -> None:
    """top-N takes first N entries from CURATED_TOP_30 and filters to Binance spot."""
    p = _write_yaml(tmp_path, "top: 5\n")
    # First 5 curated: BTC, ETH, XRP, BNB, SOL — all in the fixture.
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "XRP/USDT", "BNB/USDT", "SOL/USDT"]


def test_top_n_skips_curated_symbols_not_on_binance(tmp_path: Path) -> None:
    """Curated symbols without an active Binance spot market are silently skipped."""
    p = _write_yaml(tmp_path, "top: 5\n")
    # Only BTC and SOL in this narrow fixture; ETH, XRP, BNB are absent.
    narrow = {"BTC/USDT": _market("BTC"), "SOL/USDT": _market("SOL")}
    cfg = load_watchlist(p, exchange=FakeExchange(narrow))
    assert cfg.symbols == ["BTC/USDT", "SOL/USDT"]


def test_top_n_plus_include_adds_explicit_pair(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 3\ninclude:\n  - DOGE/USDT\n")
    # First 3 curated: BTC, ETH, XRP. DOGE is appended via include.
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT", "XRP/USDT", "DOGE/USDT"]


def test_top_n_plus_exclude_removes_pair(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 3\nexclude:\n  - XRP/USDT\n")
    # First 3 curated: BTC, ETH, XRP. XRP excluded → [BTC, ETH].
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_top_n_include_and_exclude_combined(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 3\ninclude:\n  - DOGE/USDT\nexclude:\n  - ETH/USDT\n",
    )
    # First 3 curated: BTC, ETH, XRP. ETH excluded. DOGE appended.
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "XRP/USDT", "DOGE/USDT"]


def test_include_overlapping_top_n_is_deduped(tmp_path: Path) -> None:
    p = _write_yaml(tmp_path, "top: 2\ninclude:\n  - BTC/USDT\n")
    # BTC already in top-2; include must not add a duplicate.
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_exclude_wins_over_include(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 2\ninclude:\n  - DOGE/USDT\nexclude:\n  - DOGE/USDT\n",
    )
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "ETH/USDT"]


def test_include_exclude_are_case_insensitive(tmp_path: Path) -> None:
    p = _write_yaml(
        tmp_path,
        "top: 2\ninclude:\n  - doge/usdt\nexclude:\n  - Eth/Usdt\n",
    )
    # top-2 = BTC + ETH; ETH excluded (case-insensitive); DOGE included.
    cfg = load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))
    assert cfg.symbols == ["BTC/USDT", "DOGE/USDT"]


def test_top_n_raises_when_no_curated_symbol_is_on_binance(tmp_path: Path) -> None:
    """If the exchange has no matching spot markets, resolution must raise."""
    p = _write_yaml(tmp_path, "top: 5\n")
    with pytest.raises(RuntimeError, match="unable to resolve top-"):
        load_watchlist(p, exchange=FakeExchange({}))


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


def test_error_when_all_top_n_excluded(tmp_path: Path) -> None:
    """Excluding the only top-1 result produces an empty resolved list → error."""
    p = _write_yaml(tmp_path, "top: 1\nexclude:\n  - BTC/USDT\n")
    # top-1 curated = BTC; excluded → empty.
    with pytest.raises(Exception, match="empty symbol list"):
        load_watchlist(p, exchange=FakeExchange(_binance_markets_fixture()))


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
