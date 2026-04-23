# STORY-007: Signal Schema & Models

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 2
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-23
**Completed:** 2026-04-23
**Sprint:** 1 (2026-04-23 → 2026-05-07)

---

## User Story

As a **developer**
I want **fully-defined pydantic models for `Signal`, `Snapshot`, `SignalOutcome`, and `GateStatus`**
So that **every write path in CAIMTS validates against one source of truth and the on-disk JSON contract is frozen as v1.0 before the journal and snapshot archive start writing real data**.

---

## Description

### Background

CAIMTS is built on a shared-nothing data contract: the write path (Claude-driven skills) and the read path (Streamlit dashboard) touch only plain JSON files on disk (architecture §495). That contract is only as strong as the schemas behind it. STORY-001 stubbed the core pydantic models as part of the scaffold; STORY-002 exercised them enough to ship the TA MCP server. STORY-007 is the **freeze-the-contract** story — fill the two missing models (`SignalOutcome`, `GateStatus`), audit the existing ones against the architecture spec, emit durable JSON Schema files under `docs/schemas/`, and lock everything with round-trip serialization tests.

Every subsequent EPIC-002 and EPIC-003 story depends on this contract being frozen. If STORY-008 (pre-screen), STORY-009 (analyst MCP server), or STORY-011a/b (deep-mode skill) start constructing `Signal` objects before the schema is locked, we eat migration cost the moment the journal receives real signals. Do this once, do it right, freeze as v1.0.

### Scope

**In scope:**
- Final `Signal`, `Snapshot`, `AssetSnapshot` matching architecture-caimts-2026-04-22.md §497–553 exactly
- New `SignalOutcome` model for the close-signal flow (consumed by STORY-015)
- New `GateStatus` model for tiered forward-test gate computation (consumed by STORY-020)
- `SCHEMA_VERSION = "1.0"` constant embedded in `Signal` and `Snapshot`
- JSON Schema files at `docs/schemas/signal.schema.json` and `docs/schemas/snapshot.schema.json` — deterministic, committed
- Regeneration entry point (`scripts/generate_schemas.py` or `python -m caimts.common.schemas`) so schema drift surfaces in git diff
- Round-trip serialization tests (`dict → model → JSON → model → dict`) for all five models
- `extra="forbid"` discipline verified on every model

**Out of scope:**
- Any write path — the journal is STORY-013, the snapshot archive is STORY-014
- `validate_signal` / `write_signal` / `write_snapshot` helpers on the analyst MCP server — STORY-009 owns those
- Schema migrations (v1.1 and beyond) — punt until a real reason to bump appears
- Runtime JSON Schema validation of inbound dicts — pydantic parsing is the runtime validator; the JSON Schema files are **spec**, not a second enforcement point
- Outcome tracking persistence — STORY-015 owns it; STORY-007 only defines the `SignalOutcome` model
- `WatchlistItem` model (architecture §481 mentions it) — that is a STORY-006 concern

### User Flow

Dev-facing, not user-facing:

1. Developer edits `src/caimts/common/models.py` to add or change a model
2. Developer runs the schema-regeneration entry point: `uv run python scripts/generate_schemas.py` (or `uv run python -m caimts.common.schemas`)
3. Git diff on `docs/schemas/*.json` reveals exactly what changed in the contract
4. PR review catches breaking changes before merge
5. Downstream stories (STORY-008+) `from caimts.common.models import Signal, Snapshot, SignalOutcome, GateStatus` with confidence the shape is stable

---

## Acceptance Criteria

