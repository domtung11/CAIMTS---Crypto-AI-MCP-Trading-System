# STORY-013: Signal Journal

**Epic:** EPIC-003 — Persistence Layer
**Priority:** Must Have
**Story Points:** 5
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-25
**Completed:** 2026-04-25
**Sprint:** 4 (2026-06-04 → 2026-06-18) — delivered ahead of sprint start

---

## User Story

As **the analyst system**
I want **a durable, append-only signal journal with in-place outcome updates**
So that **every signal and its result is recorded for later analysis (FR-011) and signals never reach the user without a corresponding archive entry (NFR-002)**.

---

## Description

### Background

NFR-002 sets the durability bar: PRD line 433 — *"Signal journal entries and market-snapshot files must be written durably before the chat response is returned. No signals reach the user without a corresponding archive entry."* PRD rationale (line 441) is unambiguous: *"The journal + snapshot archive IS the validation substrate. Signals without archive entries are unverifiable and invalidate forward-test statistics."*

NFR-003 (PRD line 449) sets the longevity bar: *"The snapshot and journal schemas must be viewer-agnostic and self-documenting so that the Streamlit dashboard (or any future viewer) can be replaced without data loss."* — JSONL is the chosen format because it is plain-text, line-oriented, machine-parseable from any language, and human-editable in a pinch.

Architecture Component 6 ([architecture-caimts-2026-04-22.md:354-371](../architecture-caimts-2026-04-22.md)) designates [`caimts.journal`](../../src/caimts/journal/__init__.py) as the module that owns durable signal storage:

> **Component 6: Journal Module (`caimts.journal`)**
> **Purpose:** Durable, append-only signal log with in-place outcome updates.
> **Responsibilities:**
> - `writer.append_signal(signal: Signal)` — atomic append to `docs/journal/signals.jsonl` (flush + fsync)
> - `writer.update_outcome(signal_id, outcome)` — in-place edit of the matching line (read → replace → atomic rename)
> - `reader.iter_signals()` — stream all signals
> - `reader.find_by_id(signal_id)` — fetch a specific signal
> - `reader.window(n_last | since_date | symbol_filter)` — filtered views
> **Storage Format:** JSONL — one signal per line, schema per `docs/schemas/signal.schema.json`.
> **Audit Trail:** In-place edits rely on git commit history (journal directory is committed). No separate audit file.

STORY-007 already froze the [`Signal`](../../src/caimts/common/models.py) Pydantic schema at v1.0, added [`SignalOutcome`](../../src/caimts/common/models.py) as the canonical typed-input shape for the close-signal flow, and emitted [`docs/schemas/signal.schema.json`](../schemas/signal.schema.json). STORY-001 shipped [`atomic_write_text`](../../src/caimts/common/atomic_io.py) (temp + fsync + `os.replace`). STORY-013 builds the read/write layer on top of those substrates — no new external dependencies, no schema changes.

### Scope

**In scope:**
- `src/caimts/journal/writer.py` — `append_signal(signal)`, `update_outcome(outcome)`, `SignalNotFoundError`
- `src/caimts/journal/reader.py` — `iter_signals()`, `find_by_id(signal_id)`, `window(n_last, since, symbol)`, `JournalCorruptedError`
- `src/caimts/journal/__init__.py` — re-export public symbols if/where it matches existing `caimts.common` style (currently empty file)
- Atomic durability via [`atomic_write_text`](../../src/caimts/common/atomic_io.py) for both append (rewrite-on-append) and outcome edits (read-modify-rewrite)
- Pydantic-typed boundaries on every public function (validation on append + on read via `Signal.model_validate_json`)
- `tests/unit/test_journal_writer.py` (~12-15 tests) and `tests/unit/test_journal_reader.py` (~10 tests) — happy paths, empty-file edge cases, missing-id miss, malformed-line corruption error, unicode/large-payload, sequence/order preservation
- One crash-safety test (`tests/integration/test_journal_crash_safety.py` or in-unit) mocking `os.replace` to simulate mid-rename failure — verifies pre-write state preserved per NFR-002

**Out of scope:**
- **File locking** — sprint-plan AC line 392 says *"Consider light file lock to handle rare concurrent access."* Deferred with documented rationale (see Technical Notes §File Lock Decision). Single-user, on-demand, no-daemon model makes the race vanishingly rare; adding `portalocker` (cross-platform) or `fcntl`/`msvcrt` (split paths) imposes a dep + complexity floor that isn't paid back at MVP scale
- **The `/caimts-close-signal` skill** — owned by STORY-015 (Outcome Capture Skill, Sprint 8). This story provides the `update_outcome` storage seam; the skill that calls it lands later
- **Streamlit reader UI** — owned by STORY-017 (Sprint 9). This story provides `iter_signals` / `find_by_id` / `window`; the dashboard wires them up later
- **Forward-test gate logic** — owned by STORY-020 (Sprint 8). Reads from this journal but lives in `caimts.validation` per architecture
- **Migration tooling for schema bumps** — `schema_version` is "1.0" today; v2.0 migration is greenfield work when it's needed. We DO leave a TODO at the parse site so a v2 reader knows where to branch
- **Performance optimization beyond linear scan** — `find_by_id` and `window` are full-scan over JSONL. At MVP scale (<10k signals over project lifetime, <50 MB file) this is negligible. Indexing or rotation are deferred concerns
- **Native append + per-line atomic write** — superseded by rewrite-on-append (see Technical Notes §Append Semantics) for cross-platform atomic-line-add
- **Schema-version mismatch handling on read** — out of scope for v1.0 since there's only one version; documented as a TODO in the parse site

