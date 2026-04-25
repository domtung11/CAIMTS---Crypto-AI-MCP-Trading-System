"""Tool-level tests for the Analyst MCP server (STORY-009).

Installs fakes for the four downstream surfaces — pre-screen rank,
journal writer, snapshots writer, watchlist loader — so every code
path is exercised through the ``@mcp.tool()`` functions themselves.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from caimts.common.config import WatchlistConfig
from caimts.common.models import Signal, Snapshot, SnapshotMode
from caimts.mcp_servers.analyst import server as analyst_server
from caimts.mcp_servers.analyst.prescreen import (
    PrescreenCandidate,
    PrescreenResult,
)

# ---------- helpers --------------------------------------------------------


def _valid_signal_dict() -> dict[str, Any]:
    return {
        "signal_id": "SIG-001",
        "timestamp": "2026-04-25T12:00:00+00:00",
        "symbol": "BTC/USDT",
        "direction": "long",
        "execution_venue": "spot",
        "timeframe": "4h",
        "entry_zone": {"low": 60000.0, "high": 62000.0},
        "stop_loss": 58000.0,
        "take_profit_targets": [65000.0, 70000.0],
        "confidence": 0.7,
        "reasoning_by_source": {"ta": "RSI 35"},
        "synthesis": "bullish reversal",
        "data_sources_used": ["ta"],
    }


def _valid_snapshot_dict() -> dict[str, Any]:
    return {
        "scan_id": "a3b1c2d4-1111-2222-3333-444455556666",
        "mode": "deep",
        "timestamp": "2026-04-25T12:00:00+00:00",
        "duration_seconds": 12.5,
        "watchlist": ["BTC/USDT"],
        "watchlist_version": "abc123",
        "prescreen_scores": {"BTC/USDT": 0.75},
    }


class _AppendCalls:
    """Records calls to journal_writer.append_signal."""

    def __init__(self) -> None:
        self.signals: list[Signal] = []

    def __call__(self, signal: Signal) -> None:
        self.signals.append(signal)


class _SnapshotWrites:
    """Records calls to snapshots_writer.write; returns a fake path."""

    def __init__(self, path: Path | None = None) -> None:
        self.calls: list[Snapshot] = []
        self.path = path or Path("docs/snapshots/2026-04-25T12-00-00-deep-a3b1c2d4.json")

    def __call__(self, snapshot: Snapshot) -> Path:
        self.calls.append(snapshot)
        return self.path


# ---------- fixtures -------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_singletons(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset the lazy module singletons between tests."""
    monkeypatch.setattr(analyst_server, "_analyst_config", None)
    monkeypatch.setattr(analyst_server, "_fetcher", None)


@pytest.fixture
def fake_append(monkeypatch: pytest.MonkeyPatch) -> _AppendCalls:
    fake = _AppendCalls()
    monkeypatch.setattr(analyst_server.journal_writer, "append_signal", fake)
    return fake


@pytest.fixture
def fake_snapshot_write(monkeypatch: pytest.MonkeyPatch) -> _SnapshotWrites:
    fake = _SnapshotWrites()
    monkeypatch.setattr(analyst_server.snapshots_writer, "write", fake)
    return fake


# ---------- validate_signal -----------------------------------------------


def test_validate_signal_happy() -> None:
    out = analyst_server.validate_signal(_valid_signal_dict())
    assert out == {"status": "ok", "data": {"ok": True}}


def test_validate_signal_missing_required_field() -> None:
    bad = _valid_signal_dict()
    del bad["signal_id"]
    out = analyst_server.validate_signal(bad)
    assert out["status"] == "ok"
    assert out["data"]["ok"] is False
    assert any("signal_id" in str(e["loc"]) for e in out["data"]["errors"])


def test_validate_signal_extra_field_rejected() -> None:
    bad = _valid_signal_dict()
    bad["unknown_field"] = "nope"
    out = analyst_server.validate_signal(bad)
    assert out["status"] == "ok"
    assert out["data"]["ok"] is False


def test_validate_signal_invalid_enum() -> None:
    bad = _valid_signal_dict()
    bad["direction"] = "sideways"
    out = analyst_server.validate_signal(bad)
    assert out["data"]["ok"] is False


