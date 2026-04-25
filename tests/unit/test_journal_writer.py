"""Tests for caimts.journal.writer."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from caimts.common.models import (
    Direction,
    EntryZone,
    ExecutionVenue,
    Signal,
    SignalOutcome,
    SignalOutcomeType,
)
from caimts.journal import writer
from caimts.journal.writer import (
    SignalNotFoundError,
    append_signal,
    update_outcome,
)


def _make_signal(signal_id: str = "SIG-001", symbol: str = "BTC/USDT") -> Signal:
    return Signal(
        signal_id=signal_id,
        timestamp=datetime(2026, 4, 25, 12, 0, tzinfo=UTC),
        symbol=symbol,
        direction=Direction.LONG,
        execution_venue=ExecutionVenue.SPOT,
        timeframe="4h",
        entry_zone=EntryZone(low=60000, high=62000),
        stop_loss=58000,
        take_profit_targets=[65000, 70000],
        confidence=0.7,
        reasoning_by_source={"ta": "RSI 35 oversold", "onchain": "exchange outflow"},
        synthesis="bullish reversal setup",
        data_sources_used=["ta", "onchain"],
    )


def _make_outcome(
    signal_id: str = "SIG-001",
    pnl_pct: float = 4.2,
    notes: str | None = "hit TP1",
) -> SignalOutcome:
    return SignalOutcome(
        signal_id=signal_id,
        outcome=SignalOutcomeType.WIN,
        pnl_pct=pnl_pct,
        notes=notes,
        closed_at=datetime(2026, 4, 26, 12, 0, tzinfo=UTC),
    )


@pytest.fixture(autouse=True)
def _isolate_journal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point JOURNAL_PATH at a per-test tmp file for both writer and reader."""
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr(writer, "JOURNAL_PATH", target)
    return target


def test_append_creates_file_when_missing(_isolate_journal: Path) -> None:
    target = _isolate_journal
    assert not target.exists()
    append_signal(_make_signal())
    assert target.exists()
    lines = target.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "SIG-001" in lines[0]


def test_append_creates_parent_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "nested" / "deeper" / "signals.jsonl"
    monkeypatch.setattr(writer, "JOURNAL_PATH", target)
    append_signal(_make_signal())
    assert target.exists()


def test_append_preserves_existing_content_and_order(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    append_signal(_make_signal("SIG-003"))
    lines = _isolate_journal.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    assert "SIG-001" in lines[0]
    assert "SIG-002" in lines[1]
    assert "SIG-003" in lines[2]


def test_append_each_line_is_valid_json_with_trailing_newline(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    text = _isolate_journal.read_text(encoding="utf-8")
    assert text.endswith("\n")
    for line in text.splitlines():
        round_trip = Signal.model_validate_json(line)
        assert round_trip.signal_id.startswith("SIG-")


def test_append_serializes_enums_as_string_values(_isolate_journal: Path) -> None:
    append_signal(_make_signal())
    line = _isolate_journal.read_text(encoding="utf-8").splitlines()[0]
    assert '"direction":"long"' in line
    assert '"execution_venue":"spot"' in line
    assert '"status":"open"' in line


def test_append_unicode_synthesis_passthrough(_isolate_journal: Path) -> None:
    sig = _make_signal().model_copy(
        update={"synthesis": "café — naïve résumé ✓ — wagmi"}
    )
    append_signal(sig)
    text = _isolate_journal.read_text(encoding="utf-8")
    round_trip = Signal.model_validate_json(text.splitlines()[0])
    assert round_trip.synthesis == "café — naïve résumé ✓ — wagmi"


def test_append_large_payload_round_trips(_isolate_journal: Path) -> None:
    sig = _make_signal().model_copy(update={"synthesis": "x" * 50_000})
    append_signal(sig)
    line = _isolate_journal.read_text(encoding="utf-8").splitlines()[0]
    assert len(line) > 50_000
    round_trip = Signal.model_validate_json(line)
    assert round_trip.synthesis == "x" * 50_000


def test_update_outcome_happy_path(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    update_outcome(_make_outcome("SIG-001"))
    line = _isolate_journal.read_text(encoding="utf-8").splitlines()[0]
    closed = Signal.model_validate_json(line)
    assert closed.status == "closed"
    assert closed.outcome == "win"
    assert closed.outcome_pnl_pct == 4.2
    assert closed.outcome_notes == "hit TP1"
    assert closed.outcome_timestamp == datetime(2026, 4, 26, 12, 0, tzinfo=UTC)


def test_update_outcome_only_mutates_matching_entry(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    append_signal(_make_signal("SIG-003"))
    update_outcome(_make_outcome("SIG-002"))
    lines = _isolate_journal.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    statuses = [Signal.model_validate_json(ln).status for ln in lines]
    assert statuses == ["open", "closed", "open"]


def test_update_outcome_missing_id_raises_signal_not_found(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    with pytest.raises(SignalNotFoundError) as exc_info:
        update_outcome(_make_outcome("SIG-DOES-NOT-EXIST"))
    assert exc_info.value.signal_id == "SIG-DOES-NOT-EXIST"
    assert "SIG-DOES-NOT-EXIST" in str(exc_info.value)


def test_update_outcome_on_missing_file_raises(_isolate_journal: Path) -> None:
    assert not _isolate_journal.exists()
    with pytest.raises(SignalNotFoundError):
        update_outcome(_make_outcome("SIG-001"))


def test_update_outcome_is_idempotent(_isolate_journal: Path) -> None:
    append_signal(_make_signal("SIG-001"))
    outcome = _make_outcome("SIG-001")
    update_outcome(outcome)
    snapshot = _isolate_journal.read_text(encoding="utf-8")
    update_outcome(outcome)
    assert _isolate_journal.read_text(encoding="utf-8") == snapshot


def test_signal_not_found_error_is_lookup_error_subclass() -> None:
    err = SignalNotFoundError("SIG-X")
    assert isinstance(err, LookupError)
    assert err.signal_id == "SIG-X"


def test_append_crash_mid_rename_preserves_existing_file(_isolate_journal: Path) -> None:
    """NFR-002: crash mid-write leaves no partial state."""
    append_signal(_make_signal("SIG-001"))
    pre_crash = _isolate_journal.read_text(encoding="utf-8")

    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError, match="boom"),
    ):
        append_signal(_make_signal("SIG-002"))

    assert _isolate_journal.read_text(encoding="utf-8") == pre_crash
    assert not _isolate_journal.with_name(_isolate_journal.name + ".tmp").exists()


def test_update_outcome_crash_mid_rename_preserves_existing_file(
    _isolate_journal: Path,
) -> None:
    append_signal(_make_signal("SIG-001"))
    pre_crash = _isolate_journal.read_text(encoding="utf-8")

    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError, match="boom"),
    ):
        update_outcome(_make_outcome("SIG-001"))

    assert _isolate_journal.read_text(encoding="utf-8") == pre_crash


def test_append_crash_when_file_missing_leaves_no_file(_isolate_journal: Path) -> None:
    """Crash on the very first append must not leave a partial signals.jsonl."""
    assert not _isolate_journal.exists()
    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError, match="boom"),
    ):
        append_signal(_make_signal("SIG-001"))
    assert not _isolate_journal.exists()
    assert not _isolate_journal.with_name(_isolate_journal.name + ".tmp").exists()
