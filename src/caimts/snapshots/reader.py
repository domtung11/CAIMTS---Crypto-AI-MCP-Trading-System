"""Read-side API for the market-snapshot archive (FR-012 / NFR-003).

JSON-backed, file-per-scan, viewer-agnostic. Three public surfaces:

- ``list_snapshots(limit, since, mode)`` — directory scan, filename-only
  parsing for filtering (no file open until ``load`` is called).
- ``load(path)`` — strict parse + validate, raises ``SnapshotCorruptedError``.
- ``load_latest(mode)`` — convenience wrapper, returns ``None`` on empty dir.

A malformed snapshot file raises ``SnapshotCorruptedError`` rather than being
silently skipped: snapshots are the validation substrate per NFR-002, so silent
corruption would mask data loss. ``load_latest`` propagates the error rather
than falling back to the next-newest, for the same reason.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from caimts.common.models import Snapshot, SnapshotMode
from caimts.snapshots.writer import SNAPSHOT_DIR

_FILENAME_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})-(quick|deep)-([0-9a-f]{8})\.json$"
)


class SnapshotCorruptedError(ValueError):
    """Raised by ``load`` when a snapshot file fails to parse as a Snapshot.

    ``path`` is the offending file. ``excerpt`` is bounded to 200 chars to
    avoid leaking large payloads into log streams.
    """

    def __init__(self, path: Path, excerpt: str) -> None:
        bounded = excerpt[:200]
        super().__init__(f"snapshot at {path} failed validation: {bounded!r}")
        self.path = path
        self.excerpt = bounded


def list_snapshots(
    limit: int | None = None,
    since: datetime | None = None,
    mode: SnapshotMode | None = None,
) -> list[Path]:
    """Return snapshot paths sorted newest-first, with optional filters.

    Filename-pattern filter skips any non-matching files (``.keep``, stray
    ``.tmp`` from a crashed write, manually-dropped notes). ``since`` and
    ``mode`` filters parse the filename only, never opening the JSON — so
    a corrupted snapshot file does not break listing. Filters compose with
    AND semantics; missing or empty directory yields ``[]`` (no error).
    """
    if not SNAPSHOT_DIR.exists():
        return []

    matched: list[Path] = []
    for p in SNAPSHOT_DIR.iterdir():
        if not p.is_file():
            continue
        m = _FILENAME_RE.match(p.name)
        if m is None:
            continue
        ts_str, mode_str, _scan = m.groups()
        if mode is not None and mode_str != mode.value:
            continue
        if since is not None:
            ts = datetime.strptime(ts_str, "%Y-%m-%dT%H-%M-%S").replace(tzinfo=UTC)
            if ts < since:
                continue
        matched.append(p)

    matched.sort(reverse=True)
    if limit is not None:
        matched = matched[:limit]
    return matched


def load(path: Path | str) -> Snapshot:
    """Load and validate a single snapshot file.

    On parse / validation failure raises ``SnapshotCorruptedError`` (subclass
    of ``ValueError``) — loud failure, not silent skip. ``FileNotFoundError``
    propagates directly (caller passed a bad path; not a corruption issue).
    """
    p = Path(path)
    content = p.read_text(encoding="utf-8")
    try:
        # TODO STORY-014-FOLLOWUP: handle schema_version mismatch when v2 lands.
        return Snapshot.model_validate_json(content)
    except ValidationError as exc:
        raise SnapshotCorruptedError(p, str(exc)) from exc


def load_latest(mode: SnapshotMode | None = None) -> Snapshot | None:
    """Return the newest snapshot (optionally filtered by mode), or ``None``.

    On ``SnapshotCorruptedError`` from the latest entry: propagates. We don't
    silently skip a corrupt latest and return the next-newest — that would
    mask data loss in the validation substrate (NFR-002).
    """
    paths = list_snapshots(limit=1, mode=mode)
    if not paths:
        return None
    return load(paths[0])
