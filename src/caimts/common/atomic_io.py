"""Atomic file-write helpers (NFR-002).

Writes go to a sibling `.tmp` file, are fsync'd, and then atomically renamed
into place via `os.replace`. A crash mid-write leaves the target file
untouched (or absent) — never partially written.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if tmp.exists():
            with contextlib.suppress(OSError):
                tmp.unlink()
        raise


def atomic_write_text(path: Path | str, text: str, encoding: str = "utf-8") -> None:
    """Atomically write text to `path`, ensuring parent dirs exist."""
    _atomic_write_bytes(Path(path), text.encode(encoding))


def atomic_write_json(
    path: Path | str,
    data: Any,
    *,
    indent: int | None = 2,
    sort_keys: bool = False,
    ensure_ascii: bool = False,
    default: Any = None,
) -> None:
    """Atomically write `data` as JSON to `path`."""
    payload = json.dumps(
        data,
        indent=indent,
        sort_keys=sort_keys,
        ensure_ascii=ensure_ascii,
        default=default,
    )
    _atomic_write_bytes(Path(path), payload.encode("utf-8"))
