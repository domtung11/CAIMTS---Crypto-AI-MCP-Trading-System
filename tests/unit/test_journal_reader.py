"""Tests for caimts.journal.reader."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from caimts.common.models import (
    Direction,
    EntryZone,
    ExecutionVenue,
    Signal,
)
from caimts.journal import reader, writer
from caimts.journal.reader import (
    JournalCorruptedError,
    find_by_id,
    iter_signals,
    window,
)
from caimts.journal.writer import append_signal


def _make_signal(
    signal_id: str = "SIG-001",
    symbol: str = "BTC/USDT",
    timestamp: datetime | None = None,
) -> Signal:
    return Signal(
        signal_id=signal_id,
        timestamp=timestamp or datetime(2026, 4, 25, 12, 0, tzinfo=UTC),
        symbol=symbol,
        direction=Direction.LONG,
        execution_venue=ExecutionVenue.SPOT,
        timeframe="4h",
        entry_zone=EntryZone(low=60000, high=62000),
        stop_loss=58000,
        take_profit_targets=[65000, 70000],
        confidence=0.7,
        reasoning_by_source={"ta": "RSI 35"},
        synthesis="bullish reversal",
        data_sources_used=["ta"],
    )


@pytest.fixture(autouse=True)
def _isolate_journal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Both reader and writer share JOURNAL_PATH (reader imports from writer)."""
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr(writer, "JOURNAL_PATH", target)
    # reader imports JOURNAL_PATH at module load — patch the binding it uses too.
    monkeypatch.setattr(reader, "JOURNAL_PATH", target)
    return target


# ---------------------------------------------------------------------------
# iter_signals
# ---------------------------------------------------------------------------


def test_iter_signals_missing_file_yields_nothing(_isolate_journal: Path) -> None:
    assert not _isolate_journal.exists()
    assert list(iter_signals()) == []


def test_iter_signals_empty_file_yields_nothing(_isolate_journal: Path) -> None:
    _isolate_journal.write_text("", encoding="utf-8")
    assert list(iter_signals()) == []


def test_iter_signals_yields_each_line_in_order(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    append_signal(_make_signal("SIG-003"))
    ids = [s.signal_id for s in iter_signals()]
    assert ids == ["SIG-001", "SIG-002", "SIG-003"]


def test_iter_signals_skips_blank_lines(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    # Inject a blank line + whitespace-only line via direct write.
    existing = _isolate_journal.read_text(encoding="utf-8")
    _isolate_journal.write_text(
        existing + "\n   \n" + _make_signal("SIG-002").model_dump_json() + "\n",
        encoding="utf-8",
    )
    ids = [s.signal_id for s in iter_signals()]
    assert ids == ["SIG-001", "SIG-002"]


def test_iter_signals_raises_on_malformed_line(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    existing = _isolate_journal.read_text(encoding="utf-8")
    _isolate_journal.write_text(
        existing + "{this is not a valid signal}\n",
        encoding="utf-8",
    )
    with pytest.raises(JournalCorruptedError) as exc_info:
        list(iter_signals())
    # First line is valid; the broken line is line 2.
    assert exc_info.value.line_number == 2
    assert "{this is not a valid signal}" in exc_info.value.line_excerpt


def test_journal_corrupted_error_excerpt_is_bounded() -> None:
    huge = "x" * 10_000
    err = JournalCorruptedError(line_number=42, line_excerpt=huge)
    assert len(err.line_excerpt) == 200
    assert err.line_number == 42


def test_journal_corrupted_error_is_value_error_subclass() -> None:
    err = JournalCorruptedError(line_number=1, line_excerpt="bad")
    assert isinstance(err, ValueError)


# ---------------------------------------------------------------------------
# find_by_id
# ---------------------------------------------------------------------------


def test_find_by_id_hit_returns_signal(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    found = find_by_id("SIG-002")
    assert found is not None
    assert found.signal_id == "SIG-002"


def test_find_by_id_miss_returns_none(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    assert find_by_id("NOPE") is None


def test_find_by_id_on_missing_file_returns_none(_isolate_journal: Path) -> None:
    assert not _isolate_journal.exists()
    assert find_by_id("SIG-001") is None


# ---------------------------------------------------------------------------
# window
# ---------------------------------------------------------------------------


def _seed_window_journal() -> None:
    base = datetime(2026, 4, 25, 12, 0, tzinfo=UTC)
    append_signal(_make_signal("SIG-001", symbol="BTC/USDT", timestamp=base))
    append_signal(_make_signal("SIG-002", symbol="ETH/USDT", timestamp=base + timedelta(hours=1)))
    append_signal(_make_signal("SIG-003", symbol="BTC/USDT", timestamp=base + timedelta(hours=2)))
    append_signal(_make_signal("SIG-004", symbol="SOL/USDT", timestamp=base + timedelta(hours=3)))


def test_window_no_filters_returns_all(_isolate_journal: Path) -> None:
    _seed_window_journal()
    out = window()
    assert [s.signal_id for s in out] == ["SIG-001", "SIG-002", "SIG-003", "SIG-004"]


def test_window_empty_journal_returns_empty_list(_isolate_journal: Path) -> None:
    assert window() == []
    assert window(symbol="BTC/USDT") == []
    assert window(n_last=5) == []


def test_window_n_last_keeps_tail_in_journal_order(_isolate_journal: Path) -> None:
    _seed_window_journal()
    out = window(n_last=2)
    assert [s.signal_id for s in out] == ["SIG-003", "SIG-004"]


def test_window_n_last_zero_returns_empty(_isolate_journal: Path) -> None:
    _seed_window_journal()
    assert window(n_last=0) == []


def test_window_n_last_negative_raises(_isolate_journal: Path) -> None:
    _seed_window_journal()
    with pytest.raises(ValueError, match="n_last must be non-negative"):
        window(n_last=-1)


def test_window_since_filters_inclusively(_isolate_journal: Path) -> None:
    _seed_window_journal()
    cutoff = datetime(2026, 4, 25, 14, 0, tzinfo=UTC)  # SIG-003 timestamp
    out = window(since=cutoff)
    assert [s.signal_id for s in out] == ["SIG-003", "SIG-004"]


def test_window_symbol_filters_exact_match(_isolate_journal: Path) -> None:
    _seed_window_journal()
    out = window(symbol="BTC/USDT")
    assert [s.signal_id for s in out] == ["SIG-001", "SIG-003"]


def test_window_combined_filters_compose_with_and(_isolate_journal: Path) -> None:
    _seed_window_journal()
    cutoff = datetime(2026, 4, 25, 13, 30, tzinfo=UTC)
    out = window(since=cutoff, symbol="BTC/USDT", n_last=1)
    assert [s.signal_id for s in out] == ["SIG-003"]