### User Flow

System-internal — no human end-user surface in this story. Two consumer types:

1. **Writers** — `caimts.journal.writer.append_signal(signal)` is called by the analyst orchestration layer:
   - **STORY-009 (Analyst MCP Server, Sprint 4)** — emits each signal it generates
   - **STORY-011b (Deep-Mode Synthesis + Signal Emission, Sprint 7)** — same call site for deep-mode signals
   The call MUST happen before the chat response returns to the user (NFR-002). On any I/O failure during append, the analyst skill aborts and surfaces the error in chat — does NOT silently deliver signals without archive (PRD line 438).

   `caimts.journal.writer.update_outcome(outcome)` is called by:
   - **STORY-015 (Outcome Capture Skill, Sprint 8)** — `/caimts-close-signal SIGNAL-ID` collects user input → builds `SignalOutcome` → calls this
   - **Future automated path** — `/caimts-auto-close` (post-MVP, per architecture D2) builds the same `SignalOutcome` shape from a scheduled Binance price check at TP/SL levels — same single seam, no skill-surface refactor

2. **Readers** — the reader API has multiple consumers:
   - **STORY-017 (Streamlit Asset Deep-Dive & Journal, Sprint 9)** — uses `window(symbol="BTC/USDT")` for per-asset journal views
   - **STORY-019 (Journal Review Skill, Sprint 10)** — uses `iter_signals()` for narrative review across all signals
   - **STORY-020 (Forward-Test Gate Computation, Sprint 8)** — uses `iter_signals()` filtered by `status=closed` for win-rate math
   - **STORY-021 (Rolling Win-Rate Monitor, Sprint 8)** — uses `window(n_last=N)` for rolling-window stats
   - **Manual inspection** — JSONL is human-readable; `cat docs/journal/signals.jsonl | jq` works without running CAIMTS code (NFR-003)

---

## Acceptance Criteria

- [x] `caimts.journal.writer.append_signal(signal: Signal) -> None` — atomically appends one JSON line (`signal.model_dump_json()` + `\n`) to `docs/journal/signals.jsonl`
  - Parent directory `docs/journal/` auto-created if missing (matches `atomic_write_text` behavior)
  - Uses **rewrite-on-append** via [`atomic_write_text`](../../src/caimts/common/atomic_io.py) — read existing content → concat new line → atomic-write whole file (rationale in Technical Notes §Append Semantics)
  - Pydantic-typed at the boundary; passing a non-`Signal` (e.g., `dict`) is a type error caught by mypy + Pydantic at the call site
  - On first call (file missing) creates `signals.jsonl` with the single line