- [x] `Signal` model matches architecture §497–523: all 20 fields present — `schema_version`, `signal_id`, `timestamp`, `symbol`, `direction`, `execution_venue`, `timeframe`, `entry_zone`, `stop_loss`, `take_profit_targets`, `confidence`, `reasoning_by_source`, `synthesis`, `data_sources_used`, `data_gaps`, `status`, `outcome`, `outcome_pnl_pct`, `outcome_notes`, `outcome_timestamp`
- [x] `Snapshot` model matches architecture §524–543: includes `mode` (`quick`|`deep`) and `market_pulse_summary: str | None`
- [x] `AssetSnapshot` has nullable `onchain`, `derivatives`, `news_sentiment`; `ta` is required (empty dict allowed)
- [x] `SignalOutcome` model added with fields: `signal_id: str`, `outcome: SignalOutcomeType`, `pnl_pct: float`, `notes: str | None`, `closed_at: datetime`
- [x] `GateStatus` model added with fields: `tier: Literal["pilot-quarter", "pilot-full", "graduated"]`, `window_trades: int`, `window_wins: int`, `win_rate: float` (bounded 0–1), `meets_threshold: bool`, `next_threshold: dict[str, int | float] | None`
- [x] `SCHEMA_VERSION = "1.0"` constant exported from `caimts.common.models` and defaulted on both `Signal.schema_version` and `Snapshot.schema_version`
- [x] Every model carries `model_config = ConfigDict(extra="forbid")` — unknown keys raise, never silently drop
- [x] `docs/schemas/signal.schema.json` generated from `Signal.model_json_schema()`, pretty-printed (2-space indent, sorted keys, trailing newline)
- [x] `docs/schemas/snapshot.schema.json` generated the same way
- [x] Regeneration entry point writes both files (using `atomic_write_json` where possible) and is runnable via `uv run`
- [x] Round-trip test for `Signal`: fixture dict → `Signal(**d)` → `m.model_dump(mode="json")` → `json.dumps(..., sort_keys=True)` → `json.loads` → `Signal(**d2)` → both `model_dump(mode="json")` outputs compare equal
- [x] Round-trip test for `Snapshot` covers **both** `mode="quick"` (sub-panels `None`, `signals_generated=[]`, `candidates=[]`, `market_pulse_summary` set) **and** `mode="deep"` (all sub-panels populated, `market_pulse_summary=None`)
- [x] Round-trip tests for `AssetSnapshot`, `SignalOutcome`, `GateStatus`
- [x] Negative test per model: passing an unknown field raises `ValidationError`
- [x] Bounds tests: `confidence` outside `[0.0, 1.0]` raises; invalid enum values raise; `GateStatus.tier` outside the `Literal` set raises
- [x] `uv run pytest tests/unit/test_models.py -m "not network"` passes
- [x] `uv run ruff check .` and `uv run mypy src/caimts` stay clean
- [x] Emitted JSON Schema files are committed; `docs/schemas/.keep` is removed

---

## Technical Notes

### Components

- **Edit:** `src/caimts/common/models.py`
  - Audit each existing model against architecture §497–553 (most already match from STORY-001)
  - Add `SignalOutcome` and `GateStatus`
  - Confirm `SCHEMA_VERSION = "1.0"` module-level constant (already present at line 16)
  - Ensure every model sets `model_config = ConfigDict(extra="forbid")`
- **New:** `scripts/generate_schemas.py` — writes both JSON Schema files
  - Alternative: add a `__main__` block to a new `src/caimts/common/schemas.py` and invoke with `uv run python -m caimts.common.schemas`
  - Pick one path and document it in the script's docstring; keep it runnable via `uv run`
- **New:** `tests/unit/test_models.py` — round-trip + validation tests
- **Emit (committed):** `docs/schemas/signal.schema.json`, `docs/schemas/snapshot.schema.json` (replace the existing `.keep`)
- **Reused:** `caimts.common.atomic_io.atomic_write_json` (already in scaffold)

### New Model Shapes

**`SignalOutcome`** — a detached record for the close-signal flow:

```python
class SignalOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)
    signal_id: str
    outcome: SignalOutcomeType
    pnl_pct: float
    notes: str | None = None
    closed_at: datetime
```

This does **not** supersede the `outcome_*` fields inside `Signal`. Architecture §607–613 says the journal mutates `Signal` in place on close. `SignalOutcome` exists as a typed *input shape* for the close-signal skill — STORY-015 will accept a `SignalOutcome`, then apply it to the on-disk `Signal` record.

**`GateStatus`** — output of tiered forward-test gate computation:

