"""Round-trip + validation tests for caimts.common.models.

STORY-007 freezes the v1.0 JSON contract for Signal, Snapshot, AssetSnapshot,
SignalOutcome, and GateStatus. These tests confirm that fixture dicts survive a
full `dict → model → JSON string → dict → model` cycle with identical
`model_dump(mode="json")` output — the exact shape that lands on disk via
`atomic_write_json`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from caimts.common.models import (
    SCHEMA_VERSION,
    AssetSnapshot,
    Direction,
    ExecutionVenue,
    GateStatus,
    Signal,
    SignalOutcome,
    SignalOutcomeType,
    SignalStatus,
    Snapshot,
    SnapshotMode,
)

# ---------------------------------------------------------------------------
# Fixtures (plain functions, not pytest fixtures — keep call sites explicit)
# ---------------------------------------------------------------------------


def signal_fixture() -> dict[str, Any]:
    return {
        "signal_id": "sig-abc",
        "timestamp": "2026-04-23T10:00:00+00:00",
        "symbol": "BTC/USDT",
        "direction": "long",
        "execution_venue": "spot",
        "timeframe": "4h",
        "entry_zone": {"low": 64000.0, "high": 65000.0},
        "stop_loss": 62000.0,
        "take_profit_targets": [67000.0, 70000.0],
        "confidence": 0.75,
        "reasoning_by_source": {"ta": "trending up on 1d"},
        "synthesis": "multi-source bullish",
        "data_sources_used": ["ta"],
        "data_gaps": [],
    }


def snapshot_quick_fixture() -> dict[str, Any]:
    return {
        "scan_id": "scan-quick-01",
        "mode": "quick",
        "timestamp": "2026-04-23T09:00:00+00:00",
        "duration_seconds": 12.5,
        "watchlist": ["BTC/USDT", "ETH/USDT"],
        "watchlist_version": "v1-abc",
        "prescreen_scores": {"BTC/USDT": 0.8, "ETH/USDT": 0.6},
        "candidates": [],
        "per_asset": {
            "BTC/USDT": {
                "ta": {"rsi": 55.0, "trend": "up"},
                "onchain": None,
                "derivatives": None,
                "news_sentiment": None,
            },
        },
        "signals_generated": [],
        "run_metadata": {"python": "3.12.0"},
        "market_pulse_summary": "sideways with BTC firm",
    }


def snapshot_deep_fixture() -> dict[str, Any]:
    return {
        "scan_id": "scan-deep-01",
        "mode": "deep",
        "timestamp": "2026-04-23T09:00:00+00:00",
        "duration_seconds": 240.0,
        "watchlist": ["BTC/USDT"],
        "watchlist_version": "v1-abc",
        "prescreen_scores": {"BTC/USDT": 0.9},
        "candidates": ["BTC/USDT"],
        "per_asset": {
            "BTC/USDT": {
                "ta": {"rsi": 55.0, "ema50": 64000.0},
                "onchain": {"exchange_outflow_pct": 2.1},
                "derivatives": {"funding_rate_pct": 0.01},
                "news_sentiment": {"score": 0.3},
            },
        },
        "signals_generated": ["sig-abc"],
        "run_metadata": {"python": "3.12.0"},
        "market_pulse_summary": None,
    }


def signal_outcome_fixture() -> dict[str, Any]:
    return {
        "signal_id": "sig-abc",
        "outcome": "win",
        "pnl_pct": 4.5,
        "notes": "hit tp1 in 3 days",
        "closed_at": "2026-04-26T10:00:00+00:00",
    }


def gate_status_fixture() -> dict[str, Any]:
    return {
        "tier": "pilot-quarter",
        "window_trades": 40,
        "window_wins": 22,
        "win_rate": 0.55,
        "meets_threshold": True,
        "next_threshold": {"trades": 100, "win_rate": 0.55},
    }


def _roundtrip_equal(model: BaseModel) -> None:
    dumped = model.model_dump(mode="json")
    serialized = json.dumps(dumped, sort_keys=True)
    rebuilt = type(model)(**json.loads(serialized))
    assert rebuilt.model_dump(mode="json") == dumped


# ---------------------------------------------------------------------------
# Round-trip tests
# ---------------------------------------------------------------------------


def test_signal_roundtrip() -> None:
    m = Signal(**signal_fixture())
    assert m.schema_version == SCHEMA_VERSION
    _roundtrip_equal(m)


def test_snapshot_quick_roundtrip() -> None:
    m = Snapshot(**snapshot_quick_fixture())
    assert m.mode == SnapshotMode.QUICK.value
    assert m.signals_generated == []
    assert m.candidates == []
    assert m.market_pulse_summary == "sideways with BTC firm"
    panel = m.per_asset["BTC/USDT"]
    assert panel.onchain is None
    assert panel.derivatives is None
    assert panel.news_sentiment is None
    _roundtrip_equal(m)


def test_snapshot_deep_roundtrip() -> None:
    m = Snapshot(**snapshot_deep_fixture())
    assert m.mode == SnapshotMode.DEEP.value
    assert m.market_pulse_summary is None
    panel = m.per_asset["BTC/USDT"]
    assert panel.onchain is not None
    assert panel.derivatives is not None
    assert panel.news_sentiment is not None
    _roundtrip_equal(m)


def test_asset_snapshot_defaults_to_nullable_panels() -> None:
    m = AssetSnapshot(ta={"rsi": 50.0})
    assert m.onchain is None
    assert m.derivatives is None
    assert m.news_sentiment is None
    _roundtrip_equal(m)


def test_signal_outcome_roundtrip() -> None:
    m = SignalOutcome(**signal_outcome_fixture())
    assert m.outcome == SignalOutcomeType.WIN.value
    _roundtrip_equal(m)


def test_gate_status_roundtrip() -> None:
    m = GateStatus(**gate_status_fixture())
    assert m.tier == "pilot-quarter"
    assert m.next_threshold == {"trades": 100, "win_rate": 0.55}
    _roundtrip_equal(m)


def test_gate_status_graduated_has_no_next_threshold() -> None:
    m = GateStatus(
        tier="graduated",
        window_trades=120,
        window_wins=70,
        win_rate=0.58,
        meets_threshold=True,
        next_threshold=None,
    )
    assert m.tier == "graduated"
    assert m.next_threshold is None
    _roundtrip_equal(m)


# ---------------------------------------------------------------------------
# extra="forbid" enforcement
# ---------------------------------------------------------------------------

_EXTRA_CASES: list[tuple[str, type[BaseModel], Callable[[], dict[str, Any]]]] = [
    ("Signal", Signal, signal_fixture),
    ("Snapshot-quick", Snapshot, snapshot_quick_fixture),
    ("Snapshot-deep", Snapshot, snapshot_deep_fixture),
    ("SignalOutcome", SignalOutcome, signal_outcome_fixture),
    ("GateStatus", GateStatus, gate_status_fixture),
]


@pytest.mark.parametrize(("name", "model_cls", "fixture_fn"), _EXTRA_CASES)
def test_extra_field_forbidden(
    name: str,
    model_cls: type[BaseModel],
    fixture_fn: Callable[[], dict[str, Any]],
) -> None:
    fixture = fixture_fn()
    fixture["unexpected_field"] = "nope"
    with pytest.raises(ValidationError):
        model_cls(**fixture)


def test_asset_snapshot_extra_forbidden() -> None:
    with pytest.raises(ValidationError):
        AssetSnapshot(ta={}, surprise="nope")  # type: ignore[call-arg]


def test_entry_zone_extra_forbidden() -> None:
    fixture = signal_fixture()
    fixture["entry_zone"] = {"low": 1.0, "high": 2.0, "midpoint": 1.5}
    with pytest.raises(ValidationError):
        Signal(**fixture)


# ---------------------------------------------------------------------------
# Bounds + enum validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [-0.01, 1.01, 2.0, -1.0])
def test_signal_confidence_rejects_out_of_bounds(bad: float) -> None:
    fixture = signal_fixture()
    fixture["confidence"] = bad
    with pytest.raises(ValidationError):
        Signal(**fixture)


@pytest.mark.parametrize("good", [0.0, 0.5, 1.0])
def test_signal_confidence_accepts_boundaries(good: float) -> None:
    fixture = signal_fixture()
    fixture["confidence"] = good
    Signal(**fixture)


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_gate_status_win_rate_rejects_out_of_bounds(bad: float) -> None:
    fixture = gate_status_fixture()
    fixture["win_rate"] = bad
    with pytest.raises(ValidationError):
        GateStatus(**fixture)


def test_signal_direction_rejects_unknown_value() -> None:
    fixture = signal_fixture()
    fixture["direction"] = "sideways"
    with pytest.raises(ValidationError):
        Signal(**fixture)


def test_signal_execution_venue_rejects_unknown_value() -> None:
    fixture = signal_fixture()
    fixture["execution_venue"] = "margin"
    with pytest.raises(ValidationError):
        Signal(**fixture)


def test_snapshot_mode_rejects_unknown_value() -> None:
    fixture = snapshot_quick_fixture()
    fixture["mode"] = "medium"
    with pytest.raises(ValidationError):
        Snapshot(**fixture)


def test_signal_outcome_rejects_unknown_value() -> None:
    fixture = signal_outcome_fixture()
    fixture["outcome"] = "partial"
    with pytest.raises(ValidationError):
        SignalOutcome(**fixture)


def test_gate_status_tier_rejects_unknown_literal() -> None:
    fixture = gate_status_fixture()
    fixture["tier"] = "beta-test"
    with pytest.raises(ValidationError):
        GateStatus(**fixture)


@pytest.mark.parametrize("tier", ["pilot-quarter", "pilot-full", "graduated"])
def test_gate_status_accepts_all_defined_tiers(tier: str) -> None:
    fixture = gate_status_fixture()
    fixture["tier"] = tier
    if tier == "graduated":
        fixture["next_threshold"] = None
    GateStatus(**fixture)


# ---------------------------------------------------------------------------
# Schema-version & enum-serialization sanity
# ---------------------------------------------------------------------------


def test_schema_version_constant_is_v1_0() -> None:
    assert SCHEMA_VERSION == "1.0"
    assert Signal(**signal_fixture()).schema_version == "1.0"
    assert Snapshot(**snapshot_quick_fixture()).schema_version == "1.0"


def test_short_futures_required_direction_serializes_as_strings() -> None:
    fixture = signal_fixture()
    fixture["direction"] = Direction.SHORT.value
    fixture["execution_venue"] = ExecutionVenue.FUTURES_REQUIRED.value
    m = Signal(**fixture)
    dumped = m.model_dump(mode="json")
    assert dumped["direction"] == "short"
    assert dumped["execution_venue"] == "futures-required"


def test_signal_status_defaults_to_open() -> None:
    m = Signal(**signal_fixture())
    assert m.status == SignalStatus.OPEN.value
    assert m.outcome is None
    assert m.outcome_pnl_pct is None
    assert m.outcome_notes is None
    assert m.outcome_timestamp is None
