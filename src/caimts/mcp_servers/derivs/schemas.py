"""Pydantic I/O models for derivatives MCP tool responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FundingRateRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timestamp_ms: int | None
    funding_rate: float | None
    mark_price: float | None


class OpenInterestRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timestamp_ms: int | None
    open_interest_amount: float | None
    open_interest_value: float | None


class LongShortRatioRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timestamp_ms: int | None
    long_short_ratio: float | None
