"""Pydantic I/O models for on-chain MCP tool responses."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class FlowsPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    datetime: str | None
    value: float | None


class ExchangeFlowsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    window_days: int
    inflow_total: float
    outflow_total: float
    net_flow: float
    inflow_series: list[FlowsPoint]
    outflow_series: list[FlowsPoint]


class WhaleActivityData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    window_days: int
    threshold_usd: int
    whale_tx_count: float
    series: list[FlowsPoint]


class NetworkMetricsData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    window_days: int
    daily_active_addresses_latest: float | None
    daily_active_addresses_average: float | None
    series: list[FlowsPoint]
