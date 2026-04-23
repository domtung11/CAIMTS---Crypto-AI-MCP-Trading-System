"""Tests for caimts.common.atomic_io."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from caimts.common.atomic_io import atomic_write_json, atomic_write_text


def test_atomic_write_json_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    data = {"symbol": "BTC/USDT", "score": 0.73, "tags": ["a", "b"]}
    atomic_write_json(target, data)
    assert json.loads(target.read_text(encoding="utf-8")) == data


def test_atomic_write_text_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "out.txt"
    atomic_write_text(target, "hello\n")
    assert target.read_text(encoding="utf-8") == "hello\n"


def test_parent_dir_auto_created(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deeper" / "out.json"
    atomic_write_json(target, {"ok": True})
    assert target.exists()


def test_utf8_non_ascii_preserved(tmp_path: Path) -> None:
    target = tmp_path / "unicode.json"
    data = {"pair": "BTC/USDT", "note": "café — naïve résumé ✓"}
    atomic_write_json(target, data)
    assert json.loads(target.read_text(encoding="utf-8")) == data


def test_partial_write_failure_leaves_target_absent(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    tmp = target.with_name(target.name + ".tmp")

    # Force os.replace to fail after the temp file is written and synced.
    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError),
    ):
        atomic_write_json(target, {"x": 1})

    assert not target.exists()
    assert not tmp.exists()


def test_partial_write_failure_preserves_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    atomic_write_json(target, {"v": 1})

    with (
        patch("caimts.common.atomic_io.os.replace", side_effect=OSError("boom")),
        pytest.raises(OSError),
    ):
        atomic_write_json(target, {"v": 2})

    # Original file untouched — atomic semantics preserve it.
    assert json.loads(target.read_text(encoding="utf-8")) == {"v": 1}
