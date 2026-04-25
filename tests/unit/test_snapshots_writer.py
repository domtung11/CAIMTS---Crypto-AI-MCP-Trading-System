"""Tests for caimts.snapshots.writer."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from caimts.common.models import AssetSnapshot, Snapshot, SnapshotMode
from caimts.snapshots import writer
from caimts.snapshots.writer import _filename_for, write


def _make_snapshot(
    *,
    scan_id: str = "a3b1c2d4-1111-2222-3333-444455556666",
    mode: SnapshotMode = SnapshotMode.DEEP,
    timestamp: datetime | None = None,
) -> Snapshot:
    return Snapshot(
        scan_id=scan_id,
        mode=mode,
        timestamp=timestamp or datetime(2026, 4, 25, 14, 30, 0, tzinfo=UTC),
        duration_seconds=12.5,
        watchlist=["BTC/USDT", "ETH/USDT"],
        watchlist_version="abc123",
        prescreen_scores={"BTC/USDT": 0.75, "ETH/USDT": 0.42},
    )


@pytest.fixture(autouse=True)
def _isolate_snapshot_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Point SNAPSHOT_DIR at a per-test tmp directory."""
    monkeypatch.setattr(writer, "SNAPSHOT_DIR", tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# _filename_for
# ---------------------------------------------------------------------------


def test_filename_format_deep() -> None:
    snap = _make_snapshot(mode=SnapshotMode.DEEP)
    assert _filename_for(snap) == "2026-04-25T14-30-00-deep-a3b1c2d4.json"


def test_filename_format_quick() -> None:
    snap = _make_snapshot(mode=SnapshotMode.QUICK)
    assert _filename_for(snap) == "2026-04-25T14-30-00-quick-a3b1c2d4.json"


def test_filename_uses_only_first_8_scan_id_chars() -> None:
    snap = _make_snapshot(scan_id="ffffeeee-1234-5678-90ab-cdef01234567")
    assert _filename_for(snap) == "2026-04-25T14-30-00-deep-ffffeeee.json"


# ---------------------------------------------------------------------------
# write
# ---------------------------------------------------------------------------


def test_write_creates_file_in_target_dir(_isolate_snapshot_dir: Path) -> None:
    path = write(_make_snapshot())
    assert path.exists()
    assert path.parent == _isolate_snapshot_dir
    assert path.name == "2026-04-25T14-30-00-deep-a3b1c2d4.json"


def test_write_returns_path(_isolate_snapshot_dir: Path) -> None:
    path = write(_make_snapshot())
    assert isinstance(path, Path)


def test_write_creates_parent_dir_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target_dir = tmp_path / "nested" / "snapshots"
    monkeypatch.setattr(writer, "SNAPSHOT_DIR", target_dir)
    path = write(_make_snapshot())
    assert path.exists()
    assert path.parent == target_dir


def test_write_round_trip(_isolate_snapshot_dir: Path) -> None:
    from caimts.snapshots.reader import load

    snap = _make_snapshot()
    path = write(snap)
    loaded = load(path)
    assert loaded.scan_id == snap.scan_id
    assert loaded.mode == snap.mode
    assert loaded.prescreen_scores == snap.prescreen_scores
    assert loaded.watchlist == snap.watchlist


def test_write_pretty_prints_json(_isolate_snapshot_dir: Path) -> None:
    path = write(_make_snapshot())
    content = path.read_text(encoding="utf-8")
    assert "\n  " in content


def test_write_embeds_schema_version(_isolate_snapshot_dir: Path) -> None:
    path = write(_make_snapshot())
    content = path.read_text(encoding="utf-8")
    assert '"schema_version": "1.0"' in content


def test_write_serializes_mode_as_string(_isolate_snapshot_dir: Path) -> None:
    path = write(_make_snapshot(mode=SnapshotMode.QUICK))
    content = path.read_text(encoding="utf-8")
    assert '"mode": "quick"' in content


def test_write_two_modes_both_persist(_isolate_snapshot_dir: Path) -> None:
    write(_make_snapshot(mode=SnapshotMode.QUICK))
    write(_make_snapshot(mode=SnapshotMode.DEEP))
    files = sorted(p.name for p in _isolate_snapshot_dir.iterdir())
    assert any("-deep-" in f for f in files)
    assert any("-quick-" in f for f in files)


def test_write_large_per_asset_payload(_isolate_snapshot_dir: Path) -> None:
    snap = _make_snapshot()
    snap = snap.model_copy(update={"market_pulse_summary": "x" * 50_000})
    path = write(snap)
    assert path.stat().st_size > 50_000


def test_write_round_trips_per_asset(_isolate_snapshot_dir: Path) -> None:
    from caimts.snapshots.reader import load

    snap = _make_snapshot().model_copy(
        update={
            "per_asset": {
                "BTC/USDT": AssetSnapshot(
                    ta={"rsi_4h": 35.0, "trend": "neutral"},
                    onchain={"net_flow_24h": -1500.0},
                )
            },
        }
    )
    path = write(snap)
    loaded = load(path)
    assert "BTC/USDT" in loaded.per_asset
    assert loaded.per_asset["BTC/USDT"].ta["rsi_4h"] == 35.0
    assert loaded.per_asset["BTC/USDT"].onchain == {"net_flow_24h": -1500.0}


def test_crash_mid_rename_leaves_no_partial_file(
    _isolate_snapshot_dir: Path,
) -> None:
    """NFR-002: crash mid-write leaves no partial state."""
    snap = _make_snapshot()

    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError, match="boom"),
    ):
        write(snap)

    target = _isolate_snapshot_dir / "2026-04-25T14-30-00-deep-a3b1c2d4.json"
    assert not target.exists()
    assert not (_isolate_snapshot_dir / (target.name + ".tmp")).exists()


def test_crash_preserves_existing_snapshot(_isolate_snapshot_dir: Path) -> None:
    """A crash on a re-write of the same path leaves the original intact."""
    snap = _make_snapshot()
    path = write(snap)
    pre_crash = path.read_text(encoding="utf-8")

    snap2 = snap.model_copy(update={"market_pulse_summary": "rewrite"})
    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError, match="boom"),
    ):
        write(snap2)

    assert path.read_text(encoding="utf-8") == pre_crash
