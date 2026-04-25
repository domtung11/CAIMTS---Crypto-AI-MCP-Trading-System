# STORY-014: Market-Snapshot Archive

**Epic:** EPIC-003 — Persistence Layer
**Priority:** Must Have
**Story Points:** 3
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-25
**Sprint:** 5 (2026-06-18 → 2026-07-02) — recommended to ship ahead of Sprint 5 (alongside or before STORY-009; see §Sprint Sequencing)

---

## User Story

As **the analyst system**
I want **every scan to persist its full market-state snapshot to a durable, atomic JSON archive**
So that **future viewers (Streamlit dashboards, journal-review skills, ad-hoc Python queries) can reconstruct the exact context that produced any given signal — fulfilling FR-012 (Market-Snapshot Archive) and NFR-002's "no signal reaches the user without a corresponding archive entry"**.

---

## Description

### Background

NFR-002 ([prd line 433](../prd-caimts-2026-04-22.md)) sets the durability bar for both signals and snapshots: *"Signal journal entries and market-snapshot files must be written durably before the chat response is returned. No signals reach the user without a corresponding archive entry."* STORY-013 just delivered the journal half. STORY-014 delivers the snapshot half — the same atomic-durability discipline, applied to the per-scan market-state archive.

NFR-003 ([prd line 449](../prd-caimts-2026-04-22.md)) sets the longevity bar: *"The snapshot and journal schemas must be viewer-agnostic and self-documenting so that the Streamlit dashboard (or any future viewer) can be replaced without data loss."* — JSON is the chosen format because it is plain-text, parseable from any language, and the [`Snapshot`](../../src/caimts/common/models.py) Pydantic model carries `schema_version: "1.0"` by default for forward-compat read paths.

Architecture Component 7 ([architecture-caimts-2026-04-22.md:375-390](../architecture-caimts-2026-04-22.md)) designates [`caimts.snapshots`](../../src/caimts/snapshots/__init__.py) as the module that owns durable per-run market-state archive:

> **Component 7: Snapshot Module (`caimts.snapshots`)**
> **Purpose:** Durable, per-run market-state archive.
> **Responsibilities:**
> - `writer.write_snapshot(snapshot: Snapshot)` — atomic write to `docs/snapshots/{timestamp}.json` (temp + rename)
> - `reader.list_snapshots(limit, since, symbol_filter)` — list available snapshots
> - `reader.load(path)` — load snapshot by path
> - `reader.load_latest()` — convenience
> - Schema versioning — each snapshot includes `schema_version` field
> **Storage Format:** JSON — self-describing, human-readable, parseable anywhere. Per decision D5.

STORY-007 already froze the [`Snapshot`](../../src/caimts/common/models.py) Pydantic schema at v1.0 with `model_config = ConfigDict(extra="forbid", use_enum_values=True)` — the validation contract this story implements against. STORY-001 shipped [`atomic_write_text`](../../src/caimts/common/atomic_io.py) (temp + fsync + `os.replace`). STORY-014 builds the writer/reader layer on top of those substrates — no new external dependencies, no schema changes.

Three sprint-plan-vs-architecture divergences are resolved in this doc (§Sprint-plan / Architecture Divergence): writer name (`write` over `write_snapshot`), reader filter API (`mode` over `symbol_filter`), and filename format (extends sprint plan to include `scan_id` for collision safety).

### Sprint Sequencing — Ship Ahead of Sprint 5

STORY-014 is scheduled Sprint 5 ([sprint-status.yaml:163-166](../sprint-status.yaml)) but is a hard prerequisite for STORY-009 (Analyst MCP Server, Sprint 4 — already documented in [STORY-009.md](STORY-009.md)). STORY-009's `write_snapshot` MCP tool wraps `caimts.snapshots.writer.write()`; without this story, that tool has nothing to call.

**Recommendation:** ship STORY-014 immediately *before* STORY-009 implementation begins. Precedent: STORY-013 (Sprint 4 on paper) shipped ahead of Sprint 4 in 2026-04-25. The pattern is "ship the storage substrate before the consumer that needs it." Total Sprint 4 commitment becomes 8 points (5 STORY-009 + 3 STORY-014) — within the 10-point sprint capacity.

This sequencing is documented in this story doc; the dev-story workflow honors it by picking up STORY-014 next.

### Scope

**In scope:**
- [`src/caimts/snapshots/writer.py`](../../src/caimts/snapshots/writer.py) — `write(snapshot: Snapshot) -> Path` (returns resolved file path), filename helpers, `SNAPSHOT_DIR` module constant
- [`src/caimts/snapshots/reader.py`](../../src/caimts/snapshots/reader.py) — `list_snapshots(limit, since, mode)`, `load(path)`, `load_latest(mode)`, `SnapshotCorruptedError`
- [`src/caimts/snapshots/__init__.py`](../../src/caimts/snapshots/__init__.py) — currently empty file; leave empty (consistent with `caimts.journal.__init__.py`, `caimts.common.atomic_io.__init__.py` style)
- Atomic durability via [`atomic_write_text`](../../src/caimts/common/atomic_io.py) — same substrate as STORY-013's journal writer
- Pydantic-typed boundaries: `write(snapshot: Snapshot)` is mypy-strict typed; `load()` returns `Snapshot` via `Snapshot.model_validate_json`
- [`tests/unit/test_snapshots_writer.py`](../../tests/unit/test_snapshots_writer.py) (~10-12 tests) and [`tests/unit/test_snapshots_reader.py`](../../tests/unit/test_snapshots_reader.py) (~10-12 tests) — write+read round-trip, filename format, both modes (quick/deep), atomic-rename crash safety, list filters, sort order, malformed-file handling, missing-directory handling