```python
class GateStatus(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)
    tier: Literal["pilot-quarter", "pilot-full", "graduated"]
    window_trades: int
    window_wins: int
    win_rate: float = Field(ge=0.0, le=1.0)
    meets_threshold: bool
    next_threshold: dict[str, int | float] | None = None
```

Tiers mirror the product-brief forward-test ramp: `pilot-quarter` after 55% over 40 trades → `pilot-full` after 55% over 100 trades → `graduated`. `next_threshold` is `None` at the `graduated` tier.

### Schema Emission Approach

Pydantic v2's `Model.model_json_schema()` returns a JSON Schema 2020-12 dict. Keep the emitted files deterministic so diffs surface real changes:

```python
schema = Signal.model_json_schema()
# either: atomic_write_json with indent/sort_keys support
# or: json.dumps(..., indent=2, sort_keys=True) + atomic_write_text
```

Check whether `atomic_write_json` already accepts `indent`/`sort_keys`. If not, either extend it (small, safe, benefits every future caller) or fall back to `atomic_write_text` with a manual `json.dumps`. Prefer extending `atomic_write_json` so every durable JSON write shares the same formatting discipline.

### Round-Trip Test Pattern

```python
def test_signal_roundtrip() -> None:
    fixture = {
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
        "synthesis": "…",
        "data_sources_used": ["ta"],
        "data_gaps": [],
    }
    m1 = Signal(**fixture)
    payload = m1.model_dump(mode="json")
    serialized = json.dumps(payload, sort_keys=True)
    m2 = Signal(**json.loads(serialized))
    assert m1.model_dump(mode="json") == m2.model_dump(mode="json")
```

Key point: compare `model_dump(mode="json")` outputs, **not** the Python objects. Datetime equality across timezone representations is fragile; the JSON representation is the ground truth the on-disk files will carry.

### Data Handling

- Datetimes serialize as ISO-8601 strings in `mode="json"` — matches what `atomic_write_json` writes
- Enums serialize as their `.value` strings because every top-level model sets `use_enum_values=True` (already on `Signal`/`Snapshot`; add to `SignalOutcome`/`GateStatus`)
- `dict[str, object]` fields inside `AssetSnapshot` (the `ta`/`onchain`/`derivatives`/`news_sentiment` sub-panels) intentionally accept arbitrary nested JSON — their shape evolves with each MCP server and is not part of this schema freeze

### Security / Secret Handling

- Schemas and tests touch no secrets
- Fixture data uses obviously fake values (`sig-abc`, placeholder prose) — no real market data baked into tests

### Edge Cases

- `confidence` bound is `[0.0, 1.0]`; the 0.70 emission threshold lives in the skill, not the schema
- `take_profit_targets` is unconstrained length — scalps and multi-leg trades both allowed
- Architecture §538–540 says `candidates=[]` and `signals_generated=[]` in quick mode, and §542 says `market_pulse_summary=None` in deep mode — these are **analyst-skill invariants**, not model constraints (enforcing them here would couple the schema to the skill flow)
- `next_threshold` on `GateStatus` is `None` at the `graduated` tier — no further gates to pass
- `SignalOutcomeType.TIMEOUT` and `SignalOutcomeType.MANUAL_CLOSE` are valid even when `pnl_pct` is near zero — don't cross-validate

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): provides the starter models, `atomic_write_json`, and the pyproject skeleton

**Blocks:**
- **STORY-008** — Pre-screen Ranking Logic (consumes `Snapshot.prescreen_scores` shape)
- **STORY-009** — Analyst MCP Server (`validate_signal` / `write_signal` / `write_snapshot` import these models directly)
- **STORY-011a/b** — Deep-Mode Orchestration & Synthesis (build `Signal` objects end-to-end)
- **STORY-013** — Signal Journal (serializes `Signal` as JSONL)
- **STORY-014** — Market-Snapshot Archive (serializes `Snapshot` as JSON)
- **STORY-015** — Outcome Capture Skill (accepts `SignalOutcome`, mutates journal entries)
- **STORY-020** — Forward-Test Gate Computation (produces `GateStatus`)

**New External Dependencies:** none — Pydantic v2 already present in `pyproject.toml` via STORY-001

