"""Tests for caimts.common.config.load_analyst_config (STORY-008)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from caimts.common.config import AnalystConfig, load_analyst_config

_VALID_YAML = """
version: "1.0"
prescreen:
  top_n: 12
  weights:
    momentum: 0.30
    volume_spike: 0.25
    funding_anomaly: 0.20
    pct_change_24h: 0.25
  thresholds:
    volume_spike_cap: 3.0
    funding_zscore_cap: 3.0
    pct_change_24h_cap: 10.0
  timeframes:
    momentum_rsi: ["4h", "1d"]
    volume_history_days: 30
    funding_history_samples: 30
"""


def _write(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "analyst.yaml"
    p.write_text(body, encoding="utf-8")
    return p


def test_loads_valid_config(tmp_path: Path) -> None:
    p = _write(tmp_path, _VALID_YAML)
    cfg = load_analyst_config(p)

    assert isinstance(cfg, AnalystConfig)
    assert cfg.prescreen.top_n == 12
    assert cfg.prescreen.weights.momentum == pytest.approx(0.30)
    assert cfg.prescreen.weights.volume_spike == pytest.approx(0.25)
    assert cfg.prescreen.weights.funding_anomaly == pytest.approx(0.20)
    assert cfg.prescreen.weights.pct_change_24h == pytest.approx(0.25)
    assert cfg.prescreen.thresholds.volume_spike_cap == pytest.approx(3.0)
    assert cfg.prescreen.thresholds.funding_zscore_cap == pytest.approx(3.0)
    assert cfg.prescreen.thresholds.pct_change_24h_cap == pytest.approx(10.0)
    assert cfg.prescreen.timeframes.momentum_rsi == ["4h", "1d"]
    assert cfg.prescreen.timeframes.volume_history_days == 30
    assert cfg.prescreen.timeframes.funding_history_samples == 30


def test_committed_default_config_loads() -> None:
    """`config/analyst.yaml` in the repo root must always load cleanly."""
    cfg = load_analyst_config()
    assert cfg.prescreen.top_n == 12
    assert cfg.prescreen.timeframes.momentum_rsi == ["4h", "1d"]


def test_missing_file_raises_filenotfounderror(tmp_path: Path) -> None:
    p = tmp_path / "does-not-exist.yaml"
    with pytest.raises(FileNotFoundError, match="analyst config not found"):
        load_analyst_config(p)


def test_yaml_not_mapping_raises(tmp_path: Path) -> None:
    p = _write(tmp_path, "- a\n- b\n")
    with pytest.raises(ValueError, match="YAML mapping"):
        load_analyst_config(p)


def test_missing_prescreen_key_raises(tmp_path: Path) -> None:
    p = _write(tmp_path, 'version: "1.0"\n')
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_unknown_top_level_key_rejected(tmp_path: Path) -> None:
    p = _write(tmp_path, _VALID_YAML + "\nnonsense: true\n")
    with pytest.raises(ValidationError, match="extra_forbidden|Extra inputs"):
        load_analyst_config(p)


def test_weights_not_summing_to_one_raises(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("momentum: 0.30", "momentum: 0.40")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError, match="must sum to 1.0"):
        load_analyst_config(p)


def test_weight_sum_within_tolerance_passes(tmp_path: Path) -> None:
    """Sum of 1.009 is within ± 0.01 tolerance."""
    body = _VALID_YAML.replace("pct_change_24h: 0.25", "pct_change_24h: 0.259")
    p = _write(tmp_path, body)
    cfg = load_analyst_config(p)
    assert cfg.prescreen.weights.pct_change_24h == pytest.approx(0.259)


def test_weight_sum_outside_tolerance_raises(tmp_path: Path) -> None:
    """Sum of 1.02 is outside ± 0.01 tolerance."""
    body = _VALID_YAML.replace("pct_change_24h: 0.25", "pct_change_24h: 0.27")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError, match="must sum to 1.0"):
        load_analyst_config(p)


def test_negative_weight_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("momentum: 0.30", "momentum: -0.30")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_top_n_zero_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("top_n: 12", "top_n: 0")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_top_n_negative_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("top_n: 12", "top_n: -5")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_negative_threshold_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("funding_zscore_cap: 3.0", "funding_zscore_cap: -1.0")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_volume_spike_cap_at_one_rejected(tmp_path: Path) -> None:
    """Cap must be > 1.0 so the (ratio - 1) / (cap - 1) mapping is defined."""
    body = _VALID_YAML.replace("volume_spike_cap: 3.0", "volume_spike_cap: 1.0")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_unsupported_rsi_timeframe_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace(
        'momentum_rsi: ["4h", "1d"]', 'momentum_rsi: ["5m", "1d"]'
    )
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError, match="unsupported timeframes"):
        load_analyst_config(p)


def test_empty_momentum_rsi_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace('momentum_rsi: ["4h", "1d"]', "momentum_rsi: []")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError, match="cannot be empty"):
        load_analyst_config(p)


def test_volume_history_days_below_minimum_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace("volume_history_days: 30", "volume_history_days: 10")
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_funding_history_samples_below_minimum_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace(
        "funding_history_samples: 30", "funding_history_samples: 1"
    )
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError):
        load_analyst_config(p)


def test_unknown_nested_key_rejected(tmp_path: Path) -> None:
    body = _VALID_YAML.replace(
        "top_n: 12", "top_n: 12\n  unknown_knob: 42"
    )
    p = _write(tmp_path, body)
    with pytest.raises(ValidationError, match="extra_forbidden|Extra inputs"):
        load_analyst_config(p)
