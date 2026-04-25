"""Tests for the analyst-side signal-dict validation helpers (STORY-009)."""

from __future__ import annotations

from typing import Any

from caimts.common.models import Signal
from caimts.mcp_servers.analyst.validation import (
    parse_signal_dict,
    validate_signal_dict,
)


def _valid_signal_dict() -> dict[str, Any]:
    """A minimal but complete Signal dict."""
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


# ---------- parse_signal_dict ----------------------------------------------


def test_parse_signal_dict_happy_returns_model() -> None:
    signal, errors = parse_signal_dict(_valid_signal_dict())
    assert errors == []
    assert isinstance(signal, Signal)
    assert signal.signal_id == "SIG-001"


def test_parse_signal_dict_missing_required_field() -> None:
    bad = _valid_signal_dict()
    del bad["signal_id"]
    signal, errors = parse_signal_dict(bad)
    assert signal is None
    assert any("signal_id" in str(e["loc"]) for e in errors)


def test_parse_signal_dict_strips_input_key_from_errors() -> None:
    """Pydantic's `errors()` includes the offending input value; we strip it."""
    bad = _valid_signal_dict()
    bad["confidence"] = "huge-payload-of-secret-data" * 1000  # would be 28 KB
    _, errors = parse_signal_dict(bad)
    assert errors  # at least one error
    for e in errors:
        assert "input" not in e
        # Only loc / msg / type are kept
        assert set(e.keys()) <= {"loc", "msg", "type"}


def test_parse_signal_dict_extra_field_rejected() -> None:
    """Signal has extra='forbid'; unknown keys must fail."""
    bad = _valid_signal_dict()
    bad["unknown_field"] = "nope"
    signal, errors = parse_signal_dict(bad)
    assert signal is None
    assert errors


def test_parse_signal_dict_invalid_enum_value() -> None:
    bad = _valid_signal_dict()
    bad["direction"] = "sideways"  # not a Direction enum value
    signal, errors = parse_signal_dict(bad)
    assert signal is None
    assert any("direction" in str(e["loc"]) for e in errors)


def test_parse_signal_dict_confidence_out_of_range() -> None:
    bad = _valid_signal_dict()
    bad["confidence"] = 1.5  # Field(ge=0.0, le=1.0)
    signal, errors = parse_signal_dict(bad)
    assert signal is None
    assert any("confidence" in str(e["loc"]) for e in errors)


def test_parse_signal_dict_non_dict_input_does_not_raise() -> None:
    """Passing a string / list / None must not raise — caller policy."""
    for bogus in ["string-not-dict", ["a", "list"], None, 42]:
        signal, errors = parse_signal_dict(bogus)
        assert signal is None
        assert errors  # some pydantic-shaped error


def test_parse_signal_dict_empty_dict_collects_all_missing_fields() -> None:
    signal, errors = parse_signal_dict({})
    assert signal is None
    # Several required fields missing — at least signal_id, timestamp, symbol, etc.
    error_locs = {str(e["loc"]) for e in errors}
    assert any("signal_id" in loc for loc in error_locs)
    assert len(errors) >= 5


# ---------- validate_signal_dict (boolean wrapper) -------------------------


def test_validate_signal_dict_happy_returns_true() -> None:
    ok, errors = validate_signal_dict(_valid_signal_dict())
    assert ok is True
    assert errors == []


def test_validate_signal_dict_invalid_returns_false_with_errors() -> None:
    bad = _valid_signal_dict()
    bad["confidence"] = "not-a-float"
    ok, errors = validate_signal_dict(bad)
    assert ok is False
    assert errors


def test_validate_signal_dict_shares_error_shape_with_parse() -> None:
    """Both helpers return the same `[{loc, msg, type}, ...]` shape."""
    bad = _valid_signal_dict()
    del bad["symbol"]
    _, parse_errors = parse_signal_dict(bad)
    _, validate_errors = validate_signal_dict(bad)
    assert parse_errors == validate_errors
