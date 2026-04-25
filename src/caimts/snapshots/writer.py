"""Per-scan market-snapshot archive writer (FR-012, NFR-002).

Storage is JSON at ``docs/snapshots/{timestamp}-{mode}-{scan_id_short}.json`` —
one ``Snapshot`` per file, written once per scan, never appended to.

Atomic durability comes from ``atomic_write_text`` (temp + fsync + ``os.replace``).
A crash mid-write leaves the snapshot directory in either its pre-write state
(no new file) or its fully-written final state — never a partial file.

Filename format ``{ISO-timestamp-no-colons}-{mode}-{scan_id_short}.json`` is
sortable lexicographically (newest-last by default) and cross-platform safe
(Windows disallows ``:`` in filenames, so the time fields use ``-``).

Pretty-printed JSON (``indent=2``) — snapshots are read manually during
debugging (``cat snap.json | jq``); the size cost is ~5%, negligible at
the architecture's ~1-2 MB/snapshot estimate.
"""

from __future__ import annotations

from pathlib import Path

from caimts.common.atomic_io import atomic_write_text
from caimts.common.models import Snapshot

SNAPSHOT_DIR: Path = Path("docs/snapshots")


def _filename_for(snapshot: Snapshot) -> str:
    """Build the deterministic filename for a snapshot.

    Format: ``{ISO-timestamp-no-colons}-{mode}-{scan_id_short}.json``,
    e.g. ``2026-04-25T14-30-00-deep-a3b1c2d4.json``.

    ``str(snapshot.mode)`` works for both the ``SnapshotMode`` StrEnum and the
    plain string Pydantic stores when ``use_enum_values=True``.
    """
    ts = snapshot.timestamp.strftime("%Y-%m-%dT%H-%M-%S")
    mode = str(snapshot.mode)
    scan_short = snapshot.scan_id[:8]
    return f"{ts}-{mode}-{scan_short}.json"


def write(snapshot: Snapshot) -> Path:
    """Atomically write a snapshot to ``SNAPSHOT_DIR/{filename}``.

    Returns the resolved file path. Parent directory is auto-created
    (delegated to ``atomic_write_text``). Pydantic-typed at the boundary;
    passing a non-``Snapshot`` is a mypy-strict error at the call site.
    """
    target = SNAPSHOT_DIR / _filename_for(snapshot)
    atomic_write_text(target, snapshot.model_dump_json(indent=2))
    return target
