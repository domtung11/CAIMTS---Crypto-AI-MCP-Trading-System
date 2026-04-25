"""Tests for caimts.common.progress (STORY-012).

Format-stability + stream-targeting + edge-case tests pinning the public
contract of ``emit(phase, detail)``. The 5 existing MCP-server callers
depend on this contract; failures here block them from regressing.
"""

from __future__ import annotations

import pytest

from caimts.common.progress import emit


def test_emit_writes_to_stderr_only(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "get_ohlcv BTC/USDT")
    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == "[CAIMTS ta] get_ohlcv BTC/USDT\n"


def test_emit_format_pinning_server_phase(capfd: pytest.CaptureFixture[str]) -> None:
    emit("derivs", "get_funding_rate ETH/USDT history_limit=30")
    assert capfd.readouterr().err == "[CAIMTS derivs] get_funding_rate ETH/USDT history_limit=30\n"


def test_emit_format_pinning_skill_step_phase(capfd: pytest.CaptureFixture[str]) -> None:
    emit("analyze/3-of-5", "Fetching on-chain for ETH/USDT")
    assert capfd.readouterr().err == "[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT\n"


def test_emit_format_pinning_skill_marker_phase(capfd: pytest.CaptureFixture[str]) -> None:
    emit("caimts-quick:prescreen", "ranking 30 symbols")
    assert capfd.readouterr().err == "[CAIMTS caimts-quick:prescreen] ranking 30 symbols\n"


def test_emit_empty_phase_allowed(capfd: pytest.CaptureFixture[str]) -> None:
    emit("", "detail only")
    assert capfd.readouterr().err == "[CAIMTS ] detail only\n"


def test_emit_empty_detail_allowed(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "")
    assert capfd.readouterr().err == "[CAIMTS ta] \n"


def test_emit_both_empty_allowed(capfd: pytest.CaptureFixture[str]) -> None:
    emit("", "")
    assert capfd.readouterr().err == "[CAIMTS ] \n"


def test_emit_unicode_passthrough(capfd: pytest.CaptureFixture[str]) -> None:
    emit("análisis", "✓ done — 12 candidates")
    assert capfd.readouterr().err == "[CAIMTS análisis] ✓ done — 12 candidates\n"


def test_emit_preserves_newlines_in_detail(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "line1\nline2")
    assert capfd.readouterr().err == "[CAIMTS ta] line1\nline2\n"


def test_emit_special_chars_passthrough(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "{key: [a, b]}")
    assert capfd.readouterr().err == "[CAIMTS ta] {key: [a, b]}\n"


def test_emit_brackets_in_phase_passthrough(capfd: pytest.CaptureFixture[str]) -> None:
    emit("analyze[v2]", "running")
    assert capfd.readouterr().err == "[CAIMTS analyze[v2]] running\n"


def test_emit_multiple_calls_each_produce_one_line(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "first")
    emit("derivs", "second")
    emit("onchain", "third")
    assert capfd.readouterr().err == (
        "[CAIMTS ta] first\n"
        "[CAIMTS derivs] second\n"
        "[CAIMTS onchain] third\n"
    )


def test_emit_returns_none(capfd: pytest.CaptureFixture[str]) -> None:
    assert emit("ta", "side-effect only") is None
    capfd.readouterr()  # drain to keep the test isolated


def test_emit_flushes_immediately(capfd: pytest.CaptureFixture[str]) -> None:
    """``flush=True`` means the line is visible before the next call returns —
    ``capfd.readouterr()`` after a single ``emit()`` must already see it,
    with no second emit needed to push the buffer."""
    emit("ta", "must be visible without trailing flush")
    captured = capfd.readouterr()
    assert "must be visible without trailing flush" in captured.err