# ---------- write_signal ---------------------------------------------------


def test_write_signal_happy_appends_and_returns_signal_id(
    fake_append: _AppendCalls,
) -> None:
    out = analyst_server.write_signal(_valid_signal_dict())
    assert out == {"status": "ok", "data": {"signal_id": "SIG-001"}}
    assert len(fake_append.signals) == 1
    assert fake_append.signals[0].signal_id == "SIG-001"


def test_write_signal_validation_fail_does_not_call_writer(
    fake_append: _AppendCalls,
) -> None:
    bad = _valid_signal_dict()
    del bad["signal_id"]
    out = analyst_server.write_signal(bad)
    assert out["status"] == "error"
    assert out["reason"] == "validation_failed"
    assert "errors" in out and out["errors"]
    # Critical: writer was NOT called — no silent drop, no partial state
    assert fake_append.signals == []


def test_write_signal_writer_oserror_returns_error_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_append(_signal: Signal) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(analyst_server.journal_writer, "append_signal", raising_append)
    out = analyst_server.write_signal(_valid_signal_dict())
    assert out == {"status": "error", "reason": "OSError"}


def test_write_signal_extra_field_does_not_call_writer(
    fake_append: _AppendCalls,
) -> None:
    bad = _valid_signal_dict()
    bad["unknown_field"] = "nope"
    out = analyst_server.write_signal(bad)
    assert out["status"] == "error"
    assert fake_append.signals == []


# ---------- write_snapshot -------------------------------------------------


def test_write_snapshot_happy_writes_and_returns_path(
    fake_snapshot_write: _SnapshotWrites,
) -> None:
    out = analyst_server.write_snapshot(_valid_snapshot_dict())
    assert out["status"] == "ok"
    assert out["data"]["path"].endswith("2026-04-25T12-00-00-deep-a3b1c2d4.json")
    assert len(fake_snapshot_write.calls) == 1
    assert fake_snapshot_write.calls[0].mode == SnapshotMode.DEEP.value


def test_write_snapshot_validation_fail_does_not_call_writer(
    fake_snapshot_write: _SnapshotWrites,
) -> None:
    bad = _valid_snapshot_dict()
    bad["mode"] = "invalid-mode"
    out = analyst_server.write_snapshot(bad)
    assert out["status"] == "error"
    assert out["reason"] == "validation_failed"
    assert fake_snapshot_write.calls == []


def test_write_snapshot_writer_oserror_returns_error_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_write(_snapshot: Snapshot) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(analyst_server.snapshots_writer, "write", raising_write)
    out = analyst_server.write_snapshot(_valid_snapshot_dict())
    assert out == {"status": "error", "reason": "OSError"}


def test_write_snapshot_extra_field_rejected(
    fake_snapshot_write: _SnapshotWrites,
) -> None:
    bad = _valid_snapshot_dict()
    bad["surprise"] = "field"
    out = analyst_server.write_snapshot(bad)
    assert out["status"] == "error"
    assert fake_snapshot_write.calls == []


# ---------- get_watchlist --------------------------------------------------


def test_get_watchlist_happy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_path = tmp_path / "watchlist.yaml"
    fake_path.write_text("symbols: [BTC/USDT]\n", encoding="utf-8")

    def fake_loader(*_args: Any, **_kwargs: Any) -> WatchlistConfig:
        return WatchlistConfig(symbols=["BTC/USDT", "ETH/USDT"], version="abc123")

    monkeypatch.setattr(analyst_server, "load_watchlist", fake_loader)
    monkeypatch.setattr(analyst_server, "DEFAULT_WATCHLIST_PATH", fake_path)

    out = analyst_server.get_watchlist()
    assert out["status"] == "ok"
    assert out["data"]["symbols"] == ["BTC/USDT", "ETH/USDT"]
    assert out["data"]["version"] == "abc123"
    # ISO-8601 with timezone marker
    assert "T" in out["data"]["updated_at"]
    # Round-trips back to a datetime
    parsed = datetime.fromisoformat(out["data"]["updated_at"])
    assert parsed.tzinfo is not None  # aware (UTC)


