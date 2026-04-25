"""Read-side API for the signal journal (FR-011 / NFR-003).

JSONL-backed, line-oriented, viewer-agnostic. Three public surfaces:

- ``iter_signals()`` — lazy stream, raises on malformed lines.
- ``find_by_id(signal_id)`` — first-match lookup, ``None`` on miss.
- ``window(n_last, since, symbol)`` — filtered list view (AND semantics).

A malformed line raises ``JournalCorruptedError`` rather than being silently
skipped: the journal is the validation substrate (NFR-002), so silent data
loss would invalidate downstream win-rate stats. Loud failure forces the
operator to inspect + repair the JSONL by hand (it's plain text).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime

from pydantic import ValidationError

from caimts.common.models import Signal
from caimts.journal.writer import JOURNAL_PATH


class JournalCorruptedError(ValueError):
    """Raised by ``iter_signals`` when a journal line fails to parse as a Signal.

    ``line_number`` is 1-based. ``line_excerpt`` is bounded to 200 chars to
    avoid leaking large payloads into log streams.
    """

    def __init__(self, line_number: int, line_excerpt: str) -> None:
        excerpt = line_excerpt[:200]
        super().__init__(
            f"journal line {line_number} is not a valid Signal: {excerpt!r}"
        )
        self.line_number = line_number
        self.line_excerpt = excerpt


def iter_signals() -> Iterator[Signal]:
    """Yield every Signal in the journal, in journal-write order.

    Returns an empty iterator if the file is missing or empty. Skips
    whitespace-only lines. Raises ``JournalCorruptedError`` on malformed
    lines with the 1-based line number for fast manual lookup.
    """
    if not JOURNAL_PATH.exists():
        return
    with JOURNAL_PATH.open(encoding="utf-8") as fh:
        for line_number, raw in enumerate(fh, start=1):
            line = raw.rstrip("\n")
            if not line.strip():
                continue
            try:
                # TODO STORY-013-FOLLOWUP: handle schema_version mismatch when v2 lands.
                yield Signal.model_validate_json(line)
            except ValidationError as exc:
                raise JournalCorruptedError(line_number, line) from exc


def find_by_id(signal_id: str) -> Signal | None:
    """Return the first Signal matching ``signal_id``, else ``None``.

    Linear-scan over the journal. Acceptable at MVP scale (<10k signals).
    """
    for sig in iter_signals():
        if sig.signal_id == signal_id:
            return sig
    return None


def window(
    n_last: int | None = None,
    since: datetime | None = None,
    symbol: str | None = None,
) -> list[Signal]:
    """Return signals filtered by AND-composition of optional predicates.

    - ``since``: keep ``signal.timestamp >= since`` (caller aligns tz).
    - ``symbol``: case-sensitive exact match (project convention is uppercase).
    - ``n_last``: keep the last N signals **after** other filters apply,
      preserving journal-write order.

    All-``None`` returns the full journal in order. Empty/missing file
    returns ``[]``. Negative ``n_last`` raises ``ValueError`` to avoid
    Python's ``lst[-(-N):]`` foot-gun.
    """
    if n_last is not None and n_last < 0:
        raise ValueError(f"n_last must be non-negative, got {n_last}")

    selected = [
        sig
        for sig in iter_signals()
        if (since is None or sig.timestamp >= since)
        and (symbol is None or sig.symbol == symbol)
    ]
    if n_last is not None:
        selected = selected[-n_last:] if n_last > 0 else []
    return selected