**Out of scope:**
- **MCP tool wiring** — STORY-009's `write_snapshot` tool wraps `writer.write()`. This story provides the substrate; the tool is in STORY-009.
- **Compression** — sprint plan AC has no compression requirement; raw JSON is fine at MVP scale (architecture line 1357 estimates ~1-2 MB per deep snapshot, ~700 MB/year — manageable on modern SSDs).
- **Symbol filter on `list_snapshots`** — sprint plan AC line 407 specifies `(limit, since, mode)`; the architecture's `symbol_filter` is deferred to a follow-up story. Rationale documented in §Sprint-plan / Architecture Divergence.
- **Snapshot rotation / archival** — single-directory (`docs/snapshots/`) is fine through the project's expected lifetime. Per-month rotation is a clean follow-up if archive growth becomes painful.
- **Streamlit reader UI** — owned by STORY-016 / STORY-017 / STORY-018. This story provides `list_snapshots` / `load` / `load_latest`; the dashboard wires them up later.
- **Schema-version mismatch handling on read** — only "1.0" exists today. `load()` reads what's there; no version-mismatch branch yet. Leave a `# TODO STORY-014-FOLLOWUP: handle schema_version mismatch` at the parse site so a future v2 reader knows where to branch.
- **Cross-snapshot indexing** — `list_snapshots` does linear directory scan; no SQLite, no manifest file. Architecture decision D5 punts this until file count becomes painful (years out).

### User Flow

System-internal — no human end-user surface. Two consumer types:

1. **Writers** — `caimts.snapshots.writer.write(snapshot)` is called by:
   - **STORY-009 (Analyst MCP Server, Sprint 4)** — `write_snapshot` MCP tool wraps this directly
   - **STORY-010 (Cheap-Mode Skill, Sprint 5)** — calls `write_snapshot` tool to persist the quick-mode briefing snapshot
   - **STORY-011a (Deep-Mode Orchestration, Sprint 6)** — calls `write_snapshot` tool to persist the assembled per-asset deep-mode snapshot
   The call MUST happen before the chat response returns to the user (NFR-002). On any I/O failure during write, the analyst skill aborts and surfaces the error in chat — does NOT silently deliver content without archive (PRD line 438).

2. **Readers** — the reader API has multiple consumers:
   - **STORY-016 (Streamlit Latest-Scan View, Sprint 9)** — uses `load_latest()` for the heatmap
   - **STORY-017 (Streamlit Asset Deep-Dive & Journal, Sprint 9)** — uses `list_snapshots` + `load(path)` for per-asset history
   - **STORY-018 (Streamlit Cross-Run Comparison, Sprint 10)** — uses `list_snapshots(limit=N)` to load multiple side-by-side
   - **Manual inspection** — JSON is human-readable; `cat docs/snapshots/2026-04-25*.json | jq .scan_id` works without running CAIMTS code (NFR-003)

---

## Acceptance Criteria