def test_get_watchlist_missing_file_returns_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_loader(*_args: Any, **_kwargs: Any) -> WatchlistConfig:
        raise FileNotFoundError("no config")

    monkeypatch.setattr(analyst_server, "load_watchlist", raising_loader)
    out = analyst_server.get_watchlist()
    assert out == {"status": "error", "reason": "watchlist_config_missing"}


def test_get_watchlist_unexpected_error_returns_class_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_loader(*_args: Any, **_kwargs: Any) -> WatchlistConfig:
        raise ValueError("malformed yaml")

    monkeypatch.setattr(analyst_server, "load_watchlist", raising_loader)
    out = analyst_server.get_watchlist()
    assert out == {"status": "error", "reason": "ValueError"}


# ---------- prescreen_rank ------------------------------------------------


def test_prescreen_rank_explicit_args(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_rank(
        watchlist: list[str], top_n: int | None = None, **_kwargs: Any
    ) -> PrescreenResult:
        captured["watchlist"] = watchlist
        captured["top_n"] = top_n
        return PrescreenResult(
            scores={"BTC/USDT": 0.75, "ETH/USDT": 0.42},
            candidates=[
                PrescreenCandidate(symbol="BTC/USDT", score=0.75, reason="mom=0.4 ..."),
            ],
        )

    monkeypatch.setattr(analyst_server, "rank", fake_rank)
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())

    out = analyst_server.prescreen_rank(watchlist=["BTC/USDT", "ETH/USDT"], top_n=1)
    assert out["status"] == "ok"
    assert out["data"]["candidates"] == [
        {"symbol": "BTC/USDT", "score": 0.75, "reason": "mom=0.4 ..."}
    ]
    assert out["data"]["scores"] == {"BTC/USDT": 0.75, "ETH/USDT": 0.42}
    assert captured["watchlist"] == ["BTC/USDT", "ETH/USDT"]
    assert captured["top_n"] == 1


def test_prescreen_rank_loads_watchlist_when_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When `watchlist` is None, the tool must load it from config."""
    load_calls: list[Any] = []

    def fake_load_watchlist() -> WatchlistConfig:
        load_calls.append(())
        return WatchlistConfig(symbols=["AUTO/USDT"], version="auto")

    captured: dict[str, Any] = {}

    def fake_rank(
        watchlist: list[str], top_n: int | None = None, **_kwargs: Any
    ) -> PrescreenResult:
        captured["watchlist"] = watchlist
        return PrescreenResult(scores={}, candidates=[])

    monkeypatch.setattr(analyst_server, "load_watchlist", fake_load_watchlist)
    monkeypatch.setattr(analyst_server, "rank", fake_rank)
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())

    out = analyst_server.prescreen_rank()
    assert out["status"] == "ok"
    assert load_calls == [()]
    assert captured["watchlist"] == ["AUTO/USDT"]


def test_prescreen_rank_negative_top_n_returns_value_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_rank(*_args: Any, **_kwargs: Any) -> PrescreenResult:
        raise ValueError("top_n must be >= 0, got -1")

    monkeypatch.setattr(analyst_server, "rank", raising_rank)
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())

    out = analyst_server.prescreen_rank(watchlist=["BTC/USDT"], top_n=-1)
    assert out["status"] == "error"
    assert out["reason"].startswith("value_error:")
    assert "top_n must be >= 0" in out["reason"]


def test_prescreen_rank_unexpected_error_returns_class_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raising_rank(*_args: Any, **_kwargs: Any) -> PrescreenResult:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(analyst_server, "rank", raising_rank)
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())

    out = analyst_server.prescreen_rank(watchlist=["BTC/USDT"])
    assert out == {"status": "error", "reason": "RuntimeError"}


def test_prescreen_rank_empty_watchlist_returns_empty_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_rank(*_args: Any, **_kwargs: Any) -> PrescreenResult:
        return PrescreenResult(scores={}, candidates=[])

    monkeypatch.setattr(analyst_server, "rank", fake_rank)
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())

    out = analyst_server.prescreen_rank(watchlist=[])
    assert out == {"status": "ok", "data": {"candidates": [], "scores": {}}}


# ---------- progress emission --------------------------------------------


def test_each_tool_emits_one_progress_line_to_stderr(
    capfd: pytest.CaptureFixture[str],
    fake_append: _AppendCalls,
    fake_snapshot_write: _SnapshotWrites,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every tool emits ``[CAIMTS analyst] <tool> ...`` to stderr per STORY-012."""
    # Stub prescreen + watchlist so the tools complete.
    monkeypatch.setattr(
        analyst_server,
        "rank",
        lambda *_a, **_kw: PrescreenResult(scores={}, candidates=[]),
    )
    monkeypatch.setattr(analyst_server, "_get_analyst_config", lambda: object())
    monkeypatch.setattr(analyst_server, "_get_fetcher", lambda: object())
    monkeypatch.setattr(
        analyst_server,
        "load_watchlist",
        lambda *_a, **_kw: WatchlistConfig(symbols=["BTC/USDT"], version="v1"),
    )

    analyst_server.validate_signal(_valid_signal_dict())
    analyst_server.write_signal(_valid_signal_dict())
    analyst_server.write_snapshot(_valid_snapshot_dict())
    analyst_server.prescreen_rank(watchlist=["BTC/USDT"])

    # get_watchlist needs DEFAULT_WATCHLIST_PATH to point at a real file
    # for stat() to succeed; pre-built tmp file via a separate fixture would
    # make the test heavier — skip this one tool here, covered above.

    _out, err = capfd.readouterr()
    assert "[CAIMTS analyst] validate_signal" in err
    assert "[CAIMTS analyst] write_signal" in err
    assert "[CAIMTS analyst] write_snapshot" in err
    assert "[CAIMTS analyst] prescreen_rank" in err