**External Services:** none

---

## Definition of Done

- [x] `src/caimts/common/models.py` audited against architecture §497–553; `SignalOutcome` and `GateStatus` added; every model has `extra="forbid"`
- [x] Schema-regeneration entry point in place (`scripts/generate_schemas.py` or `python -m caimts.common.schemas`), runnable via `uv run`
- [x] `docs/schemas/signal.schema.json` and `docs/schemas/snapshot.schema.json` generated and committed; `docs/schemas/.keep` removed
- [x] `tests/unit/test_models.py` written and passing:
  - [x] Round-trip for `Signal`, `Snapshot` (quick + deep fixtures), `AssetSnapshot`, `SignalOutcome`, `GateStatus`
  - [x] `extra="forbid"` violation per model
  - [x] `confidence` bounds, enum-value acceptance, `GateStatus.tier` Literal enforcement
- [x] `uv run pytest -m "not network"` passes (new + existing)
- [x] `uv run ruff check .` passes
- [x] `uv run mypy src/caimts` passes
- [x] `docs/sprint-status.yaml` updated: STORY-007 → `done`, `last_updated` refreshed
- [x] Committed to `develop` with a descriptive message (e.g. `STORY-007: freeze Signal/Snapshot schemas + emit JSON Schema files`)

---

## Story Points Breakdown

- **Model audit + add `SignalOutcome`/`GateStatus`:** 0.5 points
- **Schema-generation entry point + committed JSON Schema files:** 0.5 points
- **Round-trip + validation tests:** 1 point
- **Total:** 2 points

**Rationale:** Models are ~80% present from STORY-001. The remaining work is two small pydantic classes, a ~30-line emitter script, and disciplined tests. No unknowns. The only plausible surprise is Pydantic v2's JSON Schema representation of `Literal` or `datetime` — if quirks surface, buffer comes from the test line-item (1 point is generous for what's mostly fixture-writing).

---

## Additional Notes

- **Schema stability is a contract, not a convention.** Once STORY-008+ start writing real data to disk, schema changes become migrations. v1.0 freezes now and stays frozen until there is a concrete reason to bump.
- **Why `mode="json"` in `model_dump`?** Enum values serialize to their string form and datetimes to ISO-8601 — exactly what `atomic_write_json` writes. Testing any other mode drifts the tests away from the ground truth.
- **No `RootModel` tricks** for `Snapshot.per_asset`. A plain `dict[str, AssetSnapshot]` is cleaner and Pydantic's JSON Schema emission handles it correctly.
- **`SignalOutcome` is redundant with `Signal.outcome_*` on purpose.** It gives the close-signal skill a typed *decision* shape before it is applied to the journal. STORY-015 will validate an inbound `SignalOutcome` and mutate the persisted `Signal` accordingly.
- **`WatchlistItem` (architecture §481)** is out of scope here — it belongs to STORY-006.

---

## Progress Tracking

**Status History:**
- 2026-04-23: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-23: Started by Developer (BMAD dev-story workflow)
- 2026-04-23: Code complete — 34/34 model tests passing, ruff + mypy strict clean
- 2026-04-23: Completed by Developer

**Actual Effort:** 2 points (matched estimate)

**Implementation Notes:**
- `src/caimts/common/models.py` — added `Literal` import, `SignalOutcome`, `GateStatus`; existing models already matched the architecture spec
- `scripts/generate_schemas.py` — deterministic (sorted keys, 2-space indent) regenerator using `atomic_write_json` (which already supported `indent`/`sort_keys` — no library extension needed)
- `docs/schemas/signal.schema.json` + `docs/schemas/snapshot.schema.json` — committed spec; `.keep` removed
- `tests/unit/test_models.py` — 34 tests: round-trip (7), `extra="forbid"` (8, including `EntryZone` and `AssetSnapshot`), bounds + enums (15), version/default sanity (4)
- Pydantic v2's `use_enum_values=True` normalises enum fields to strings at instantiation, so round-trip tests compare `model_dump(mode="json")` outputs — the exact shape `atomic_write_json` writes to disk
- No library / dependency changes needed

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