- [ ] **`caimts.snapshots.writer.write(snapshot: Snapshot) -> Path`** — atomically writes `snapshot.model_dump_json(indent=2)` to `docs/snapshots/{filename}` using [`atomic_write_text`](../../src/caimts/common/atomic_io.py); returns the resolved `Path` object
  - Parent directory `docs/snapshots/` auto-created if missing (matches `atomic_write_text` behavior)
  - Pydantic-typed at the boundary: passing a non-`Snapshot` (e.g., a dict) is a type error caught by mypy strict + Pydantic at the call site
  - JSON is **pretty-printed** (`indent=2`) — these files are read manually too (e.g., `cat docs/snapshots/...json | jq`); the size cost is negligible at MVP scale
  - Returns the absolute or repo-relative path (whichever the caller's `cwd` resolves to) so callers like STORY-009's `write_snapshot` MCP tool can return `{path}` to skills
- [ ] **Filename format:** `{timestamp}-{mode}-{scan_id_short}.json`
  - Where `{timestamp}` is `snapshot.timestamp` formatted via `strftime("%Y-%m-%dT%H-%M-%S")` (ISO-8601 with `:` replaced by `-` for filesystem safety on Windows)
  - Where `{mode}` is `snapshot.mode.value` ("quick" or "deep")
  - Where `{scan_id_short}` is the first 8 characters of `snapshot.scan_id` (UUID v4 prefix; collision-resistant for the project's lifetime)
  - Example: `2026-04-25T14-30-00-deep-a3b1c2d4.json`
  - Sortable: lexicographic order on filename = chronological order (because timestamp leads)
  - Documented divergence from sprint plan AC line 410 (which only required `{timestamp}-{mode}.json`); the `scan_id_short` suffix protects against same-second same-mode collisions and lets `reader.load_by_scan_id` work cleanly if ever added (precedent: STORY-013 superseded sprint-plan AC for `update_outcome` signature)
- [ ] **Atomic durability**: a crash mid-write leaves the snapshot directory in either its pre-write state (no new file) or its fully-written final state — never a partial file. Verified by a test that mocks `os.replace` to raise `OSError` and asserts no partial file is left behind (pattern from [`tests/unit/test_atomic_io.py:40-66`](../../tests/unit/test_atomic_io.py))
- [ ] **`caimts.snapshots.reader.list_snapshots(limit: int | None = None, since: datetime | None = None, mode: SnapshotMode | None = None) -> list[Path]`** — directory scan returning paths
  - Returns paths sorted by filename **descending** (newest first) so callers can take `[:N]` for "last N snapshots"
  - `limit`: keep the first N paths after sorting; `None` means unlimited
  - `since`: keep only snapshots whose **filename timestamp** is `>= since` (avoids opening every file just to filter); `None` means all
  - `mode`: keep only snapshots whose filename includes `-{mode}-` segment; `None` means both modes
  - Filters compose with **AND** semantics
  - Returns `[]` if `docs/snapshots/` is missing or empty (no error)
  - Skips files that don't match the filename pattern (e.g., a stray `.gitkeep` or a `.tmp` artifact from a crashed write)
  - Sprint-plan supersession: dropped `symbol_filter` from architecture (line 381) per the sprint plan; documented in §Sprint-plan / Architecture Divergence
- [ ] **`caimts.snapshots.reader.load(path: Path | str) -> Snapshot`** — load and validate a single snapshot file
  - Reads the file; calls `Snapshot.model_validate_json(content)`
  - On parse / validation failure raises `SnapshotCorruptedError(path, line_excerpt[:200])` (subclass of `ValueError`) — loud failure, not silent skip (rationale: snapshots are the validation substrate per NFR-002; silent corruption masks data loss)
  - On `FileNotFoundError` propagates the error directly (caller passed a bad path; not a corruption issue)
- [ ] **`caimts.snapshots.reader.load_latest(mode: SnapshotMode | None = None) -> Snapshot | None`** — convenience wrapper
  - Internally `list_snapshots(limit=1, mode=mode)` + `load(path)`
  - Returns `None` if no snapshot matches (empty directory, missing directory, or no entry in the requested mode)
  - On `SnapshotCorruptedError` from the latest entry: propagates (don't silently skip a corrupt file and return the next-newest — that masks the corruption)
- [ ] **Pydantic validation on write**: `write(snapshot: Snapshot)` is typed at the boundary (mypy strict catches non-`Snapshot` inputs). No runtime cast or `model_validate` shim — type discipline is the contract
- [ ] **Schema version embedded**: the persisted JSON includes `schema_version: "1.0"` (Pydantic emits it because `Snapshot.schema_version` defaults to `SCHEMA_VERSION = "1.0"` per [models.py:60-103](../../src/caimts/common/models.py))
- [ ] **Empty/missing directory behavior**:
  - `list_snapshots()` → `[]` (no error)
  - `load_latest()` → `None` (no error)
  - `write(snapshot)` → creates `docs/snapshots/` and the file
  - `load("/path/that/does/not/exist.json")` → raises `FileNotFoundError`
- [ ] [`tests/unit/test_snapshots_writer.py`](../../tests/unit/test_snapshots_writer.py) exists with comprehensive coverage of the writer module (target ~10-12 tests; details in §Test Sketch)
- [ ] [`tests/unit/test_snapshots_reader.py`](../../tests/unit/test_snapshots_reader.py) exists with comprehensive coverage of the reader module (target ~10-12 tests)
- [ ] Crash-safety test using `unittest.mock.patch` on `os.replace` — confirms NFR-002's "no partial writes on crash" guarantee for snapshots (mirrors [STORY-013's pattern](STORY-013.md#Test-Sketch))
- [ ] Coverage on `caimts.snapshots` ≥ **90%** (matches `caimts.journal` bar; STORY-013 hit 100% on its module)
- [ ] `uv run ruff check .` clean
- [ ] `uv run mypy src/caimts` strict clean
- [ ] `uv run pytest -m "not network"` passes — no regressions (full suite was 538 after STORY-013; this story adds ~22-25 tests)
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-014 → `status: done`, `actual_points: 3`, `completion_date`, `story_doc: docs/stories/STORY-014.md`; sprint 5 + aggregate metrics adjusted

---

## Technical Notes

### Components

- **New:** [`src/caimts/snapshots/writer.py`](../../src/caimts/snapshots/writer.py)
  - `write(snapshot: Snapshot) -> Path`
  - `_filename_for(snapshot: Snapshot) -> str` — pure helper for the filename format (testable in isolation)
  - `SNAPSHOT_DIR: Path = Path("docs/snapshots")` — module-level constant; tests `monkeypatch` it
- **New:** [`src/caimts/snapshots/reader.py`](../../src/caimts/snapshots/reader.py)
  - `list_snapshots(limit, since, mode) -> list[Path]`
  - `load(path) -> Snapshot`
  - `load_latest(mode) -> Snapshot | None`
  - `class SnapshotCorruptedError(ValueError)`
  - `_FILENAME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})-(quick|deep)-([0-9a-f]{8})\.json$")` — guards against stray files in the directory
  - Imports `SNAPSHOT_DIR` from `writer` (single source of truth; matches journal pattern at [reader.py:25](../../src/caimts/journal/reader.py))
- **Edit:** [`src/caimts/snapshots/__init__.py`](../../src/caimts/snapshots/__init__.py) — currently empty; leave empty for consistency with `caimts.journal.__init__.py`, `caimts.common.atomic_io.__init__.py`, etc.
- **Reused (no changes):**
  - [`src/caimts/common/atomic_io.py`](../../src/caimts/common/atomic_io.py) — `atomic_write_text` for the write
  - [`src/caimts/common/models.py`](../../src/caimts/common/models.py) — `Snapshot`, `AssetSnapshot`, `SnapshotMode` (StrEnum: `QUICK = "quick"`, `DEEP = "deep"`)

### Filename Format & Path Convention

```python
# writer.py

def _filename_for(snapshot: Snapshot) -> str:
    """Build the deterministic filename for a snapshot.

    Format: ``{ISO-timestamp-no-colons}-{mode}-{scan_id_short}.json``
        e.g. ``2026-04-25T14-30-00-deep-a3b1c2d4.json``
    """
    ts = snapshot.timestamp.strftime("%Y-%m-%dT%H-%M-%S")
    mode = snapshot.mode.value if hasattr(snapshot.mode, "value") else str(snapshot.mode)
    scan_short = snapshot.scan_id[:8]
    return f"{ts}-{mode}-{scan_short}.json"
```

**Why `:` is replaced with `-`:** Windows file systems disallow `:` in filenames. ISO-8601 with `:` (e.g., `2026-04-25T14:30:00`) would fail on Windows. The `-` substitution is reversible by `re.sub(r"T(\d{2})-(\d{2})-(\d{2})", r"T\1:\2:\3", filename)` if a future caller needs to round-trip the timestamp out of the filename.

**Why `scan_id_short` (8 chars) and not the full UUID:** UUID v4 has 122 bits of entropy; 8 hex chars (32 bits) gives ~4.3 billion distinct values — enough that two scans started in the same wall-clock second of the same mode are vanishingly unlikely to collide. Full UUID in the filename adds 28 chars per file with no practical collision-safety benefit at MVP scale (likely <1k snapshots over the project lifetime).

**Why filename leads with timestamp:** Lexicographic sort on the filename produces chronological sort. `ls docs/snapshots/` shows oldest-to-newest by default; `ls -r` shows newest-first. `list_snapshots` returns sorted-descending (newest first) by sorting paths in reverse.

**Path style:** `docs/snapshots/` (architecture line 380 specifies this exact path; matches `docs/journal/signals.jsonl` style — both are repo-tracked artifacts per architecture D1).

### Write Semantics — Atomic via `atomic_write_text`

```python
# writer.py

from caimts.common.atomic_io import atomic_write_text
from caimts.common.models import Snapshot

SNAPSHOT_DIR: Path = Path("docs/snapshots")


def write(snapshot: Snapshot) -> Path:
    """Atomically write a snapshot to ``docs/snapshots/{filename}``.

    Returns the resolved file path. Parent directory is auto-created.
    Pydantic-typed at the boundary; passing a non-Snapshot is a mypy error.
    """
    filename = _filename_for(snapshot)
    target = SNAPSHOT_DIR / filename
    content = snapshot.model_dump_json(indent=2)
    atomic_write_text(target, content)
    return target
```

**Why this is sufficient for atomicity:** [`atomic_write_text`](../../src/caimts/common/atomic_io.py) writes to a temp file in the same directory, calls `f.flush()` + `os.fsync()`, then `os.replace(temp, target)` — a POSIX atomic rename (also atomic on Windows ≥ Vista). A crash before `os.replace` leaves only the temp file (no partial `target`); a crash after leaves the fully-written `target`. Either way, no partial-file state.

**Why `indent=2` in `model_dump_json`:** snapshots are read manually during debugging (e.g., `cat docs/snapshots/...json | jq .signals_generated`). Pretty-printing costs ~5% in file size — at the architecture's estimated 1-2 MB per deep snapshot, that's a few KB; negligible. Compare with the journal which uses one-line JSONL because its primary access pattern is line-by-line streaming, not human inspection.

**Why no native append / no rotation:** snapshots are write-once, never appended-to. Each scan produces exactly one file; the file is fully formed at write time. There's no "append a row to today's snapshot" use case — each scan is its own atomic unit.

### Read Semantics

**`list_snapshots`** filter logic:

```python
# reader.py

_FILENAME_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})-(quick|deep)-([0-9a-f]{8})\.json$"
)


def list_snapshots(
    limit: int | None = None,
    since: datetime | None = None,
    mode: SnapshotMode | None = None,
) -> list[Path]:
    if not SNAPSHOT_DIR.exists():
        return []

    matched: list[Path] = []
    for p in SNAPSHOT_DIR.iterdir():
        if not p.is_file():
            continue
        m = _FILENAME_RE.match(p.name)
        if m is None:
            continue  # skip stray files (e.g., .keep, .tmp)
        ts_str, mode_str, _scan = m.groups()
        if mode is not None and mode_str != mode.value:
            continue
        if since is not None:
            ts = datetime.strptime(ts_str, "%Y-%m-%dT%H-%M-%S").replace(tzinfo=timezone.utc)
            if ts < since:
                continue
        matched.append(p)

    matched.sort(reverse=True)  # newest first by filename (ISO-prefix sorts chronologically)
    if limit is not None:
        matched = matched[:limit]
    return matched
```

**Why parse the filename instead of opening every file:** at MVP scale even an O(N) directory scan is fast, but parsing only the filename for filtering means `list_snapshots(since=...)` doesn't need to open and JSON-parse every file just to filter by timestamp. Files only get opened when the caller calls `load(path)`. This also makes `list_snapshots` immune to corrupted-file errors in the directory — a corrupted snapshot doesn't break listing.

**Why naive timezone (UTC assumption):** the filename timestamp is naive (no timezone suffix in the filename string), but `Snapshot.timestamp` is a `datetime` field that Pydantic accepts as either naive or aware. The `strptime` in the filter parse path attaches `tzinfo=timezone.utc` so the `<` comparison with the user's `since` (which may be aware) doesn't `TypeError`. Convention follows STORY-007's existing model usage (UTC throughout).

**`load`** semantics:

```python
def load(path: Path | str) -> Snapshot:
    p = Path(path)
    content = p.read_text(encoding="utf-8")
    try:
        return Snapshot.model_validate_json(content)
    except ValidationError as exc:
        raise SnapshotCorruptedError(
            f"snapshot at {p} failed validation: {str(exc)[:200]}"
        ) from exc
```

`SnapshotCorruptedError(ValueError)` — caller can `try/except` either class. Excerpt bounded to 200 chars to prevent runaway-payload leakage into log streams (mirrors STORY-013's `JournalCorruptedError` design).

**`load_latest`** semantics:

```python
def load_latest(mode: SnapshotMode | None = None) -> Snapshot | None:
    paths = list_snapshots(limit=1, mode=mode)
    if not paths:
        return None
    return load(paths[0])
```

If the latest matching snapshot is corrupt, `load` raises and `load_latest` propagates. **Don't silently skip and return next-newest** — that would mask data loss in the validation substrate.

### Sprint-plan / Architecture Divergence

**Three sprint-plan vs architecture inconsistencies, resolved per user direction in this story doc:**

1. **Writer name:** sprint plan AC line 406 says `caimts.snapshots.writer.write(snapshot)`; architecture line 380 says `writer.write_snapshot(snapshot)`. **Resolved:** use `write(snapshot)` per sprint plan. Rationale: matches [STORY-009.md's existing references](STORY-009.md) (no edit to STORY-009 needed); shorter at call sites; matches Python's convention of `<verb>` not `<verb>_<thing>` when the module name already conveys the thing (`snapshots.writer.write`). Architecture line 380 is documented as superseded; precedent: STORY-013 superseded `update_outcome(signal_id, outcome)` similarly.

2. **Reader filter API:** sprint plan AC line 407 says `list_snapshots(limit, since, mode)`; architecture line 381 says `list_snapshots(limit, since, symbol_filter)`. **Resolved:** match sprint plan — `list_snapshots(limit, since, mode)` only. `symbol_filter` is deferred to a follow-up story. Rationale:
   - Mode filter is more useful for the dashboard's first cut (Latest Scan View needs "show me the latest *quick* briefing" or "the latest *deep* analysis" cleanly)
   - Symbol filter requires opening every snapshot file to check `per_asset` keys — significantly more expensive than mode filter (which is encoded in the filename)
   - Symbol filter is recoverable post-hoc: callers can `list_snapshots(...)` then `load(p)` and check `path in snap.per_asset` themselves. Acceptable v1 latency cost.
   - Documented as a follow-up: `# TODO STORY-014-FOLLOWUP: add symbol_filter when dashboard needs it`

3. **Filename format:** sprint plan AC line 410 says `2026-04-22T14-30-deep.json` (`{timestamp}-{mode}.json`); architecture line 380 says `docs/snapshots/{timestamp}.json` (no mode in filename). **Resolved:** extend sprint plan to `{timestamp}-{mode}-{scan_id_short}.json`. Rationale:
   - Sprint plan's `{timestamp}-{mode}.json` would collide if two scans of the same mode start in the same wall-clock second — extremely rare for solo on-demand workflow but possible if a script invokes `/caimts-quick` twice rapidly. `scan_id_short` (8 hex chars) gives 32 bits of entropy on top.
   - The full `scan_id` (UUID v4) is overkill in the filename — 8 chars is a good middle ground (collision-resistant, still scannable).
   - Architecture's `{timestamp}.json` (no mode) loses the at-a-glance "which kind of scan was this" signal. Mode in filename is a small ergonomic win.

All three divergences follow the **STORY-013 precedent**: sprint-plan AC supersedes architecture wording when the AC is more recent / more specific, and the supersession is documented in this story doc rather than silently followed.

### Test Sketch

**`tests/unit/test_snapshots_writer.py`** (~10-12 tests):

```python
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from caimts.common.models import Snapshot, SnapshotMode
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
        timestamp=timestamp or datetime(2026, 4, 25, 14, 30, 0, tzinfo=timezone.utc),
        duration_seconds=12.5,
        watchlist=["BTC/USDT", "ETH/USDT"],
        watchlist_version="abc123",
        prescreen_scores={"BTC/USDT": 0.75, "ETH/USDT": 0.42},
    )


def test_filename_format_deep() -> None:
    snap = _make_snapshot(mode=SnapshotMode.DEEP)
    assert _filename_for(snap) == "2026-04-25T14-30-00-deep-a3b1c2d4.json"


def test_filename_format_quick() -> None:
    snap = _make_snapshot(mode=SnapshotMode.QUICK)
    assert _filename_for(snap) == "2026-04-25T14-30-00-quick-a3b1c2d4.json"


def test_write_creates_file_in_target_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    snap = _make_snapshot()
    path = write(snap)
    assert path.exists()
    assert path.parent == tmp_path
    assert path.name == "2026-04-25T14-30-00-deep-a3b1c2d4.json"


def test_write_creates_parent_dir_when_missing(tmp_path, monkeypatch) -> None:
    target_dir = tmp_path / "nested" / "snapshots"
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", target_dir)
    snap = _make_snapshot()
    path = write(snap)
    assert path.exists()
    assert path.parent == target_dir


def test_write_round_trip(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    from caimts.snapshots.reader import load
    snap = _make_snapshot()
    path = write(snap)
    loaded = load(path)
    assert loaded.scan_id == snap.scan_id
    assert loaded.mode == snap.mode  # use_enum_values keeps it as a string match
    assert loaded.prescreen_scores == snap.prescreen_scores


def test_write_returns_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    path = write(_make_snapshot())
    assert isinstance(path, Path)


def test_write_pretty_prints_json(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    path = write(_make_snapshot())
    content = path.read_text(encoding="utf-8")
    assert "\n  " in content  # indent=2 — at least one indented line


def test_write_embeds_schema_version(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    path = write(_make_snapshot())
    content = path.read_text(encoding="utf-8")
    assert '"schema_version": "1.0"' in content


def test_write_serializes_mode_as_string(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    path = write(_make_snapshot(mode=SnapshotMode.QUICK))
    content = path.read_text(encoding="utf-8")
    assert '"mode": "quick"' in content


def test_crash_mid_rename_leaves_no_partial_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    snap = _make_snapshot()

    with patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")):
        with pytest.raises(OSError):
            write(snap)

    # No partial write: target absent, no .tmp leftover
    target = tmp_path / "2026-04-25T14-30-00-deep-a3b1c2d4.json"
    assert not target.exists()
    assert not (tmp_path / (target.name + ".tmp")).exists()


def test_write_two_modes_both_persist(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    write(_make_snapshot(mode=SnapshotMode.QUICK))
    write(_make_snapshot(mode=SnapshotMode.DEEP))
    files = sorted(p.name for p in tmp_path.iterdir())
    assert any("-deep-" in f for f in files)
    assert any("-quick-" in f for f in files)


def test_write_large_per_asset_payload(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("caimts.snapshots.writer.SNAPSHOT_DIR", tmp_path)
    snap = _make_snapshot()
    # 50 KB market_pulse_summary; well over PIPE_BUF
    snap = snap.model_copy(update={"market_pulse_summary": "x" * 50_000})
    path = write(snap)
    assert path.stat().st_size > 50_000
```

**`tests/unit/test_snapshots_reader.py`** (~10-12 tests):

```python
def test_list_snapshots_empty_dir_returns_empty_list(tmp_path, monkeypatch): ...
def test_list_snapshots_missing_dir_returns_empty_list(tmp_path, monkeypatch): ...

def test_list_snapshots_skips_non_matching_files(tmp_path, monkeypatch):
    # write `.keep`, `notes.txt`, plus one valid snapshot — only the snapshot is listed

def test_list_snapshots_sorted_newest_first(tmp_path, monkeypatch):
    # write three snapshots at different timestamps; verify reverse-chronological order

def test_list_snapshots_limit(tmp_path, monkeypatch):
    # write 5 snapshots; list_snapshots(limit=2) returns 2

def test_list_snapshots_filter_by_mode(tmp_path, monkeypatch):
    # write 2 quick + 2 deep; list_snapshots(mode=QUICK) returns the 2 quick

def test_list_snapshots_filter_by_since(tmp_path, monkeypatch):
    # write snapshots at t1 < t2 < t3; list_snapshots(since=t2) returns t2 and t3

def test_list_snapshots_filter_combines_with_and(tmp_path, monkeypatch):
    # write quick@t1, deep@t2, quick@t3; list(mode=QUICK, since=t2) returns t3 only

def test_load_round_trip(tmp_path, monkeypatch):
    # write + load, assert equal model state

def test_load_missing_file_raises_filenotfound(tmp_path):
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "does-not-exist.json")

def test_load_malformed_json_raises_corrupted_error(tmp_path):
    p = tmp_path / "2026-04-25T14-30-00-deep-deadbeef.json"
    p.write_text("{not valid json")
    with pytest.raises(SnapshotCorruptedError):
        load(p)

def test_load_unknown_field_raises_corrupted_error(tmp_path):
    p = tmp_path / "2026-04-25T14-30-00-deep-deadbeef.json"
    p.write_text('{"schema_version":"1.0","scan_id":"x","mode":"deep","unknown_field":1}')
    # Snapshot has extra="forbid" — unknown field is a validation error
    with pytest.raises(SnapshotCorruptedError):
        load(p)

def test_load_latest_empty_returns_none(tmp_path, monkeypatch):
    assert load_latest() is None

def test_load_latest_returns_newest(tmp_path, monkeypatch):
    # write t1, t2, t3 — load_latest returns the t3 model

def test_load_latest_filter_by_mode(tmp_path, monkeypatch):
    # write quick@t1, deep@t2 — load_latest(mode=QUICK) returns the t1 model

def test_load_latest_corrupt_propagates(tmp_path, monkeypatch):
    # write a valid snap then a corrupt one with later timestamp
    # load_latest() raises SnapshotCorruptedError (does NOT silently fall back)
```

### Edge Cases

- **Two snapshots with the same `(timestamp, mode, scan_id_short)` tuple** — would collide on filename. `scan_id_short` (8 hex chars = 32 bits) makes this practically impossible at MVP scale. If it ever happened, `atomic_write_text` would atomically *overwrite* the existing file (no error). Documented as theoretical-only; if a real collision is ever observed, extend `scan_id_short` to 12 chars and migrate.
- **Snapshot with naive `timestamp`** — `Snapshot` model doesn't enforce tz-awareness; `strftime("%Y-%m-%dT%H-%M-%S")` works for both naive and aware datetimes. Convention follows STORY-007's UTC throughout; tests use timezone-aware UTC.
- **`since` is naive, filename timestamp is parsed as aware UTC** — Python raises `TypeError` on the comparison. Filter parse path explicitly attaches `timezone.utc` so the comparison works for aware `since`. For naive `since`, the user's responsibility to align — same convention as journal.
- **Stray file in `docs/snapshots/`** (e.g., a `.keep` directory marker, a `.tmp` from a crashed write, a manually-dropped notes file) — `_FILENAME_RE` only matches the canonical pattern; everything else is silently skipped by `list_snapshots`. This is intentional: the directory is a data store, not a test of the user's discipline.
- **A `.tmp` artifact from a crashed `atomic_write_text`** — left behind only if the crash happens *after* `flush+fsync` and *before* `os.replace`. Documented as acceptable: the next successful `atomic_write_text` to the same target name will create a fresh `.tmp` and `os.replace` it; the old `.tmp` is orphaned (small, recoverable by manual delete). Not something `list_snapshots` should touch — the regex skip handles it.
- **`load_latest()` with mode filter that has no matches** — returns `None`. E.g., `load_latest(mode=QUICK)` when only deep scans exist.
- **Pydantic JSON output non-determinism** — `model_dump_json` is deterministic for a fixed model state (Pydantic v2 guarantee). Re-writing the same snapshot produces a byte-identical file.
- **Concurrent `write` calls from two skill instances** — same risk profile as the journal: each scan has its own filename (different `scan_id`), so no actual collision. Atomic-rename guarantees no partial files. STORY-013's deferred file-lock decision applies; no extra discipline needed here.
- **`list_snapshots(since=...)` when no snapshots have a parseable filename** (everything's stray) — returns `[]`.

### Security / Secret Handling

- **No new secrets** — pure local file I/O on existing `atomic_write_text` substrate.
- **Snapshot payloads** include `per_asset[*].news_sentiment` (free-text from news provider), `market_pulse_summary` (Claude's quick-mode briefing), `signals_generated` (signal IDs only — no full signals; those live in the journal), `run_metadata` (token spend, MCP versions). Per NFR-004, the analyst skill MUST NOT include API keys or private URLs in those fields. This story is the storage layer; redaction is the caller's responsibility (architecture decision D1: snapshot files commit to git; "everything in a `Snapshot` is git-public").
- **`SnapshotCorruptedError` excerpt** bounded to 200 chars to prevent runaway-payload leakage into error logs (mirrors `JournalCorruptedError` from STORY-013).
- **No path traversal risk** in `load(path)` — `path` is caller-supplied; `read_text` doesn't follow symlinks dangerously, but a malicious caller could read any file via `load(/etc/passwd)`. This is acceptable because callers are internal (skills, dashboard, journal-review code) — there's no untrusted-input boundary here. If a future story adds an HTTP/MCP boundary that takes `path` from external input, it must validate the path is inside `SNAPSHOT_DIR` first.

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): shipped [`atomic_write_text`](../../src/caimts/common/atomic_io.py)
- **STORY-007** — Signal Schema & Models (done): froze `Snapshot`, `AssetSnapshot`, `SnapshotMode` Pydantic models at v1.0; emitted [`docs/schemas/snapshot.schema.json`](../schemas/snapshot.schema.json)

**Blocks:**
- **STORY-009** — Analyst MCP Server (Sprint 4): `write_snapshot` MCP tool wraps `writer.write()`
- **STORY-010** — Cheap-Mode Skill `/caimts-quick` (Sprint 5): persists quick-mode snapshot via `write_snapshot` tool
- **STORY-011a** — Deep-Mode Orchestration (Sprint 6): persists deep-mode snapshot via `write_snapshot` tool
- **STORY-016** — Streamlit Latest Scan View (Sprint 9): `load_latest()` for the heatmap
- **STORY-017** — Streamlit Asset Deep-Dive & Journal (Sprint 9): `list_snapshots` + `load(path)` for per-asset history
- **STORY-018** — Streamlit Cross-Run Comparison (Sprint 10): `list_snapshots(limit=N)` to load multiple side-by-side

**External Dependencies:** none — Python stdlib + existing `pydantic` dependency. No new requirements.

**External Services:** none — pure local file I/O.

---

## Definition of Done

- [ ] [`src/caimts/snapshots/writer.py`](../../src/caimts/snapshots/writer.py) implements `write`, `_filename_for`, `SNAPSHOT_DIR` per AC
- [ ] [`src/caimts/snapshots/reader.py`](../../src/caimts/snapshots/reader.py) implements `list_snapshots`, `load`, `load_latest`, `SnapshotCorruptedError` per AC
- [ ] [`src/caimts/snapshots/__init__.py`](../../src/caimts/snapshots/__init__.py) — left empty for consistency with `caimts.journal.__init__.py`, etc.
- [ ] [`tests/unit/test_snapshots_writer.py`](../../tests/unit/test_snapshots_writer.py) — ~10-12 tests covering filename format, write+round-trip, parent-dir creation, mode + scan_id encoding, schema_version embedding, pretty-print, large payload, atomic crash safety, both modes
- [ ] [`tests/unit/test_snapshots_reader.py`](../../tests/unit/test_snapshots_reader.py) — ~10-12 tests covering list (empty/missing/sorted/limit/mode/since/combined/skip-stray), load (round-trip/missing/malformed/extra-field), load_latest (empty/newest/mode-filter/corrupt-propagates)
- [ ] Crash-safety test using `unittest.mock.patch` on `os.replace`
- [ ] Coverage on `caimts.snapshots` ≥ 90% (target matches existing `caimts.journal` bar)
- [ ] `uv run ruff check .` clean
- [ ] `uv run mypy src/caimts` strict clean
- [ ] `uv run pytest -m "not network"` passes — no regressions
- [ ] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-014 → `status: done`, `actual_points`, `completion_date`, `story_doc`; sprint 5 + aggregate metrics adjusted
- [ ] Manual smoke (optional): in a Python REPL, build a `Snapshot`, `write(snap)`, `load_latest()` confirms it round-trips. `cat docs/snapshots/<file>.json | jq` shows pretty-printed JSON with the schema version *(deferred — round-trip test in unit suite makes manual smoke redundant)*
- [ ] Committed to `develop` with message `STORY-014: market-snapshot archive — atomic writer + filtered reader`

---

## Story Points Breakdown

- **Writer module** (`writer.py` — `write`, `_filename_for`, `SNAPSHOT_DIR`, atomic plumbing via existing substrate): **0.75 points**
- **Reader module** (`reader.py` — `list_snapshots`, `load`, `load_latest`, `SnapshotCorruptedError`, filename regex, filter composition): **1 point**
- **Tests** (~22-25 unit tests across writer + reader, plus crash-safety): **1 point**
- **Docs + sprint-status update + module docstrings**: **0.25 points**
- **Total: 3 points**

**Rationale:** Three public functions, one custom exception, one filename-format helper. The atomic substrate (`atomic_write_text`) is already in place from STORY-001 and the schema (`Snapshot` + `SnapshotMode`) from STORY-007 — this story is wiring + filename discipline + filter composition, not new substrate. Even slimmer than STORY-013 (5 points; 5 functions + 2 exceptions + atomic substrate worries) because snapshots are write-once-read-many (no in-place edit complexity, no `update_outcome` analog). The biggest risk is the filename-regex robustness against odd filesystem inputs — mitigated by tests covering stray files, naive vs aware datetimes, and missing directories.

---

## Additional Notes

- **Sprint sequencing — ship before STORY-009** — STORY-009 is documented and waiting; this story is its hard prerequisite. Recommended dev-story order: complete STORY-014 *first*, then STORY-009 implementation can proceed against the real `snapshots.writer.write()`. Total Sprint 4 commitment: 8 points (STORY-014's 3 + STORY-009's 5) — within the 10-point capacity. Precedent: STORY-013 (Sprint 4 on paper) shipped ahead of Sprint 4 in 2026-04-25.
- **Three sprint-plan / architecture supersessions documented** — `write` (vs `write_snapshot`), `mode` filter (vs `symbol_filter`), `{timestamp}-{mode}-{scan_id_short}.json` (extends sprint plan). All three follow the STORY-013 precedent of recording divergence in the story doc rather than silently following.
- **`__init__.py` style** — empty (Python defaults) matches `caimts.journal.__init__.py`, `caimts.common.atomic_io.__init__.py`, etc. The story-creation template made `__init__.py` re-exports conditional on existing style; condition not met.
- **`docs/snapshots/.keep`** — stays in git as a directory marker. Real snapshot files are created on first `write` at runtime; never committed empty.
- **JSON pretty-printing (`indent=2`)** — chosen over compact JSON because snapshots are human-read during debugging. Cost: ~5% file size; benefit: `cat snapshot.json | jq` works without piping. Trade-off documented in §Write Semantics.
- **Schema version handling on read** — only "1.0" exists today. `load()` reads what's there; no version-mismatch branch. Leave a `# TODO STORY-014-FOLLOWUP: handle schema_version mismatch` at the parse site so a future v2 reader knows where to branch (mirrors STORY-013's TODO).
- **`SNAPSHOT_DIR` constant** — module-level on `writer.py`. Reader imports it. Tests `monkeypatch` it. Same pattern as STORY-013's `JOURNAL_PATH`.
- **Out-of-scope: rotation** — single-directory `docs/snapshots/` is fine through the project's expected lifetime (~700 MB/year per architecture estimate). Per-month rotation (`docs/snapshots/2026-04/`) is a clean follow-up if file count or size becomes painful.
- **Symbol filter follow-up** — when STORY-017 (Streamlit Asset Deep-Dive) needs "show me every snapshot that touched BTC/USDT", add `symbol_filter` to `list_snapshots`. Implementation: opens each candidate file, checks `path in snap.per_asset`. Acceptable v1 latency cost (~2-3 ms per file × ~1000 files at MVP scale = a few seconds — Streamlit caches via `@st.cache_data`).

---

## Verification

**Local (cold):**
```bash
uv run ruff check .
uv run mypy src/caimts
uv run pytest tests/unit/test_snapshots_writer.py tests/unit/test_snapshots_reader.py -v
uv run pytest -m "not network"        # full suite — confirm no regressions
```

**Manual smoke** (no network required):
```python
from datetime import datetime, timezone
from caimts.common.models import (
    AssetSnapshot, Snapshot, SnapshotMode,
)
from caimts.snapshots.writer import write
from caimts.snapshots.reader import list_snapshots, load, load_latest

snap = Snapshot(
    scan_id="a3b1c2d4-1111-2222-3333-444455556666",
    mode=SnapshotMode.DEEP,
    timestamp=datetime.now(timezone.utc),
    duration_seconds=12.5,
    watchlist=["BTC/USDT", "ETH/USDT"],
    watchlist_version="abc123",
    prescreen_scores={"BTC/USDT": 0.75, "ETH/USDT": 0.42},
    per_asset={
        "BTC/USDT": AssetSnapshot(
            ta={"rsi_4h": 35.0, "trend": "neutral"},
        )
    },
)
path = write(snap)
print(f"Wrote: {path}")
assert path.exists()

paths = list_snapshots(limit=5)
assert path in paths

loaded = load(path)
assert loaded.scan_id == snap.scan_id

latest = load_latest(mode=SnapshotMode.DEEP)
assert latest is not None and latest.scan_id == snap.scan_id
```

Inspect the snapshot manually:
```bash
ls -t docs/snapshots/ | head -3
cat "docs/snapshots/$(ls -t docs/snapshots/ | head -1)" | jq .scan_id
cat "docs/snapshots/$(ls -t docs/snapshots/ | head -1)" | jq .schema_version  # → "1.0"
```

**Crash-safety verification (deterministic, no network):**
The mocked `os.replace` test (`test_crash_mid_rename_leaves_no_partial_file`) is the durable artifact pinning NFR-002's "no partial writes on crash" guarantee for snapshots. Any future change that breaks atomic-rename semantics breaks this test loudly.

**Cross-language reader check (NFR-003 spot-check):**
```bash
python -c "import json; print(json.load(open('docs/snapshots/'+__import__('os').listdir('docs/snapshots/')[0]))['scan_id'])"
# Or, in any other language: read the file, JSON-parse it. Confirms the snapshot is plain JSON and viewer-agnostic.
```

**STORY-009 integration verification (after both stories ship):**
After STORY-009 lands, smoke-test the integration:
```python
from caimts.mcp_servers.analyst import server
out = server.write_snapshot(snap.model_dump(mode="json"))
assert out["status"] == "ok"
assert "path" in out["data"]
```
This proves the seam STORY-014 → STORY-009 is intact end-to-end.

---

## Progress Tracking

**Status History:**
- 2026-04-25: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-25: Implemented by Developer (BMAD dev-story workflow)

**Actual Effort:** 3 points (matched estimate)

**Implementation Notes:**
- Shipped ahead of Sprint 5 alongside STORY-013 (the journal-half of NFR-002), unblocking STORY-009's `write_snapshot` MCP tool. Sprint 5 commitment now 5 points (just STORY-010); Sprint 4 absorbed STORY-013 + STORY-014 = 8 points.
- New modules (zero new external dependencies — `atomic_write_text` from STORY-001 + `Snapshot` model from STORY-007 already in place):
  - [`src/caimts/snapshots/writer.py`](../../src/caimts/snapshots/writer.py) — `write(snapshot) -> Path`, `_filename_for(snapshot)`, `SNAPSHOT_DIR` constant. 14 statements, 100% covered.
  - [`src/caimts/snapshots/reader.py`](../../src/caimts/snapshots/reader.py) — `list_snapshots(limit, since, mode)`, `load(path)`, `load_latest(mode)`, `SnapshotCorruptedError`. 48 statements, 100% covered.
  - `__init__.py` left empty per [`caimts.journal.__init__.py`](../../src/caimts/journal/__init__.py) precedent.
- Implementation refinements vs plan:
  - `_filename_for` uses `str(snapshot.mode)` (works for both `SnapshotMode` StrEnum and the plain string Pydantic stores under `use_enum_values=True`) instead of the plan's `hasattr(...).value else str(...)` ternary — same outcome, less ceremony.
  - Used `from datetime import UTC` (Python 3.11+) directly, not `timezone.utc`, per ruff `UP017` (matches the rest of the codebase, e.g., `tests/unit/test_journal_writer.py`).
- Tests: 37 total (15 writer + 22 reader), all passing.
  - Writer: filename format (deep/quick/scan-id-truncation), write+round-trip, parent-dir auto-create, returns Path, pretty-print, schema_version embedding, mode-as-string serialization, both modes coexist, large payload (50 KB market_pulse_summary), per_asset round-trip, **2 crash-mid-rename tests** (mocked `os.replace`) — one on first write (no file), one preserving an existing file.
  - Reader: empty/missing dir → `[]`, skips non-matching files (`.keep`, `.txt`, `.json.tmp`) and subdirectories, sorted newest-first, limit, mode filter, since filter, AND-combined filters; load round-trip + accepts string path; load `FileNotFoundError` on missing; load `SnapshotCorruptedError` on malformed JSON and on `extra="forbid"` violation; excerpt bounded to 200 chars; ValueError subclass; load_latest empty/missing/newest/by-mode/no-match/corrupt-propagates.
- Coverage: **100%** on `caimts.snapshots` (target ≥ 90%, matches STORY-013's `caimts.journal` bar).
- Full suite: **575 unit tests pass** (was 538 before this story; +37 from STORY-014). `uv run ruff check .` and `uv run mypy src/caimts` (strict) clean.
- Three sprint-plan / architecture supersessions implemented as documented in §Sprint-plan / Architecture Divergence — `write` (not `write_snapshot`), `mode` filter (not `symbol_filter`), filename `{ts}-{mode}-{scan_id_short}.json` (extends sprint plan).
- Schema-version mismatch handling deferred via `# TODO STORY-014-FOLLOWUP: handle schema_version mismatch when v2 lands.` at the parse site in [`reader.py:load`](../../src/caimts/snapshots/reader.py).
- Sprint-status metrics: stories_completed 13→14, points_completed 49→52, points_remaining 38→35; sprint 5 `completed: 3` annotation added.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
