"""Pydantic v2 schemas for Signal, Snapshot, and AssetSnapshot.

Initial models per STORY-001. STORY-007 adds SignalOutcome, GateStatus,
JSON Schema emission, and round-trip serialization tests.

Field definitions match architecture-caimts-2026-04-22.md lines 497-553.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class Direction(StrEnum):
    LONG = "long"
    SHORT = "short"


class ExecutionVenue(StrEnum):
    SPOT = "spot"
    FUTURES_REQUIRED = "futures-required"


class SignalStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class SignalOutcomeType(StrEnum):
    WIN = "win"
    LOSS = "loss"
    TIMEOUT = "timeout"
    MANUAL_CLOSE = "manual-close"


class SnapshotMode(StrEnum):
    QUICK = "quick"
    DEEP = "deep"


class EntryZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    low: float
    high: float


class Signal(BaseModel):
    """A trade signal emitted by the analyst."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    schema_version: str = SCHEMA_VERSION
    signal_id: str
    timestamp: datetime
    symbol: str
    direction: Direction
    execution_venue: ExecutionVenue
    timeframe: str
    entry_zone: EntryZone
    stop_loss: float
    take_profit_targets: list[float]
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning_by_source: dict[str, str]
    synthesis: str
    data_sources_used: list[str]
    data_gaps: list[str] = Field(default_factory=list)
    status: SignalStatus = SignalStatus.OPEN
    outcome: SignalOutcomeType | None = None
    outcome_pnl_pct: float | None = None
    outcome_notes: str | None = None
    outcome_timestamp: datetime | None = None


class AssetSnapshot(BaseModel):
    """Per-asset payload inside a Snapshot.

    `ta` populated in both modes (RSI + trend only in quick).
    `onchain`/`derivatives`/`news_sentiment` are null in quick mode or when
    data is unavailable for the asset.
    """

    model_config = ConfigDict(extra="forbid")

    ta: dict[str, object] = Field(default_factory=dict)
    onchain: dict[str, object] | None = None
    derivatives: dict[str, object] | None = None
    news_sentiment: dict[str, object] | None = None


class Snapshot(BaseModel):
    """Full market state captured at a single scan."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    schema_version: str = SCHEMA_VERSION
    scan_id: str
    mode: SnapshotMode
    timestamp: datetime
    duration_seconds: float
    watchlist: list[str]
    watchlist_version: str
    prescreen_scores: dict[str, float]
    candidates: list[str] = Field(default_factory=list)
    per_asset: dict[str, AssetSnapshot] = Field(default_factory=dict)
    signals_generated: list[str] = Field(default_factory=list)
    run_metadata: dict[str, object] = Field(default_factory=dict)
    market_pulse_summary: str | None = None
