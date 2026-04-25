"""Tests for caimts.snapshots.reader."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from caimts.common.models import Snapshot, SnapshotMode
from caimts.snapshots import reader, writer
from caimts.snapshots.reader import (
    SnapshotCorruptedError,
    list_snapshots,
    load,
    load_latest,
)
from caimts.snapshots.writer import write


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
    """Both writer and reader resolve SNAPSHOT_DIR off ``writer``; patch both bindings."""
    monkeypatch.setattr(writer, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(reader, "SNAPSHOT_DIR", tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# list_snapshots
# ---------------------------------------------------------------------------


def test_list_snapshots_empty_dir_returns_empty_list(
    _isolate_snapshot_dir: Path,
) -> None:
    assert list_snapshots() == []


def test_list_snapshots_missing_dir_returns_empty_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "does" / "not" / "exist"
    monkeypatch.setattr(writer, "SNAPSHOT_DIR", missing)
    monkeypatch.setattr(reader, "SNAPSHOT_DIR", missing)
    assert list_snapshots() == []


def test_list_snapshots_skips_non_matching_files(
    _isolate_snapshot_dir: Path,
) -> None:
    # Stray files in the directory must be ignored.
    (_isolate_snapshot_dir / ".keep").write_text("")
    (_isolate_snapshot_dir / "notes.txt").write_text("hello")
    (_isolate_snapshot_dir / "2026-04-25T14-30-00-deep-deadbeef.json.tmp").write_text(
        "{}"
    )
    write(_make_snapshot())

    paths = list_snapshots()
    assert len(paths) == 1
    assert paths[0].name == "2026-04-25T14-30-00-deep-a3b1c2d4.json"


def test_list_snapshots_skips_subdirectories(
    _isolate_snapshot_dir: Path,
) -> None:
    (_isolate_snapshot_dir / "archive").mkdir()
    write(_make_snapshot())
    paths = list_snapshots()
    assert len(paths) == 1


def test_list_snapshots_sorted_newest_first(
    _isolate_snapshot_dir: Path,
) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(
        _make_snapshot(
            scan_id="11111111-aaaa-bbbb-cccc-dddddddddddd", timestamp=base
        )
    )
    write(
        _make_snapshot(
            scan_id="22222222-aaaa-bbbb-cccc-dddddddddddd",
            timestamp=base + timedelta(hours=1),
        )
    )
    write(
        _make_snapshot(
            scan_id="33333333-aaaa-bbbb-cccc-dddddddddddd",
            timestamp=base + timedelta(hours=2),
        )
    )
    paths = list_snapshots()
    names = [p.name for p in paths]
    assert names[0].startswith("2026-04-25T14")
    assert names[1].startswith("2026-04-25T13")
    assert names[2].startswith("2026-04-25T12")


def test_list_snapshots_limit(_isolate_snapshot_dir: Path) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    for i in range(5):
        write(
            _make_snapshot(
                scan_id=f"{i:08x}-aaaa-bbbb-cccc-dddddddddddd",
                timestamp=base + timedelta(hours=i),
            )
        )
    assert len(list_snapshots(limit=2)) == 2
    assert len(list_snapshots(limit=10)) == 5
    assert len(list_snapshots()) == 5


def test_list_snapshots_filter_by_mode(_isolate_snapshot_dir: Path) -> None:
    write(_make_snapshot(scan_id="11111111-x", mode=SnapshotMode.QUICK))
    write(_make_snapshot(scan_id="22222222-x", mode=SnapshotMode.QUICK))
    write(_make_snapshot(scan_id="33333333-x", mode=SnapshotMode.DEEP))
    write(_make_snapshot(scan_id="44444444-x", mode=SnapshotMode.DEEP))

    quick = list_snapshots(mode=SnapshotMode.QUICK)
    assert len(quick) == 2
    assert all("-quick-" in p.name for p in quick)

    deep = list_snapshots(mode=SnapshotMode.DEEP)
    assert len(deep) == 2
    assert all("-deep-" in p.name for p in deep)


def test_list_snapshots_filter_by_since(_isolate_snapshot_dir: Path) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(_make_snapshot(scan_id="11111111-x", timestamp=base))
    write(
        _make_snapshot(
            scan_id="22222222-x", timestamp=base + timedelta(hours=1)
        )
    )
    write(
        _make_snapshot(
            scan_id="33333333-x", timestamp=base + timedelta(hours=2)
        )
    )

    cutoff = base + timedelta(hours=1)
    out = list_snapshots(since=cutoff)
    assert len(out) == 2
    assert out[0].name.startswith("2026-04-25T14")
    assert out[1].name.startswith("2026-04-25T13")


def test_list_snapshots_filter_combines_with_and(
    _isolate_snapshot_dir: Path,
) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(
        _make_snapshot(
            scan_id="11111111-x", timestamp=base, mode=SnapshotMode.QUICK
        )
    )
    write(
        _make_snapshot(
            scan_id="22222222-x",
            timestamp=base + timedelta(hours=1),
            mode=SnapshotMode.DEEP,
        )
    )
    write(
        _make_snapshot(
            scan_id="33333333-x",
            timestamp=base + timedelta(hours=2),
            mode=SnapshotMode.QUICK,
        )
    )

    out = list_snapshots(mode=SnapshotMode.QUICK, since=base + timedelta(hours=1))
    assert len(out) == 1
    assert "33333333" in out[0].name


# ---------------------------------------------------------------------------
# load
# ---------------------------------------------------------------------------


def test_load_round_trip(_isolate_snapshot_dir: Path) -> None:
    snap = _make_snapshot()
    path = write(snap)
    loaded = load(path)
    assert loaded.scan_id == snap.scan_id
    assert loaded.mode == snap.mode
    assert loaded.duration_seconds == snap.duration_seconds


def test_load_accepts_string_path(_isolate_snapshot_dir: Path) -> None:
    snap = _make_snapshot()
    path = write(snap)
    loaded = load(str(path))
    assert loaded.scan_id == snap.scan_id


def test_load_missing_file_raises_filenotfound(
    _isolate_snapshot_dir: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        load(_isolate_snapshot_dir / "does-not-exist.json")


def test_load_malformed_json_raises_corrupted_error(
    _isolate_snapshot_dir: Path,
) -> None:
    p = _isolate_snapshot_dir / "2026-04-25T14-30-00-deep-deadbeef.json"
    p.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(SnapshotCorruptedError) as exc_info:
        load(p)
    assert exc_info.value.path == p


def test_load_unknown_field_raises_corrupted_error(
    _isolate_snapshot_dir: Path,
) -> None:
    # Snapshot has extra="forbid" — unknown field is a validation error.
    p = _isolate_snapshot_dir / "2026-04-25T14-30-00-deep-deadbeef.json"
    p.write_text(
        '{"schema_version":"1.0","scan_id":"x","mode":"deep","timestamp":"2026-04-25T14:30:00Z","duration_seconds":1.0,"watchlist":[],"watchlist_version":"v","prescreen_scores":{},"unknown_field":1}',
        encoding="utf-8",
    )
    with pytest.raises(SnapshotCorruptedError):
        load(p)


def test_snapshot_corrupted_error_excerpt_is_bounded() -> None:
    huge = "x" * 10_000
    err = SnapshotCorruptedError(Path("foo.json"), huge)
    assert len(err.excerpt) == 200


def test_snapshot_corrupted_error_is_value_error_subclass() -> None:
    err = SnapshotCorruptedError(Path("foo.json"), "bad")
    assert isinstance(err, ValueError)


# ---------------------------------------------------------------------------
# load_latest
# ---------------------------------------------------------------------------


def test_load_latest_empty_returns_none(_isolate_snapshot_dir: Path) -> None:
    assert load_latest() is None


def test_load_latest_missing_dir_returns_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "does" / "not" / "exist"
    monkeypatch.setattr(writer, "SNAPSHOT_DIR", missing)
    monkeypatch.setattr(reader, "SNAPSHOT_DIR", missing)
    assert load_latest() is None


def test_load_latest_returns_newest(_isolate_snapshot_dir: Path) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(_make_snapshot(scan_id="11111111-x", timestamp=base))
    write(
        _make_snapshot(
            scan_id="22222222-x", timestamp=base + timedelta(hours=1)
        )
    )
    write(
        _make_snapshot(
            scan_id="33333333-x", timestamp=base + timedelta(hours=2)
        )
    )
    latest = load_latest()
    assert latest is not None
    assert latest.scan_id == "33333333-x"


def test_load_latest_filter_by_mode(_isolate_snapshot_dir: Path) -> None:
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(
        _make_snapshot(
            scan_id="11111111-x", timestamp=base, mode=SnapshotMode.QUICK
        )
    )
    write(
        _make_snapshot(
            scan_id="22222222-x",
            timestamp=base + timedelta(hours=1),
            mode=SnapshotMode.DEEP,
        )
    )

    quick = load_latest(mode=SnapshotMode.QUICK)
    assert quick is not None
    assert quick.scan_id == "11111111-x"

    deep = load_latest(mode=SnapshotMode.DEEP)
    assert deep is not None
    assert deep.scan_id == "22222222-x"


def test_load_latest_no_match_for_mode_returns_none(
    _isolate_snapshot_dir: Path,
) -> None:
    write(_make_snapshot(mode=SnapshotMode.DEEP))
    assert load_latest(mode=SnapshotMode.QUICK) is None


def test_load_latest_corrupt_propagates(_isolate_snapshot_dir: Path) -> None:
    """Corrupt latest snapshot must NOT silently fall back to older snapshot."""
    base = datetime(2026, 4, 25, 12, 0, 0, tzinfo=UTC)
    write(_make_snapshot(scan_id="11111111-x", timestamp=base))

    # Hand-craft a "newer" file that is corrupt — same filename pattern.
    corrupt_name = "2026-04-25T14-30-00-deep-22222222.json"
    (_isolate_snapshot_dir / corrupt_name).write_text(
        "{not valid json", encoding="utf-8"
    )

    with pytest.raises(SnapshotCorruptedError):
        load_latest()
