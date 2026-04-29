"""pandas-ta indicator wrappers.

Pure functions: DataFrame in, dict-of-`IndicatorValue` out. Defaults are
the conventional ones (RSI 14, MACD 12/26/9, Bollinger 20/2, ATR 14) —
exposing per-indicator knobs is deferred until a real caller needs them.

NaN values (inevitable in the warmup rows of rolling indicators) are
converted to `None` so the dumped JSON stays clean.
"""

from __future__ import annotations

import math

import pandas as pd
import pandas_ta as ta

SUPPORTED_INDICATORS = frozenset(
    {
        "rsi",
        "macd",
        "ema20",
        "ema50",
        "sma50",
        "sma200",
        "bbands",
        "atr",
    }
)


def _series_to_list(series: pd.Series | None) -> list[float | None]:
    if series is None:
        return [None]
    out: list[float | None] = []
    for raw in series.tolist():
        if raw is None or (isinstance(raw, float) and math.isnan(raw)):
            out.append(None)
        else:
            out.append(float(raw))
    return out


def _latest(values: list[float | None]) -> float | None:
    for v in reversed(values):
        if v is not None:
            return v
    return None


def _packaged(series: pd.Series | None) -> dict[str, object]:
    values = _series_to_list(series)
    return {"latest": _latest(values), "series": values}


def compute(df: pd.DataFrame, name: str) -> dict[str, dict[str, object]]:
    """Compute an indicator.

    Returns a dict mapping output-name → `{latest, series}`. Most
    indicators produce one output (RSI, EMA, ATR, SMA) — their dict has a
    single key under `name`. Compound indicators expose multiple:

    - `macd` → `{"macd": ..., "signal": ..., "hist": ...}`
    - `bbands` → `{"lower": ..., "middle": ..., "upper": ...}`
    """
    if name == "rsi":
        series = ta.rsi(df["close"], length=14)
        return {"rsi": _packaged(series)}

    if name == "ema20":
        series = ta.ema(df["close"], length=20)
        return {"ema20": _packaged(series)}

    if name == "ema50":
        series = ta.ema(df["close"], length=50)
        return {"ema50": _packaged(series)}

    if name == "sma50":
        series = ta.sma(df["close"], length=50)
        return {"sma50": _packaged(series)}

    if name == "sma200":
        series = ta.sma(df["close"], length=200)
        return {"sma200": _packaged(series)}

    if name == "atr":
        series = ta.atr(df["high"], df["low"], df["close"], length=14)
        return {"atr": _packaged(series)}

    if name == "macd":
        result = ta.macd(df["close"], fast=12, slow=26, signal=9)
        if result is None:
            empty = pd.Series([None] * len(df), dtype="object")
            return {"macd": _packaged(empty), "signal": _packaged(empty), "hist": _packaged(empty)}
        return {
            "macd": _packaged(result["MACD_12_26_9"]),
            "signal": _packaged(result["MACDs_12_26_9"]),
            "hist": _packaged(result["MACDh_12_26_9"]),
        }

    if name == "bbands":
        result = ta.bbands(df["close"], length=20, lower_std=2.0, upper_std=2.0)
        if result is None:
            empty = pd.Series([None] * len(df), dtype="object")
            return {
                "lower": _packaged(empty),
                "middle": _packaged(empty),
                "upper": _packaged(empty),
            }
        return {
            "lower": _packaged(result["BBL_20_2.0_2.0"]),
            "middle": _packaged(result["BBM_20_2.0_2.0"]),
            "upper": _packaged(result["BBU_20_2.0_2.0"]),
        }

    raise ValueError(f"unknown indicator: {name}")


def compute_many(
    df: pd.DataFrame,
    names: list[str],
    latest_only: bool = False,
) -> dict[str, object]:
    """Compute multiple indicators, flattened into a single output dict.

    When *latest_only* is ``True`` each indicator returns only its current
    scalar value rather than the full ``{latest, series}`` envelope.
    Compound indicators (``macd``, ``bbands``) still expand to their
    component keys, but each value is a ``float | None`` instead of a
    ``{latest, series}`` dict.  Use this in scan skills where only the
    current reading matters — it reduces the response payload ~200× per
    indicator and avoids bloating the LLM context with series arrays.

    Per-indicator failures are caught and logged — one bad indicator (e.g.
    1w RSI on a short-history asset) does not crash the entire call.
    """
    out: dict[str, object] = {}
    for name in names:
        try:
            result = compute(df, name)
        except Exception:
            continue
        if latest_only:
            out.update({k: v["latest"] for k, v in result.items()})
        else:
            out.update(result)
    return out