def test_get_watchlist_emits_progress(
    capfd: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_path = tmp_path / "watchlist.yaml"
    fake_path.write_text("symbols: [BTC/USDT]\n", encoding="utf-8")
    monkeypatch.setattr(
        analyst_server,
        "load_watchlist",
        lambda *_a, **_kw: WatchlistConfig(symbols=["BTC/USDT"], version="v1"),
    )
    monkeypatch.setattr(analyst_server, "DEFAULT_WATCHLIST_PATH", fake_path)
    analyst_server.get_watchlist()
    _out, err = capfd.readouterr()
    assert "[CAIMTS analyst] get_watchlist" in err


# ---------- envelope shape consistency ------------------------------------


def test_error_envelope_includes_errors_for_validation_failures(
    fake_append: _AppendCalls,
) -> None:
    """`validation_failed` envelopes carry the structured `errors` list."""
    bad = _valid_signal_dict()
    del bad["signal_id"]
    out = analyst_server.write_signal(bad)
    assert out["reason"] == "validation_failed"
    assert "errors" in out
    assert all(set(e.keys()) <= {"loc", "msg", "type"} for e in out["errors"])


def test_error_envelope_omits_errors_for_runtime_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-validation errors carry ``reason`` only — no ``errors`` list."""

    def raising_append(_signal: Signal) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(analyst_server.journal_writer, "append_signal", raising_append)
    out = analyst_server.write_signal(_valid_signal_dict())
    assert out == {"status": "error", "reason": "OSError"}
    assert "errors" not in out


# ---------- lazy-singleton behavior ---------------------------------------


def test_get_analyst_config_caches_load(monkeypatch: pytest.MonkeyPatch) -> None:
    load_count = 0

    def fake_load() -> Any:
        nonlocal load_count
        load_count += 1
        return object()

    monkeypatch.setattr(analyst_server, "load_analyst_config", fake_load)
    cfg1 = analyst_server._get_analyst_config()
    cfg2 = analyst_server._get_analyst_config()
    assert cfg1 is cfg2
    assert load_count == 1


def test_get_fetcher_caches_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    construction_count = 0

    class _StubFetcher:
        def __init__(self) -> None:
            nonlocal construction_count
            construction_count += 1

    monkeypatch.setattr(analyst_server, "DefaultPrescreenFetcher", _StubFetcher)
    f1 = analyst_server._get_fetcher()
    f2 = analyst_server._get_fetcher()
    assert f1 is f2
    assert construction_count == 1
