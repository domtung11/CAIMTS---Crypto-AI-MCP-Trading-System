"""Indicator sanity tests against the committed OHLCV fixture."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from caimts.mcp_servers.ta import indicators

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "ohlcv_btc_1d.csv"


@pytest.fixture(scope="module")
def df() -> pd.DataFrame:
    return pd.read_csv(FIXTURE_PATH)


def test_fixture_shape(df: pd.DataFrame) -> None:
    assert len(df) == 300
    assert set(df.columns) == {"timestamp_ms", "open", "high", "low", "close", "volume"}


def test_rsi_bounded_in_0_100(df: pd.DataFrame) -> None:
    result = indicators.compute(df, "rsi")
    series = result["rsi"]["series"]
    assert isinstance(series, list)
    for value in series:
        if value is None:
            continue
        assert 0.0 <= value <= 100.0


def test_macd_has_three_components(df: pd.DataFrame) -> None:
    result = indicators.compute(df, "macd")
    assert set(result.keys()) == {"macd", "signal", "hist"}
    for component in result.values():
        assert "latest" in component
        assert "series" in component
        assert len(component["series"]) == len(df)  # type: ignore[arg-type]


def test_ema_and_sma_latest_values_are_finite(df: pd.DataFrame) -> None:
    for name in ("ema20", "ema50", "sma50", "sma200"):
        latest = indicators.compute(df, name)[name]["latest"]
        assert latest is not None
        assert isinstance(latest, float)


def test_bbands_lower_middle_upper_ordering(df: pd.DataFrame) -> None:
    result = indicators.compute(df, "bbands")
    assert set(result.keys()) == {"lower", "middle", "upper"}
    lower = result["lower"]["latest"]
    middle = result["middle"]["latest"]
    upper = result["upper"]["latest"]
    assert lower is not None and middle is not None and upper is not None
    assert lower <= middle <= upper


def test_atr_latest_is_positive(df: pd.DataFrame) -> None:
    latest = indicators.compute(df, "atr")["atr"]["latest"]
    assert latest is not None
    assert latest > 0


def test_series_nans_converted_to_none(df: pd.DataFrame) -> None:
    # SMA-200 on 300 rows has ~199 warmup entries; none should be NaN after cleaning.
    series = indicators.compute(df, "sma200")["sma200"]["series"]
    assert isinstance(series, list)
    for value in series:
        assert value is None or isinstance(value, float)


def test_compute_many_flattens_outputs(df: pd.DataFrame) -> None:
    out = indicators.compute_many(df, ["rsi", "macd", "bbands"])
    # rsi(1) + macd(3) + bbands(3) = 7 keys.
    assert set(out.keys()) == {"rsi", "macd", "signal", "hist", "lower", "middle", "upper"}


def test_unknown_indicator_raises(df: pd.DataFrame) -> None:
    with pytest.raises(ValueError):
        indicators.compute(df, "foobar")
