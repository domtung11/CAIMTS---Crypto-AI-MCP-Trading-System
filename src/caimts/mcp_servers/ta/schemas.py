"""Pydantic I/O models for TA MCP tool responses.

Tools return dicts (via `.model_dump()`) rather than the model instances
themselves, so the MCP SDK doesn't need custom encoders — everything is
JSON-safe primitives after dumping.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class OHLCVRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    timestamp_ms: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class IndicatorValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latest: float | None
    series: list[float | None]


class MarketSummary(BaseModel):
    """Spot market summary — Binance-sourced only.

    market_cap / market_cap_reason were removed on 2026-04-28:
    CoinGecko returned null for all tested majors and added an
    unnecessary network dependency. Fields are now Binance-only.
    """

    model_config = ConfigDict(extra="forbid")

    symbol: str
    last: float
    percentage_24h: float | None
    base_volume: float | None
    quote_volume: float | None


class OrderbookSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bids: list[list[float]] = Field(default_factory=list)
    asks: list[list[float]] = Field(default_factory=list)
    timestamp_ms: int | None = None
