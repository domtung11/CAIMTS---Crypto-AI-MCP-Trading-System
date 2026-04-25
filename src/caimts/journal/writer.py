"""Append-only signal-journal writer (FR-011, NFR-002).

Storage is JSONL at ``docs/journal/signals.jsonl`` — one ``Signal`` per line.
Both append and outcome update funnel through ``atomic_write_text`` (temp +
fsync + ``os.replace``) so a crash mid-write leaves the file in either its
pre-write state or its fully-written final state — never partial.

Append uses a *rewrite-on-append* pattern (read existing content, concat the
new line in memory, atomic-write the whole file) rather than native append.
POSIX guarantees atomic writes only for buffers <= ``PIPE_BUF`` (4 KiB on
Linux, 512 B on Windows); ``Signal`` payloads (with multi-source ``synthesis``
+ ``reasoning_by_source``) routinely exceed those limits, so we pay an
O(file size) cost per append in exchange for an unconditional cross-platform
atomic-line-add guarantee. At MVP scale (<10k signals total, <50 MB file)
the cost is single-digit milliseconds — negligible against the rest of an
analyst run.

Outcome updates use the same atomic substrate: read every line, apply the
overlay onto the matching ``Signal`` via ``model_copy``, reserialize all
lines, atomic-write the whole file. The architecture's "in-place edit" is
preserved at the file level — git's commit history provides the audit trail.

File locking is **deferred** with documented rationale: CAIMTS is single-user
+ on-demand + no-daemon, so the concurrent-writer race is vanishingly rare.
Worst-case failure is one signal lost (last-writer-wins clobbering the rare
overlapping append); the file itself never corrupts thanks to atomic rename.
Revisit if a concurrent-write incident is ever observed.
"""

from __future__ import annotations

from pathlib import Path

from caimts.common.atomic_io import atomic_write_text
from caimts.common.models import Signal, SignalOutcome, SignalStatus

JOURNAL_PATH: Path = Path("docs/journal/signals.jsonl")


class SignalNotFoundError(LookupError):
    """Raised by ``update_outcome`` when no journal entry matches the signal_id."""

    def __init__(self, signal_id: str) -> None:
        super().__init__(f"signal_id={signal_id!r} not found in journal")
        self.signal_id = signal_id


def append_signal(signal: Signal) -> None:
    """Atomically append a signal to the journal.

    Reads existing journal content (empty if missing), concatenates the new
    line, and atomic-writes the whole file. Parent directory is auto-created.
    Cross-platform atomic-line-add via temp + fsync + ``os.replace``.
    """
    line = signal.model_dump_json()
    existing = JOURNAL_PATH.read_text(encoding="utf-8") if JOURNAL_PATH.exists() else ""
    atomic_write_text(JOURNAL_PATH, existing + line + "\n")


def update_outcome(outcome: SignalOutcome) -> None:
    """Apply an outcome to the matching journal entry.

    Reads the journal, locates the entry whose ``signal_id`` matches
    ``outcome.signal_id``, overlays the outcome fields (status -> closed,
    plus outcome / outcome_pnl_pct / outcome_notes / outcome_timestamp),
    reserializes all entries in original order, and atomic-writes the file.

    Raises ``SignalNotFoundError`` if no matching entry exists, including
    when the journal file is missing or empty.

    Idempotent: re-applying the same outcome to an already-closed signal
    yields a byte-identical file (Pydantic's JSON output is deterministic
    for a given model state).
    """
    if not JOURNAL_PATH.exists():
        raise SignalNotFoundError(outcome.signal_id)

    raw_lines = JOURNAL_PATH.read_text(encoding="utf-8").splitlines()
    signals = [Signal.model_validate_json(ln) for ln in raw_lines if ln.strip()]

    matched = False
    for i, sig in enumerate(signals):
        if sig.signal_id == outcome.signal_id:
            signals[i] = sig.model_copy(
                update={
                    "status": SignalStatus.CLOSED,
                    "outcome": outcome.outcome,
                    "outcome_pnl_pct": outcome.pnl_pct,
                    "outcome_notes": outcome.notes,
                    "outcome_timestamp": outcome.closed_at,
                }
            )
            matched = True
            break

    if not matched:
        raise SignalNotFoundError(outcome.signal_id)

    serialized = "".join(sig.model_dump_json() + "\n" for sig in signals)
    atomic_write_text(JOURNAL_PATH, serialized)