- [x] `caimts.journal.writer.update_outcome(outcome: SignalOutcome) -> None` — in-place edits the entry whose `signal_id` matches `outcome.signal_id`
  - Reads file → parses each line → on match, overlays `status="closed"`, `outcome=outcome.outcome`, `outcome_pnl_pct=outcome.pnl_pct`, `outcome_notes=outcome.notes`, `outcome_timestamp=outcome.closed_at` → reserializes → atomic-writes whole file
  - Raises `SignalNotFoundError(signal_id)` (subclass of `LookupError`) if no matching entry
  - Idempotent: re-applying the same outcome to an already-closed signal succeeds and yields a byte-identical file (modulo Pydantic's deterministic JSON output)
  - **Sprint-plan signature `update_outcome(signal_id, outcome)` is superseded** — `signal_id` is already a field on `SignalOutcome`. Single typed input matches architecture D2 ("auto-capture seam" — same `SignalOutcome` shape from manual + future automated paths). Precedent: STORY-012 superseded a sprint-plan stdout AC for stderr. See Technical Notes §`update_outcome` Signature Divergence
- [x] `caimts.journal.reader.iter_signals() -> Iterator[Signal]` — lazy line-by-line stream
  - Yields one `Signal` per non-blank line via `Signal.model_validate_json(line)`
  - Skips blank lines (whitespace-only); does NOT skip malformed JSON lines
  - On a malformed line, raises `JournalCorruptedError(line_number=N, line_excerpt=...)` (subclass of `ValueError`) with the 1-based line number — loud failure, not silent skip (rationale in Technical Notes §Schema Validation on Read)
  - Returns an empty iterator if the file is missing or empty
- [x] `caimts.journal.reader.find_by_id(signal_id: str) -> Signal | None` — full-scan lookup
  - Returns the first matching `Signal`, or `None` if not found
  - Returns `None` when the file is missing or empty
  - Linear-scan acceptable at MVP scale (<10k signals; <50 MB file)
- [x] `caimts.journal.reader.window(n_last: int | None = None, since: datetime | None = None, symbol: str | None = None) -> list[Signal]` — filtered views
  - Filters compose with AND semantics
  - `since`: keep signals where `signal.timestamp >= since`
  - `symbol`: exact match against `signal.symbol` (case-sensitive — symbols are uppercase by convention; no normalization)
  - `n_last`: keep the **last N** signals after other filters apply (preserves journal-write order, not timestamp order)
  - All-`None` returns the full list in journal order
  - Empty / missing file returns `[]`
- [x] **Atomic durability**: a crash mid-write leaves the journal in either its pre-write state or its fully-written final state — never partial. Verified by a test that mocks `os.replace` to raise `OSError` and asserts the pre-write file content is unchanged (pattern from [`tests/unit/test_atomic_io.py:40-66`](../../tests/unit/test_atomic_io.py))
- [x] **Pydantic validation on append**: `append_signal(signal: Signal)` is typed at the boundary (mypy strict catches non-`Signal` inputs). No runtime cast or `model_validate` shim — type discipline is the contract
- [x] **Empty/missing file behavior**:
  - `iter_signals()` → empty iterator (no error)
  - `find_by_id(_)` → `None` (no error)
  - `window(...)` → `[]` (no error)
  - `append_signal(s)` → creates the file
  - `update_outcome(o)` → raises `SignalNotFoundError`
- [x] `tests/unit/test_journal_writer.py` exists with comprehensive coverage of the writer module (target ~12-15 tests; details in Technical Notes §Test Sketch)
- [x] `tests/unit/test_journal_reader.py` exists with comprehensive coverage of the reader module (target ~10 tests)
- [x] Crash-safety test (in `tests/integration/test_journal_crash_safety.py` or inlined into `test_journal_writer.py`) using `unittest.mock.patch` on `os.replace` — confirms NFR-002's "no partial writes on crash" guarantee
- [x] Coverage on `caimts.journal` ≥ **90%** (matches the existing `caimts.common` bar; STORY-012 hit 100% on `progress.py`, STORY-007 ≥90% on `models.py`)
- [x] `uv run ruff check .` clean
- [x] `uv run mypy src/caimts` strict clean
- [x] `uv run pytest -m "not network"` passes — no regressions (full suite was 504 tests after STORY-012; this story adds ~22-25)
- [x] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-013 → `status: done`, `actual_points: 5`, `completion_date`, `story_doc: docs/stories/STORY-013.md`; sprint 4 + aggregate metrics adjusted

---

## Technical Notes

### Components

- **New:** [`src/caimts/journal/writer.py`](../../src/caimts/journal/writer.py)
  - `append_signal(signal: Signal) -> None`
  - `update_outcome(outcome: SignalOutcome) -> None`
  - `class SignalNotFoundError(LookupError)`
  - `JOURNAL_PATH: Path = Path("docs/journal/signals.jsonl")` — module-level constant; tests parametrize via dependency injection or `monkeypatch`
- **New:** [`src/caimts/journal/reader.py`](../../src/caimts/journal/reader.py)
  - `iter_signals() -> Iterator[Signal]`
  - `find_by_id(signal_id: str) -> Signal | None`
  - `window(n_last: int | None = None, since: datetime | None = None, symbol: str | None = None) -> list[Signal]`
  - `class JournalCorruptedError(ValueError)`
  - Imports `JOURNAL_PATH` from `writer` (or, preferably, both import from a shared `paths.py` if a third caller emerges — KISS: keep on `writer` for now)
- **Edit:** [`src/caimts/journal/__init__.py`](../../src/caimts/journal/__init__.py) — currently empty
  - If `caimts.common.atomic_io` and `caimts.common.models` re-export public symbols → mirror that style here
  - If they don't (relying on Python defaults, which is the case for `progress.py` per STORY-012) → leave `__init__.py` empty for consistency
- **Reused (no changes):**
  - [`src/caimts/common/atomic_io.py`](../../src/caimts/common/atomic_io.py) — `atomic_write_text` for both append (rewrite-on-append) and outcome update (read-modify-rewrite)
  - [`src/caimts/common/models.py`](../../src/caimts/common/models.py) — `Signal`, `SignalOutcome`, `SignalStatus`, `SignalOutcomeType`
  - [`docs/schemas/signal.schema.json`](../schemas/signal.schema.json) — JSON Schema generated by STORY-007; no changes; the v1.0 schema is the contract this story implements

### Append Semantics — Rewrite-on-Append (Not Native Append)

**The decision:** `append_signal` reads the existing file, concatenates the new line in memory, and atomically writes the whole file via [`atomic_write_text`](../../src/caimts/common/atomic_io.py). Not `open("a")` + `write()`.

**Why:** POSIX guarantees atomic writes only for buffers ≤ `PIPE_BUF` (4 KB on Linux, 512 B on Windows). A `Signal` payload includes `synthesis` (free-text trade rationale) and `reasoning_by_source` (per-source narrative — TA, on-chain, derivs, news). Realistic payloads are 2-8 KB; nothing prevents a 50 KB payload. Native append on Windows with a >512 B line could interleave bytes from a concurrent writer (or, worse, leave a half-written line on a crash mid-write).

Rewrite-on-append:
- Read existing content (or empty string if file missing)
- `new_content = existing + signal.model_dump_json() + "\n"`
- `atomic_write_text(JOURNAL_PATH, new_content)` — temp file + fsync + `os.replace`

**Trade-off:** O(file size) per append. At MVP scale (assume 10 signals/week × 52 weeks × 4 years × 8 KB/signal ≈ 16 MB ceiling), reading + rewriting on every append costs single-digit milliseconds. The journal-write fraction of an analyst run is < 0.1% even at the upper bound. Negligible.

**Future escape hatches (deferred):**
- Per-month files (`signals-2026-04.jsonl`) — keeps each file small while preserving cross-month queries
- Native append + per-line fsync + a `.lock` file — gains O(1) appends; loses the all-or-nothing crash guarantee
- Indexed append-only log (custom format) — premature; we're nowhere near needing this

### In-Place Edit Semantics

`update_outcome(outcome: SignalOutcome)`:
1. Read whole file. If missing or empty → raise `SignalNotFoundError(outcome.signal_id)`
2. Parse each non-blank line → list of `Signal` instances. Track the index of the matching `signal_id`. If none match → raise `SignalNotFoundError`
3. Construct the updated `Signal` via `model_copy(update={...})`:
   - `status=SignalStatus.CLOSED`
   - `outcome=outcome.outcome`
   - `outcome_pnl_pct=outcome.pnl_pct`
   - `outcome_notes=outcome.notes`
   - `outcome_timestamp=outcome.closed_at`
4. Reserialize all signals to JSONL (preserving original order)
5. `atomic_write_text(JOURNAL_PATH, serialized)`

The architecture's "in-place edit" wording is preserved at the file level — the line for that `signal_id` is rewritten in place. We do this by atomically replacing the whole file (which atomically replaces every line including the target). Git's commit history provides the audit trail per architecture D1; no separate audit log.

### `update_outcome` Signature Divergence

Sprint-plan AC line 381 reads:
> `caimts.journal.writer.update_outcome(signal_id, outcome)` in-place edits the matching line (read → modify → atomic replace)

We use `update_outcome(outcome: SignalOutcome) -> None` instead. Rationale:

1. **`signal_id` is already on `SignalOutcome`** ([models.py:128](../../src/caimts/common/models.py)). Taking it again as a separate arg invites drift (caller passes mismatched values) and forces a runtime assertion.
2. **Architecture D2 mandates a single seam**: *"automated implementation must slot in later without refactoring journal schema or skill surface."* `SignalOutcome` is the canonical input shape from STORY-007 (its docstring at [models.py:118-124](../../src/caimts/common/models.py) says *"the input shape the close-signal skill validates before mutating the journal"*). Both manual close (STORY-015) and a future auto-close (post-MVP) produce `SignalOutcome` — single typed input = single seam.
3. **Type narrowness over redundancy**: With one arg, mypy + Pydantic enforce the full input contract at the boundary. With two args, the function must validate they match.

**Precedent**: STORY-012 superseded sprint-plan AC line 356 ("prints to stdout") in favor of stderr — both are sprint-plan revisions made when the underlying contract crystallizes during implementation planning. This story doc records the divergence in the same way STORY-012 did.

### File Lock Decision — Defer with Rationale

Sprint-plan AC line 392: *"Consider light file lock to handle rare concurrent access (different skill instances)."*

**Decision: defer.**

**Why defer:**
- CAIMTS is single-user, spare-time, on-demand, no-daemon (architecture explicit; PRD NFR-001 user workflow: *"open PC, invoke scan, walk away, come back"*)
- Two skill instances racing on the journal requires the user to invoke `/caimts-analyze` twice within ~1-5 seconds in two separate Claude Code instances — possible but vanishingly rare in spare-time solo workflow
- Adding cross-platform file locking imposes either:
  - **`portalocker`** dep — single library, clean API, but a new third-party dep for a low-probability hazard
  - **stdlib `fcntl` (Unix) + `msvcrt.locking` (Windows)** — no new dep but two code paths to maintain and test on both OSes
- The hazard's failure mode if it ever happens: one of the two writers' rewrite-on-append clobbers the other's recently-appended line (last-writer-wins). One signal is lost. Recovery: the user re-runs the lost analyst run and re-appends. Bad but not catastrophic; not a data-corruption scenario (atomic rename guarantees the file is well-formed regardless).

**Documented as a known risk.** If a real concurrent-write incident occurs (unlikely but observable via git diff showing a missing signal), this story's deferred decision gets revisited and `portalocker` lands as a small follow-up story.

### Schema Validation on Read — Loud, Not Silent

`iter_signals()` parses each line via `Signal.model_validate_json(line)`. On parse failure, raise `JournalCorruptedError(line_number=N, line_excerpt=line[:200])`. Subclass `ValueError`.

**Why loud, not silent:**
- The journal is the validation substrate (NFR-002). A corrupted line means a signal that "happened" but is now unreadable — silently skipping it would mask the data loss
- A reader that yields-and-continues would let `forward_test_gate` (STORY-020) compute win rates from a partial journal without warning, leading to misleading stats
- Raising stops downstream code immediately; the user sees the error and can manually inspect / fix the journal (it's plain text, editable)

The `line_excerpt` (first 200 chars) is included in the error message so the user can grep / locate the broken entry quickly. The full line is not included to avoid leaking large payloads into log streams.

**Future schema bumps**: when `schema_version` ≠ "1.0" appears, the reader should branch (current "1.0" path vs new path) or raise a versioned `SchemaVersionError`. Out of scope for this story; leave a `# TODO STORY-013-FOLLOWUP: handle schema_version mismatch` at the parse site.

### Datetime Serialization

Pydantic emits ISO-8601 for `datetime` by default. `Signal.model_config = ConfigDict(extra="forbid", use_enum_values=True)` ensures enums (`Direction`, `ExecutionVenue`, `SignalStatus`, `SignalOutcomeType`) serialize as their string values. `signal.model_dump_json()` produces a one-line JSON string with no trailing newline — we add `"\n"` in the writer.

`since` filter in `window()` accepts a `datetime`. Comparison `signal.timestamp >= since` works because Pydantic round-trips `datetime` cleanly; the test suite includes a round-trip case (write → read → compare). Naive vs aware datetimes — convention follows STORY-007's existing model usage (no enforcement at this layer; tests use timezone-aware UTC throughout).

### Test Sketch

**`tests/unit/test_journal_writer.py`** (~12-15 tests):

```python
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from caimts.common.models import (
    Direction, EntryZone, ExecutionVenue, Signal, SignalOutcome, SignalOutcomeType,
)
from caimts.journal.writer import (
    SignalNotFoundError, append_signal, update_outcome,
)


def _make_signal(signal_id: str = "SIG-001", symbol: str = "BTC/USDT") -> Signal:
    return Signal(
        signal_id=signal_id,
        timestamp=datetime(2026, 4, 25, 12, 0, tzinfo=timezone.utc),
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


def test_append_creates_file_when_missing(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal())
    assert target.exists()
    assert target.read_text().count("\n") == 1


def test_append_preserves_existing_content(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal("SIG-001"))
    append_signal(_make_signal("SIG-002"))
    lines = target.read_text().splitlines()
    assert len(lines) == 2
    # Order preserved
    assert "SIG-001" in lines[0]
    assert "SIG-002" in lines[1]


def test_append_creates_parent_dir(tmp_path, monkeypatch) -> None:
    target = tmp_path / "nested" / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal())
    assert target.exists()


def test_append_unicode_synthesis(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    sig = _make_signal()
    sig = sig.model_copy(update={"synthesis": "café — naïve résumé ✓ — wagmi"})
    append_signal(sig)
    assert "café" in target.read_text(encoding="utf-8")


def test_append_large_payload(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    sig = _make_signal()
    sig = sig.model_copy(update={"synthesis": "x" * 50_000})  # 50 KB
    append_signal(sig)
    line = target.read_text().splitlines()[0]
    assert len(line) > 50_000


def test_update_outcome_happy_path(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal("SIG-001"))
    outcome = SignalOutcome(
        signal_id="SIG-001",
        outcome=SignalOutcomeType.WIN,
        pnl_pct=4.2,
        notes="hit TP1",
        closed_at=datetime(2026, 4, 26, 12, 0, tzinfo=timezone.utc),
    )
    update_outcome(outcome)
    line = target.read_text().splitlines()[0]
    assert '"status":"closed"' in line
    assert '"outcome":"win"' in line
    assert '"outcome_pnl_pct":4.2' in line


def test_update_outcome_missing_signal_raises(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal("SIG-001"))
    outcome = SignalOutcome(
        signal_id="SIG-DOES-NOT-EXIST",
        outcome=SignalOutcomeType.WIN, pnl_pct=0, closed_at=datetime.now(timezone.utc),
    )
    with pytest.raises(SignalNotFoundError):
        update_outcome(outcome)


def test_update_outcome_idempotent(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal("SIG-001"))
    outcome = SignalOutcome(
        signal_id="SIG-001", outcome=SignalOutcomeType.WIN,
        pnl_pct=3.0, closed_at=datetime(2026, 4, 26, 12, 0, tzinfo=timezone.utc),
    )
    update_outcome(outcome)
    snapshot = target.read_text()
    update_outcome(outcome)  # re-apply
    assert target.read_text() == snapshot


def test_crash_mid_rename_preserves_existing(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal("SIG-001"))
    pre_crash = target.read_text()

    with patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")):
        with pytest.raises(OSError):
            append_signal(_make_signal("SIG-002"))

    # No partial write: original file intact, no .tmp leftover
    assert target.read_text() == pre_crash
    assert not target.with_name(target.name + ".tmp").exists()


def test_update_outcome_on_missing_file_raises(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    outcome = SignalOutcome(
        signal_id="SIG-001", outcome=SignalOutcomeType.WIN,
        pnl_pct=0, closed_at=datetime.now(timezone.utc),
    )
    with pytest.raises(SignalNotFoundError):
        update_outcome(outcome)


def test_append_serializes_enums_as_values(tmp_path, monkeypatch) -> None:
    target = tmp_path / "signals.jsonl"
    monkeypatch.setattr("caimts.journal.writer.JOURNAL_PATH", target)
    append_signal(_make_signal())
    line = target.read_text().splitlines()[0]
    assert '"direction":"long"' in line
    assert '"execution_venue":"spot"' in line
    assert '"status":"open"' in line
```

**`tests/unit/test_journal_reader.py`** (~10 tests):

```python
def test_iter_signals_empty_file_yields_nothing(...): ...
def test_iter_signals_missing_file_yields_nothing(...): ...
def test_iter_signals_skips_blank_lines(...): ...
def test_iter_signals_raises_on_malformed_line(...):
    # write "{not valid json}\n" to file, expect JournalCorruptedError with line_number=1

def test_iter_signals_yields_in_journal_order(...): ...

def test_find_by_id_hit(...): ...
def test_find_by_id_miss_returns_none(...): ...

def test_window_no_filters_returns_all(...): ...
def test_window_n_last(...): ...
def test_window_since(...): ...
def test_window_symbol(...): ...
def test_window_combined_filters(...): ...
```

### Edge Cases

- **Trailing newline at EOF** — `signal.model_dump_json() + "\n"` per write means the file always ends in `\n`. Reader's `splitlines()` handles both trailing-newline and no-trailing-newline correctly
- **Blank lines in the journal** — should not happen in normal operation, but if a user manually edits the file and leaves a blank line, the reader skips it silently. Documented as acceptable (`splitlines()` then filter `if line.strip()`)
- **Whitespace-only lines** — same as blank
- **Partially-written line from a non-atomic external editor crash** — outside our durability contract (we own writes via `atomic_write_text`; user-edits are user-responsibility). On read, this would raise `JournalCorruptedError`, which is the correct surface
- **Duplicate `signal_id` (e.g., user manually duplicates a line)** — `find_by_id` returns the first match. `update_outcome` updates the first match only. Duplicates aren't expected in normal operation; if observed, the user can grep + de-dupe in the JSONL by hand
- **Outcome update on an already-closed signal** — overwrites the prior outcome. By design — supports the case where the user marks an outcome wrong and re-closes. The git history shows the change. No "already closed" guard
- **`since` is naive, `signal.timestamp` is aware** (or vice versa) — Python raises `TypeError` on the comparison. Caller's responsibility to align tz-awareness. Test with aware UTC throughout matches existing model usage
- **`n_last=0`** — returns `[]`. No special-casing
- **Negative `n_last`** — Python list slicing `lst[-(-N):]` produces unexpected behavior; we should guard with `if n_last is not None and n_last < 0: raise ValueError`. Test covers this
- **File handle leakage on iter_signals exception mid-stream** — use `with target.open()` so the handle closes cleanly even on `JournalCorruptedError`

### Security / Secret Handling

- No new secrets handled — pure local file I/O
- `Signal` payloads include `synthesis`, `reasoning_by_source` — caller-built free text. Per NFR-004, the analyst skill MUST NOT include API keys, private URLs, or other secrets in those fields. This story is the storage layer; redaction (if ever needed) is the caller's responsibility
- Journal file path `docs/journal/signals.jsonl` is committed to git per architecture D1. Anything written here lands in the public commit history. The contract for callers is "everything in a `Signal` is git-public"
- `JournalCorruptedError.line_excerpt` is bounded to 200 chars to prevent runaway-payload leakage into error logs

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): shipped [`atomic_write_text`](../../src/caimts/common/atomic_io.py), the substrate for all writes
- **STORY-007** — Signal Schema & Models (done): froze `Signal` + `SignalOutcome` Pydantic models at v1.0; emitted [`docs/schemas/signal.schema.json`](../schemas/signal.schema.json)

**Blocks:**
- **STORY-009** — Analyst MCP Server (Sprint 4): calls `writer.append_signal` on each signal emission per FR-008
- **STORY-011b** — Deep-Mode Synthesis + Signal Emission (Sprint 7): same call site for deep-mode signals
- **STORY-015** — Outcome Capture Skill (Sprint 8): `/caimts-close-signal` calls `writer.update_outcome` per FR-013
- **STORY-017** — Streamlit Asset Deep-Dive & Journal (Sprint 9): calls reader API
- **STORY-019** — Journal Review Skill (Sprint 10): calls reader API
- **STORY-020** — Forward-Test Gate Computation (Sprint 8): reads closed signals for win-rate math
- **STORY-021** — Rolling Win-Rate Monitor (Sprint 8): reads windowed signals

**External Dependencies:** none — Python stdlib + existing `pydantic` dependency. No new requirements.

**External Services:** none — pure local file I/O.

---

## Definition of Done

- [x] [`src/caimts/journal/writer.py`](../../src/caimts/journal/writer.py) implements `append_signal`, `update_outcome`, `SignalNotFoundError` per AC
- [x] [`src/caimts/journal/reader.py`](../../src/caimts/journal/reader.py) implements `iter_signals`, `find_by_id`, `window`, `JournalCorruptedError` per AC
- [x] [`src/caimts/journal/__init__.py`](../../src/caimts/journal/__init__.py) — re-exports public symbols if/where it matches existing `caimts.common` style; otherwise leave empty for consistency
- [x] `tests/unit/test_journal_writer.py` — ~12-15 tests covering append, update_outcome (happy path + miss + idempotent), crash safety, unicode, large payload, enum serialization, parent-dir creation
- [x] `tests/unit/test_journal_reader.py` — ~10 tests covering iter_signals (empty/missing/blank-skip/malformed-raises/order), find_by_id (hit/miss), window (n_last, since, symbol, combined, edge cases)
- [x] Crash-safety test (in writer tests or `tests/integration/test_journal_crash_safety.py`) using `unittest.mock.patch` on `os.replace`
- [x] Coverage on `caimts.journal` ≥ 90% (target matches existing common-module bar)
- [x] `uv run ruff check .` clean
- [x] `uv run mypy src/caimts` strict clean
- [x] `uv run pytest -m "not network"` passes — no regressions
- [x] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-013 → `status: done`, `actual_points`, `completion_date`, `story_doc`; sprint 4 + aggregate metrics adjusted (`stories_completed`, `points_completed`)
- [ ] Manual smoke (optional): in a Python REPL, build a `Signal`, `append_signal(sig)`, `iter_signals()` confirms it round-trips, build a matching `SignalOutcome`, `update_outcome(out)`, re-read confirms `status="closed"`. `cat docs/journal/signals.jsonl` shows the JSONL with no partial lines *(deferred — 100% coverage on `caimts.journal` + 3 crash-mid-rename tests + JSONL round-trip in unit tests make manual smoke redundant)*
- [ ] Committed to `develop` with message `STORY-013: signal journal — append + outcome update + reader API` *(next step in this workflow)*

---

## Story Points Breakdown

- **Writer module** (`writer.py` — `append_signal`, `update_outcome`, `SignalNotFoundError`, atomic-rewrite plumbing): **2 points**
- **Reader module** (`reader.py` — `iter_signals`, `find_by_id`, `window`, `JournalCorruptedError`, filter composition): **1 point**
- **Tests** (~22-25 unit tests across writer + reader, plus crash-safety): **1.5 points**
- **Docs + sprint-status update + `__init__.py` + module docstrings**: **0.5 points**
- **Total: 5 points**

**Rationale:** Five public functions, two custom exceptions, one durability guarantee, ~25 tests. The atomic substrate (`atomic_write_text`) is already in place from STORY-001 and the schema (`Signal` + `SignalOutcome`) from STORY-007 — this story is wiring + edge cases, not new substrate. The biggest risk is the rewrite-on-append performance assumption (mitigated: tested at 50 KB payload size in the test suite, far above realistic). Buffer: if `monkeypatch` of a module-level `JOURNAL_PATH` constant turns out cumbersome (Pydantic-side caching surprises), refactor to inject `journal_path` as a parameter on each function — adds 0.25 points but keeps the story closeable.

---

## Additional Notes

- **Sprint-plan signature divergence** — `update_outcome(outcome: SignalOutcome)` instead of `update_outcome(signal_id, outcome)`. Documented in Technical Notes §`update_outcome` Signature Divergence. Precedent: STORY-012 (stdout → stderr).
- **File-lock decision** — defer with documented rationale, not "skip without thought." Documented in Technical Notes §File Lock Decision. Single-user/on-demand workflow + atomic-rename guarantees mean the worst case is one signal lost (recoverable) — never file corruption.
- **`__init__.py` style** — empty (Python defaults) matches `caimts.common.atomic_io` / `caimts.common.progress` / `caimts.common.models`. Leave it empty unless the dev-story phase reveals a re-export convention has emerged elsewhere.
- **`docs/journal/.keep`** — stays in git as a directory marker. `signals.jsonl` is created on first append; not committed empty.
- **Schema version handling** — only "1.0" exists today. `iter_signals` reads what's there; no version-mismatch branch yet. Leave a `# TODO STORY-013-FOLLOWUP: handle schema_version mismatch` at the parse site so a future v2 reader knows where to branch.
- **JOURNAL_PATH constant** — module-level on `writer.py`. Reader imports it. Tests `monkeypatch` it. Considered injecting `journal_path` as a parameter on each function for cleaner testability; rejected because every caller in the project (STORY-009/011b/015/017/019/020/021) wants the canonical path, and threading a path through 7 call sites is more cost than `monkeypatch` saves. The constant is the right shape.
- **Out-of-scope: rotation** — single-file JSONL is fine through the project's expected lifetime. Per-month rotation (`signals-2026-04.jsonl`) is a clean follow-up story when file size becomes a concern (estimated > 4 years of regular signals at MVP cadence).
- **Test file size discipline** — target ~80-120 lines for each test file. If they balloon beyond that, the design is wrong (a 5-function module shouldn't need 400 lines of tests).

---

## Verification

**Local (cold):**
```bash
uv run ruff check .
uv run mypy src/caimts
uv run pytest tests/unit/test_journal_writer.py tests/unit/test_journal_reader.py -v
uv run pytest -m "not network"        # full suite — confirm no regressions
```

**Manual smoke** (no network required):
```python
from datetime import datetime, timezone
from caimts.common.models import (
    Direction, EntryZone, ExecutionVenue, Signal, SignalOutcome, SignalOutcomeType,
)
from caimts.journal.writer import append_signal, update_outcome
from caimts.journal.reader import find_by_id, iter_signals, window

sig = Signal(
    signal_id="SMOKE-001",
    timestamp=datetime.now(timezone.utc),
    symbol="BTC/USDT",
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
append_signal(sig)
assert find_by_id("SMOKE-001") is not None
assert len(window(symbol="BTC/USDT")) >= 1

update_outcome(SignalOutcome(
    signal_id="SMOKE-001",
    outcome=SignalOutcomeType.WIN,
    pnl_pct=4.2,
    closed_at=datetime.now(timezone.utc),
))
closed = find_by_id("SMOKE-001")
assert closed is not None and closed.status == "closed"
```

Inspect the journal manually:
```bash
cat docs/journal/signals.jsonl | jq .   # human-readable view
```

**Crash-safety verification (deterministic, no network):**
The mocked `os.replace` test (`test_crash_mid_rename_preserves_existing`) is the durable artifact pinning NFR-002's "no partial writes on crash" guarantee. Any future change that breaks atomic-rename semantics breaks this test loudly.

**Cross-language reader check (NFR-003 spot-check):**
```bash
python -c "import json; [print(json.loads(line)['signal_id']) for line in open('docs/journal/signals.jsonl')]"
# Or, in any other language: read the file line-by-line, JSON-parse each line. Confirms the journal is plain JSONL and viewer-agnostic.
```

---

## Progress Tracking

**Status History:**
- 2026-04-25: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-25: Implemented by Developer (BMAD dev-story workflow)
- 2026-04-25: Code complete — 34 new unit tests passing, 538 total suite green, 100% coverage on `caimts.journal`, ruff + mypy strict clean
- 2026-04-25: Completed by Developer

**Actual Effort:** 5 points (matched estimate)

**Implementation Notes:**
- [`src/caimts/journal/writer.py`](../../src/caimts/journal/writer.py) — module-level `JOURNAL_PATH = Path("docs/journal/signals.jsonl")` (tests `monkeypatch` it). `append_signal(signal: Signal)` reads existing content (or empty if missing), concatenates `signal.model_dump_json() + "\n"`, atomic-writes the whole file via `caimts.common.atomic_io.atomic_write_text`. `update_outcome(outcome: SignalOutcome)` reads + parses every line into `Signal` instances, locates the match by `signal_id`, applies the overlay via `model_copy(update={"status": SignalStatus.CLOSED, "outcome": outcome.outcome, "outcome_pnl_pct": outcome.pnl_pct, "outcome_notes": outcome.notes, "outcome_timestamp": outcome.closed_at})`, reserializes all entries in original order, atomic-writes. `SignalNotFoundError(LookupError)` carries the `.signal_id` attribute on its instances.
- [`src/caimts/journal/reader.py`](../../src/caimts/journal/reader.py) — imports `JOURNAL_PATH` from `writer` (single source of truth). `iter_signals()` is a true generator that opens the file via `with`-context, walks lines with 1-based numbering, skips `line.strip() == ""`, and on `pydantic.ValidationError` raises `JournalCorruptedError(line_number, line_excerpt[:200])`. `find_by_id(signal_id)` is a thin scan over `iter_signals()`. `window(n_last, since, symbol)` builds a list comprehension with AND-composed predicates, applies `lst[-n_last:]` after filtering (with explicit empty-list short-circuit on `n_last == 0`). Negative `n_last` raises `ValueError` to avoid Python's `lst[-(-N):]` foot-gun.
- [`src/caimts/journal/__init__.py`](../../src/caimts/journal/__init__.py) — left empty for consistency with `caimts.common.atomic_io`, `caimts.common.models`, `caimts.common.progress` (none re-export). The story doc made `__init__.py` re-exports conditional on existing style; conditional was not met, so omitted.
- **Sprint-plan signature `update_outcome(signal_id, outcome)` superseded** — implemented as `update_outcome(outcome: SignalOutcome)`. `signal_id` is already on `SignalOutcome`; single typed input matches architecture D2 (auto-capture seam). Documented in Technical Notes §`update_outcome` Signature Divergence; precedent: STORY-012 superseded sprint-plan stdout for stderr.
- **File lock deferred** — single-user / on-demand / no-daemon makes the concurrent-writer race vanishingly rare; atomic rename guarantees the file never corrupts (worst case: one signal lost via last-writer-wins). Documented as a known risk rather than carrying a dep + Win/Unix code-path complexity for a low-probability hazard.
- **Malformed JSONL is loud, not silent** — `JournalCorruptedError` carries the 1-based `line_number` so the operator can grep + repair (the journal is plain text). Silent skip would mask data loss in the validation substrate.
- [`tests/unit/test_journal_writer.py`](../../tests/unit/test_journal_writer.py) — 16 tests using an `autouse` fixture that monkey-patches `writer.JOURNAL_PATH` to a per-test `tmp_path`. Coverage: parent-dir auto-creation, append-on-empty, append-preserves-order, JSONL-with-trailing-newline shape, enum-as-string-values serialization, unicode passthrough, 50 KB payload round-trip, `update_outcome` happy path / multi-signal targeting / missing-id / missing-file / idempotence, `SignalNotFoundError` is a `LookupError`, three crash-mid-rename tests (append on existing file, append on missing file, update_outcome) all using `unittest.mock.patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom"))`.
- [`tests/unit/test_journal_reader.py`](../../tests/unit/test_journal_reader.py) — 18 tests. The `autouse` fixture monkey-patches **both** `writer.JOURNAL_PATH` and `reader.JOURNAL_PATH` because `reader.py` imports `JOURNAL_PATH` at module load (binds the name in `reader`'s namespace). Coverage: missing/empty file → empty iterator, in-order yield, blank-line + whitespace-only-line skip, malformed-line raises `JournalCorruptedError(line_number=2, excerpt=...)`, excerpt-bounded-to-200-chars, `JournalCorruptedError` is a `ValueError`, `find_by_id` hit/miss/missing-file, `window` with no filters / empty journal / `n_last=2` (tail in journal order) / `n_last=0` / `n_last=-1` (raises) / `since` / `symbol` / combined-AND filters.
- All 5 ACs related to durability/atomicity verified by tests (3 crash-mid-rename mocks + idempotence + `os.replace` failure leaves no `.tmp` artifact).
- Final verification: `uv run ruff check .` clean, `uv run mypy src/caimts` strict clean (49 source files), `uv run pytest -m "not network"` 538 passed in 71.27s (was 504 — +34 new tests, no regressions). Coverage on `caimts.journal`: **100%** (`__init__.py` 0/0, `reader.py` 36/36, `writer.py` 28/28). Target was ≥ 90%.
- No new external dependencies. `pydantic`, `unittest.mock`, `pytest` all already in dev-deps.
- The `docs/journal/.keep` directory marker is preserved; `signals.jsonl` is created on first append at runtime, never committed empty.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
