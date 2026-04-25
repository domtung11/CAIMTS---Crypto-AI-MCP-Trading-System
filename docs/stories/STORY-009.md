# STORY-009: Analyst MCP Server

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Must Have
**Story Points:** 5
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-25
**Completed:** 2026-04-25
**Sprint:** 4 (2026-06-04 → 2026-06-18) — delivered ahead of sprint start

---

## User Story

As **Claude (from a skill file)**
I want **analyst-side helpers exposed as MCP tools**
So that **all my side effects go through one uniform interface — pre-screen ranking, signal validation, journal writes, snapshot writes, and watchlist reads — instead of a Bash-and-Python grab-bag**.

---

## Description

### Background

EPIC-001 built the four data-substrate MCP servers (TA, on-chain, derivatives, news) — Claude reaches them when it needs to *read* market state. STORY-008 added the deterministic pre-screen ranker that narrows the watchlist to deep-mode candidates. STORY-013 added the durable journal that signals must land in. STORY-009 closes the analyst-side surface: the **5th MCP server** that exposes the helpers Claude needs to *write* state and *coordinate* the ranker. With this story, every side effect a skill file performs flows through a typed MCP tool — not a Bash invocation, not a direct Python import — which keeps stdio tracing complete, validation enforced, and the dev/prod surface identical.

The Q2 architecture decision in [architecture-caimts-2026-04-22.md](../architecture-caimts-2026-04-22.md) (§Component 7) made this an explicit MCP server rather than helper utilities the skill imports directly. Rationale (architecture lines 977-1009): *"Python helpers exposed as MCP server tools rather than invoked via Bash — this keeps all side effects uniform and allows stdio-transport MCP tracing."* Keeping `prescreen_rank` / `validate_signal` / `write_signal` / `write_snapshot` / `get_watchlist` behind one `caimts-analyst` server means downstream skills (STORY-010 `/caimts-quick`, STORY-011a/b `/caimts-analyze`) discover the surface the same way they discover the data servers — via `.mcp.json` registration.

This is the first MCP server with **no external HTTP traffic**. The four data servers (ta/onchain/derivs/news) wrap exchange and provider APIs; this server wraps local-state operations. As a result, the patterns to copy from sibling servers narrow to: FastMCP scaffolding, envelope shapes, lazy module-state caching, and progress emission. Rate-limit handling and HTTP error translation are not relevant here.

### Scope

**In scope:**
- [`src/caimts/mcp_servers/analyst/server.py`](../../src/caimts/mcp_servers/analyst/server.py) — FastMCP server exposing the five tools per architecture §Component 7
- [`src/caimts/mcp_servers/analyst/validation.py`](../../src/caimts/mcp_servers/analyst/validation.py) — pure-Python signal-validation helper, split from `server.py` per architecture line 980 (so future code paths — e.g., dev-mode skills validating before submission — can reuse it without an MCP round-trip)
- [`.mcp.json`](../../.mcp.json) — register `analyst` as the 5th MCP server alongside `ta`/`derivs`/`onchain`/`news` (matching the existing `uv run python -m caimts.mcp_servers.<name>.server` pattern)
- Wraps **existing** modules — no new business logic in this story:
  - [`caimts.mcp_servers.analyst.prescreen.rank()`](../../src/caimts/mcp_servers/analyst/prescreen.py) (STORY-008) — wrapped by `prescreen_rank`
  - [`caimts.journal.writer.append_signal()`](../../src/caimts/journal/writer.py) (STORY-013) — wrapped by `write_signal`
  - `caimts.snapshots.writer.write()` (STORY-014 — see §Snapshot Writer Sequencing) — wrapped by `write_snapshot`
  - [`caimts.common.config.load_watchlist()`](../../src/caimts/common/config.py) (STORY-006) — wrapped by `get_watchlist`
  - [`caimts.common.models.Signal.model_validate()`](../../src/caimts/common/models.py) (STORY-007) — used by `validate_signal` + pre-write check in `write_signal`
  - [`caimts.common.models.Snapshot.model_validate()`](../../src/caimts/common/models.py) (STORY-007) — pre-write check in `write_snapshot`
  - [`caimts.common.progress.emit()`](../../src/caimts/common/progress.py) (STORY-012) — per-tool progress lines with `phase="analyst"`
- Envelope pattern (`_ok` / `_error` / no `_rate_limited` since no external rate limits exist) matching [`news/server.py`](../../src/caimts/mcp_servers/news/server.py) precedent
- [`tests/unit/test_analyst_server.py`](../../tests/unit/test_analyst_server.py) — ~18-22 tests using `monkeypatch` to install fakes for journal writer / snapshots writer / prescreen rank / watchlist loader

**Out of scope:**
- The two consumer skills — STORY-010 (`/caimts-quick`, Sprint 5), STORY-011a (deep-mode orchestration, Sprint 6), STORY-011b (deep-mode synthesis + signal emission, Sprint 7) all call this server but live in separate stories
- Snapshot writer module itself — STORY-014 owns `caimts.snapshots.writer.write()`. STORY-009 *consumes* it. See §Snapshot Writer Sequencing for the dev-story sequencing question.
- Signal-emission policy / forward-test gate — STORY-020 wraps `write_signal` with gate checks; this story keeps `write_signal` boundary clean for that future composition
- Schema versioning bumps — `Signal` and `Snapshot` are frozen at v1.0 (STORY-007); the tools validate against the existing schema only
- Rate-limit handling — no external HTTP, no buckets. The three-envelope pattern collapses to two (`ok` / `error`); `rate_limited` envelope is documented as N/A for this server.
- Duplicate `signal_id` detection — `journal.writer.append_signal` silently appends if a duplicate `signal_id` is provided. Flag as known behavior; not this story's job (acceptable per STORY-013 precedent at [STORY-013.md#Edge-Cases](STORY-013.md))

### User Flow

System-internal — no human-facing surface. Five tool flows, mapped 1:1 to the five ACs:

1. **`prescreen_rank`** — A skill (cheap-mode or deep-mode) calls `mcp__analyst__prescreen_rank(watchlist=..., top_n=...)`. The tool resolves omitted args from config (`load_watchlist()` for `watchlist`, analyst config for `top_n`), constructs a `DefaultPrescreenFetcher`, calls `prescreen.rank(...)`, and returns `{candidates: [{symbol, score, reason}], scores: {symbol: score}}` envelope.

2. **`validate_signal`** — A deep-mode skill builds a candidate signal as a dict and calls `mcp__analyst__validate_signal(signal_dict)` *before* committing the journal write. The tool calls `validation.validate_signal_dict(signal_dict)` which delegates to `Signal.model_validate(...)`. Returns `{ok: True}` or `{ok: False, errors: [...]}`. Never raises.

3. **`write_signal`** — Once the skill is satisfied (validate succeeded + any policy gates passed), it calls `mcp__analyst__write_signal(signal_dict)`. The tool *re-validates* (defense in depth — the upstream `validate_signal` is advisory), parses to a `Signal`, calls `journal.writer.append_signal(signal)`, and returns `{signal_id: "..."}`. On validation failure, returns an error envelope and does **not** call the writer (loud fail per sprint-plan AC line 258).

4. **`write_snapshot`** — At the end of an analyst run, the skill calls `mcp__analyst__write_snapshot(snapshot_dict)`. The tool validates `Snapshot.model_validate(snapshot_dict)`, calls `snapshots.writer.write(snapshot)`, and returns `{path: "..."}`. Loud-fail validation as above.

5. **`get_watchlist`** — A skill at scan start calls `mcp__analyst__get_watchlist()` to learn the resolved symbol list. The tool calls `load_watchlist()` and returns `{symbols, version, updated_at}` (where `updated_at` is the file's mtime in ISO-8601 — see §`get_watchlist` Implementation).

Tools are independent — no shared session state. Each call is fully resolved against current disk state (config files + journal + snapshot directory).

---

## Acceptance Criteria

- [x] **Tool `prescreen_rank(watchlist: list[str] | None = None, top_n: int | None = None) → dict`** — wraps [`prescreen.rank()`](../../src/caimts/mcp_servers/analyst/prescreen.py)
  - When `watchlist=None` → load via `load_watchlist().symbols`
  - When `top_n=None` → leave to `prescreen.rank()` (which defaults to `config.prescreen.top_n` from `analyst.yaml`)
  - Constructs a `DefaultPrescreenFetcher` (from `prescreen` module) for the production fetcher path
  - Returns `{status: "ok", data: {candidates: [{symbol, score, reason}], scores: {symbol: score}}}`
  - On `ValueError` from `rank()` (e.g., negative `top_n`) → `{status: "error", reason: "<exc-class>: <message-truncated>"}`
  - On any other exception → `{status: "error", reason: "<exc-class>"}`
- [x] **Tool `validate_signal(signal_dict: dict) → dict`** — pure-validation, no side effects
  - Calls `validation.validate_signal_dict(signal_dict)` which calls `Signal.model_validate(signal_dict)`
  - Returns `{status: "ok", data: {ok: True}}` on success
  - Returns `{status: "ok", data: {ok: False, errors: [...]}}` on `pydantic.ValidationError` — `errors` list pulled from `ValidationError.errors()` (each item: `{loc: [...], msg: "...", type: "..."}`); the analyst skill can render these to the user verbatim
  - **Never raises** — even non-pydantic exceptions become `{status: "error", reason: "<exc-class>"}` (defensive; should never happen in practice)
- [x] **Tool `write_signal(signal_dict: dict) → dict`** — validates then appends
  - Re-validates via `validation.validate_signal_dict(signal_dict)` (defense-in-depth — upstream `validate_signal` may have been called or skipped)
  - On validation failure → `{status: "error", reason: "validation_failed", errors: [...]}` and does **not** call the writer (loud fail; sprint-plan AC line 258)
  - On validation success → `Signal.model_validate(signal_dict)` to construct the typed model, calls `journal.writer.append_signal(signal)`, returns `{status: "ok", data: {signal_id: signal.signal_id}}`
  - On `journal.writer.append_signal` raising (e.g., `OSError` from atomic write) → `{status: "error", reason: "<exc-class>"}` — failure is loud; the skill aborts the user-facing chat response per NFR-002
- [x] **Tool `write_snapshot(snapshot_dict: dict) → dict`** — validates then writes
  - Validates via `Snapshot.model_validate(snapshot_dict)`
  - On validation failure → `{status: "error", reason: "validation_failed", errors: [...]}`; no writer call
  - On success → calls `snapshots.writer.write(snapshot)` (STORY-014; see §Snapshot Writer Sequencing for behavior if not yet shipped), returns `{status: "ok", data: {path: "<path>"}}` where `path` is the resolved absolute or repo-relative location of the written snapshot
  - On writer raising → `{status: "error", reason: "<exc-class>"}`
- [x] **Tool `get_watchlist() → dict`** — reads watchlist config
  - Calls `load_watchlist()` (STORY-006; uses `DEFAULT_WATCHLIST_PATH = config/watchlist.yaml`)
  - Returns `{status: "ok", data: {symbols: [...], version: "<hash>", updated_at: "<ISO-8601>"}}`
  - `updated_at` derived from `Path("config/watchlist.yaml").stat().st_mtime` formatted via `datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()` (rationale: `WatchlistConfig` has no `updated_at` field — the file's mtime is the canonical "when was this watchlist last changed" signal, and the watchlist is source-controlled so mtime is stable)
  - On `FileNotFoundError` (config file missing) → `{status: "error", reason: "watchlist_config_missing"}`
  - On any other exception → `{status: "error", reason: "<exc-class>"}`
- [x] **`write_signal` and `write_snapshot` fail loudly if validation fails — no silent drops** (sprint-plan AC line 258)
  - Tests: pass invalid `signal_dict` (missing required field; type mismatch; extra field with `extra="forbid"`); assert envelope is `error` and the underlying writer was NOT called (`monkeypatched` fake records call count = 0)
- [x] **Atomic I/O property** — `write_signal` and `write_snapshot` inherit atomicity from the underlying writer modules ([`journal.writer`](../../src/caimts/journal/writer.py) + `snapshots.writer`). The story does not own atomic I/O substrate — both writers already use [`caimts.common.atomic_io.atomic_write_text`](../../src/caimts/common/atomic_io.py). The story doc verifies the *property* (a tool's write either fully lands or doesn't land at all); it doesn't duplicate the atomic-write tests STORY-001 / STORY-013 own.
- [x] **`.mcp.json` registration** — `analyst` entry added, matching the existing 4-server pattern:
  ```json
  "analyst": {
    "command": "uv",
    "args": ["run", "python", "-m", "caimts.mcp_servers.analyst.server"]
  }
  ```
- [x] **Envelope shape consistency** — every tool returns one of `{status: "ok", data: ...}` or `{status: "error", reason: "<code>", errors?: [...]}`. The `rate_limited` envelope from sibling data servers is documented as N/A here (no external rate limits). Helpers `_ok(data)` / `_error(reason, errors=None)` live in `server.py` and are the only paths that build envelopes.
- [x] **Progress emission** — every tool emits one progress line per call via `progress.emit("analyst", "<tool-name> <key-args>")`. Pattern matches news server precedent ([news/server.py:179](../../src/caimts/mcp_servers/news/server.py)). For `write_signal` / `write_snapshot`, emit on entry only — failures are surfaced via the envelope, not progress.
- [x] **Validation split** — `validation.py` exposes `validate_signal_dict(d: dict) -> tuple[bool, list[dict]]` returning `(True, [])` on success or `(False, errors)` on `pydantic.ValidationError`. `server.py` imports it. Rationale per architecture line 980 — keeps `server.py` purely MCP-wiring and lets non-MCP code (future dev-mode tools, CLI helpers) reuse the same validation without going through MCP transport.
- [x] **Coverage** — `caimts.mcp_servers.analyst.server` + `caimts.mcp_servers.analyst.validation` ≥ **90%** (matches sibling-module bar; STORY-013 hit 100% on `caimts.journal`)
- [x] **`tests/unit/test_analyst_server.py`** — comprehensive coverage of all five tools (target ~18-22 tests; details in §Test Sketch)
- [x] **`tests/unit/test_analyst_validation.py`** — focused tests for the validation helper (target ~6-8 tests covering happy path + each error class)
- [x] `uv run ruff check .` clean
- [x] `uv run mypy src/caimts` strict clean
- [x] `uv run pytest -m "not network"` passes — full suite, no regressions (was 538 after STORY-013; this story adds ~24-30 tests, expect ~562-568 total)
- [x] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-009 → `status: "done"`, `actual_points: <n>`, `completion_date: 2026-...`, `story_doc: docs/stories/STORY-009.md`; sprint 4 + aggregate metrics adjusted (`stories_completed`, `points_completed`)

---

## Technical Notes

### Components

- **New:** [`src/caimts/mcp_servers/analyst/server.py`](../../src/caimts/mcp_servers/analyst/server.py) — FastMCP server with five `@mcp.tool()`-decorated functions, envelope helpers `_ok` / `_error`, lazy `_get_analyst_config()` accessor, `main()` + `if __name__ == "__main__": main()`. Follows the [news/server.py](../../src/caimts/mcp_servers/news/server.py) skeleton.
- **New:** [`src/caimts/mcp_servers/analyst/validation.py`](../../src/caimts/mcp_servers/analyst/validation.py) — single public function `validate_signal_dict(d: dict) -> tuple[bool, list[dict]]`. Imports `Signal` from `caimts.common.models`. Pure logic; no I/O, no MCP imports.
- **Edit:** [`.mcp.json`](../../.mcp.json) — append `analyst` server entry (5th).
- **Reused (no changes):**
  - [`src/caimts/mcp_servers/analyst/prescreen.py`](../../src/caimts/mcp_servers/analyst/prescreen.py) — STORY-008 ranker; `prescreen.rank()` plus `DefaultPrescreenFetcher`
  - [`src/caimts/journal/writer.py`](../../src/caimts/journal/writer.py) — STORY-013 `append_signal(signal: Signal)`
  - `src/caimts/snapshots/writer.py` — STORY-014 `write(snapshot: Snapshot) → str | Path` (not yet shipped — see §Snapshot Writer Sequencing)
  - [`src/caimts/common/config.py`](../../src/caimts/common/config.py) — `load_watchlist()`, `load_analyst_config()`
  - [`src/caimts/common/models.py`](../../src/caimts/common/models.py) — `Signal`, `Snapshot`
  - [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py) — `emit()`
- [`src/caimts/mcp_servers/analyst/__init__.py`](../../src/caimts/mcp_servers/analyst/__init__.py) — currently empty; leave empty for consistency (matches `caimts.common.atomic_io`, `caimts.common.progress`, `caimts.journal.__init__.py`). Story doc made re-export conditional on existing precedent; condition is not met.

### MCP Server Pattern

Mirror [`news/server.py`](../../src/caimts/mcp_servers/news/server.py) skeleton, simplified for the no-HTTP case:

```python
"""Analyst-side helpers as MCP tools (STORY-009)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

import caimts.common.env  # noqa: F401 — side effect: load .env
from caimts.common.config import (
    AnalystConfig,
    DEFAULT_WATCHLIST_PATH,
    load_analyst_config,
    load_watchlist,
)
from caimts.common.models import Signal, Snapshot
from caimts.common.progress import emit
from caimts.journal import writer as journal_writer
from caimts.mcp_servers.analyst import validation
from caimts.mcp_servers.analyst.prescreen import (
    DefaultPrescreenFetcher,
    PrescreenFetcher,
    rank,
)
from caimts.snapshots import writer as snapshots_writer

mcp = FastMCP("caimts-analyst")

_analyst_config: AnalystConfig | None = None


def _get_analyst_config() -> AnalystConfig:
    global _analyst_config
    if _analyst_config is None:
        _analyst_config = load_analyst_config()
    return _analyst_config


def _ok(data: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data}


def _error(reason: str, errors: list[dict] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": "error", "reason": reason}
    if errors is not None:
        payload["errors"] = errors
    return payload
```

Per-tool body sketches in §Tool-by-Tool Implementation Sketch.

### Tool-by-Tool Implementation Sketch

**`prescreen_rank`:**

```python
@mcp.tool()
def prescreen_rank(
    watchlist: list[str] | None = None,
    top_n: int | None = None,
) -> dict[str, Any]:
    emit("analyst", f"prescreen_rank watchlist_len={len(watchlist) if watchlist else 'auto'} top_n={top_n}")
    try:
        if watchlist is None:
            watchlist = load_watchlist().symbols
        cfg = _get_analyst_config()
        result = rank(
            watchlist,
            top_n=top_n,
            fetcher=DefaultPrescreenFetcher(),
            config=cfg,
        )
    except ValueError as exc:
        return _error(f"value_error: {str(exc)[:200]}")
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({
        "candidates": [
            {"symbol": c.symbol, "score": c.score, "reason": c.reason}
            for c in result.candidates
        ],
        "scores": dict(result.scores),
    })
```

**`validate_signal`:**

```python
@mcp.tool()
def validate_signal(signal_dict: dict[str, Any]) -> dict[str, Any]:
    emit("analyst", f"validate_signal signal_id={signal_dict.get('signal_id', '<missing>')}")
    ok, errors = validation.validate_signal_dict(signal_dict)
    if ok:
        return _ok({"ok": True})
    return _ok({"ok": False, "errors": errors})
```

Note `_ok` for both branches — validate is a *pure inspection* tool; whether the input validates is data, not transport state. The envelope's outer `status` reflects "the tool ran"; the inner `ok` reflects "the input was valid".

**`write_signal`:**

```python
@mcp.tool()
def write_signal(signal_dict: dict[str, Any]) -> dict[str, Any]:
    emit("analyst", f"write_signal signal_id={signal_dict.get('signal_id', '<missing>')}")
    ok, errors = validation.validate_signal_dict(signal_dict)
    if not ok:
        return _error("validation_failed", errors=errors)
    try:
        signal = Signal.model_validate(signal_dict)
        journal_writer.append_signal(signal)
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({"signal_id": signal.signal_id})
```

**`write_snapshot`:**

```python
@mcp.tool()
def write_snapshot(snapshot_dict: dict[str, Any]) -> dict[str, Any]:
    emit("analyst", f"write_snapshot scan_id={snapshot_dict.get('scan_id', '<missing>')}")
    try:
        snapshot = Snapshot.model_validate(snapshot_dict)
    except ValidationError as exc:
        return _error("validation_failed", errors=list(exc.errors()))
    try:
        path = snapshots_writer.write(snapshot)
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({"path": str(path)})
```

**`get_watchlist`:**

```python
@mcp.tool()
def get_watchlist() -> dict[str, Any]:
    emit("analyst", "get_watchlist")
    try:
        wl = load_watchlist()
        mtime = Path(DEFAULT_WATCHLIST_PATH).stat().st_mtime
        updated_at = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
    except FileNotFoundError:
        return _error("watchlist_config_missing")
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({
        "symbols": wl.symbols,
        "version": wl.version,
        "updated_at": updated_at,
    })
```

### `validation.py` Module Split

```python
"""Signal validation (STORY-009).

Pure-function wrapper around `Signal.model_validate(...)` that returns a
non-raising `(ok, errors)` tuple — the shape `validate_signal` MCP tool
needs and that future non-MCP code paths (dev-mode CLI helpers, in-skill
pre-flight checks) can call directly.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from caimts.common.models import Signal


def validate_signal_dict(signal_dict: dict[str, Any]) -> tuple[bool, list[dict]]:
    """Validate a dict against the Signal schema.

    Returns ``(True, [])`` on success or ``(False, errors)`` where ``errors`` is
    the list returned by ``pydantic.ValidationError.errors()`` — one item per
    validation failure, each ``{loc, msg, type, input?}``. Never raises.
    """
    try:
        Signal.model_validate(signal_dict)
    except ValidationError as exc:
        return False, list(exc.errors())
    return True, []
```

Architecture line 980 lists `validation.py` as a designed-in module file alongside `server.py` and `prescreen.py` — this story honors that split rather than collapsing the validation into `server.py`. Future stories that need a non-MCP path (e.g., a `caimts validate-signal` CLI subcommand, or skill pre-flight checks before the round-trip) can `from caimts.mcp_servers.analyst.validation import validate_signal_dict` without paying the FastMCP / stdio cost.

### Snapshot Writer Sequencing (STORY-014 dependency)

**The dependency:** `write_snapshot` calls `caimts.snapshots.writer.write(snapshot)` from STORY-014, which is currently `not-started` and scheduled Sprint 5 (one sprint *after* STORY-009's Sprint 4). The sprint plan lists STORY-014 as a STORY-009 prerequisite ([sprint-plan-caimts-2026-04-22.md:266](../sprint-plan-caimts-2026-04-22.md)).

**The precedent:** STORY-013 (signal journal — also Sprint 4 on paper) shipped *ahead* of Sprint 4 in 2026-04-25, before STORY-009 was picked up. The pattern is "ship the storage substrate before the consumer that needs it."

**Recommendation for dev-story:** ship STORY-014 immediately before (or alongside) STORY-009. Two viable orderings:

1. **STORY-014 then STORY-009 (preferred)** — mirrors STORY-013's pre-sprint-4 ship. Lets STORY-009's tests use the real snapshot writer and verifies the `Snapshot` round-trip end-to-end. STORY-014 is a 3-point story; total effort to ship both back-to-back is 8 points — within Sprint 4's 10-point capacity.

2. **Bundle a minimal `snapshots.writer.write()` into STORY-009** — fall-back if the dev-story phase decides STORY-014's full scope (writer + reader + path conventions) is too large to bring forward. Bundle would carry only the writer side (atomic JSON write to `docs/snapshots/{scan_id}-{mode}.json` per architecture §Component 7) and defer the reader / dashboard integration to STORY-014.

This story doc does **not** bind a choice — it documents the dependency and the precedent. Dev-story phase decides. If option 2 lands, `write_snapshot` ships first; if option 1 lands, STORY-009 just imports the existing writer.

### `prescreen_rank` Return-Shape Divergence

Sprint-plan AC line 253 reads:
> Tool `prescreen_rank(watchlist?, top_n?)` → list[{symbol, score, reason}]

Architecture §Component 7 reads:
> `prescreen_rank(watchlist?, top_n?) → {"candidates": [...], "scores": {...}}`

STORY-008's `PrescreenResult` carries both — `scores: dict[str, float]` (used by `Snapshot.prescreen_scores`) and `candidates: list[PrescreenCandidate]` (top-N for the analyst).

**Resolution:** the tool returns the **superset** matching the architecture: `{candidates: [...], scores: {...}}`. The sprint-plan AC's `list[...]` form is satisfied by the `candidates` field; the architecture's `scores` field is included so `write_snapshot` callers can populate `Snapshot.prescreen_scores` without re-running `prescreen_rank`.

This is the same kind of sprint-plan supersession STORY-013 documented for `update_outcome(signal_id, outcome)` → `update_outcome(outcome: SignalOutcome)` ([STORY-013.md#`update_outcome`-Signature-Divergence](STORY-013.md)) and STORY-012 documented for stdout → stderr ([STORY-012.md](STORY-012.md)). Single typed input matches the architecture; AC list form is preserved as a subset.

### `get_watchlist` Implementation Detail

`WatchlistConfig` ([config.py:65-72](../../src/caimts/common/config.py)) has only two fields: `symbols: list[str]` and `version: str`. The sprint-plan AC requires three fields: `{symbols, version, updated_at}`.

**Source of `updated_at`:** the watchlist YAML file's mtime, formatted as ISO-8601 UTC. Rationale:

- The watchlist is source-controlled (`config/watchlist.yaml`), so mtime changes only when the user edits the file — exactly the "when was this last updated" signal the analyst skill wants
- Adding an `updated_at` field to `WatchlistConfig` would require a YAML schema bump — out of scope for this story
- File mtime is reliable on both local dev and any deploy target (file-based; no clock skew concerns)
- ISO-8601 UTC is the project's de-facto datetime convention (see `Signal.timestamp` serialization)

If the dev-story phase finds a cleaner source (e.g., `version` already encodes a content hash, so mtime is redundant), revisit. For now: file mtime is the simplest, most-stable source.

### Test Sketch

**`tests/unit/test_analyst_server.py`** (~18-22 tests):

```python
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from caimts.common.config import WatchlistConfig
from caimts.common.models import (
    Direction, EntryZone, ExecutionVenue, Signal, Snapshot, SnapshotMode,
)
from caimts.mcp_servers.analyst import server as analyst_server


# --- fixtures ----------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_module_state(monkeypatch):
    """Reset the lazy config singleton between tests."""
    monkeypatch.setattr(analyst_server, "_analyst_config", None)


@pytest.fixture
def fake_journal_writer(monkeypatch) -> MagicMock:
    fake = MagicMock()
    monkeypatch.setattr(analyst_server.journal_writer, "append_signal", fake)
    return fake


@pytest.fixture
def fake_snapshots_writer(monkeypatch) -> MagicMock:
    fake = MagicMock(return_value=Path("docs/snapshots/scan-001-deep.json"))
    monkeypatch.setattr(analyst_server.snapshots_writer, "write", fake)
    return fake


@pytest.fixture
def fake_load_watchlist(monkeypatch) -> MagicMock:
    fake = MagicMock(return_value=WatchlistConfig(
        symbols=["BTC/USDT", "ETH/USDT"], version="abc123"
    ))
    monkeypatch.setattr(analyst_server, "load_watchlist", fake)
    return fake


def _valid_signal_dict() -> dict[str, Any]:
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


def _valid_snapshot_dict() -> dict[str, Any]:
    return {
        "scan_id": "SCAN-001",
        "mode": "deep",
        "timestamp": "2026-04-25T12:00:00+00:00",
        "duration_seconds": 12.5,
        "watchlist": ["BTC/USDT"],
        "watchlist_version": "abc123",
        "prescreen_scores": {"BTC/USDT": 0.75},
    }


# --- validate_signal --------------------------------------------------------


def test_validate_signal_happy(monkeypatch) -> None:
    out = analyst_server.validate_signal(_valid_signal_dict())
    assert out == {"status": "ok", "data": {"ok": True}}


def test_validate_signal_missing_required_field() -> None:
    bad = _valid_signal_dict()
    del bad["signal_id"]
    out = analyst_server.validate_signal(bad)
    assert out["status"] == "ok"
    assert out["data"]["ok"] is False
    assert any("signal_id" in str(e["loc"]) for e in out["data"]["errors"])


def test_validate_signal_extra_field_rejected() -> None:
    bad = _valid_signal_dict()
    bad["unknown_field"] = "nope"
    out = analyst_server.validate_signal(bad)
    assert out["data"]["ok"] is False


# --- write_signal -----------------------------------------------------------


def test_write_signal_happy(fake_journal_writer) -> None:
    out = analyst_server.write_signal(_valid_signal_dict())
    assert out == {"status": "ok", "data": {"signal_id": "SIG-001"}}
    fake_journal_writer.assert_called_once()


def test_write_signal_validation_fail_does_not_call_writer(fake_journal_writer) -> None:
    bad = _valid_signal_dict()
    del bad["signal_id"]
    out = analyst_server.write_signal(bad)
    assert out["status"] == "error"
    assert out["reason"] == "validation_failed"
    assert "errors" in out
    fake_journal_writer.assert_not_called()


def test_write_signal_writer_error_returns_error_envelope(monkeypatch) -> None:
    monkeypatch.setattr(
        analyst_server.journal_writer, "append_signal",
        MagicMock(side_effect=OSError("disk full")),
    )
    out = analyst_server.write_signal(_valid_signal_dict())
    assert out == {"status": "error", "reason": "OSError"}


# --- write_snapshot ---------------------------------------------------------


def test_write_snapshot_happy(fake_snapshots_writer) -> None:
    out = analyst_server.write_snapshot(_valid_snapshot_dict())
    assert out["status"] == "ok"
    assert "docs/snapshots/scan-001-deep.json" in out["data"]["path"]
    fake_snapshots_writer.assert_called_once()


def test_write_snapshot_validation_fail_does_not_call_writer(fake_snapshots_writer) -> None:
    bad = _valid_snapshot_dict()
    bad["mode"] = "invalid-mode"
    out = analyst_server.write_snapshot(bad)
    assert out["status"] == "error"
    assert out["reason"] == "validation_failed"
    fake_snapshots_writer.assert_not_called()


# --- get_watchlist ----------------------------------------------------------


def test_get_watchlist_happy(tmp_path, monkeypatch, fake_load_watchlist) -> None:
    fake_path = tmp_path / "watchlist.yaml"
    fake_path.write_text("symbols: [BTC/USDT]")
    monkeypatch.setattr(analyst_server, "DEFAULT_WATCHLIST_PATH", fake_path)
    out = analyst_server.get_watchlist()
    assert out["status"] == "ok"
    assert out["data"]["symbols"] == ["BTC/USDT", "ETH/USDT"]
    assert out["data"]["version"] == "abc123"
    assert "T" in out["data"]["updated_at"]  # ISO-8601


def test_get_watchlist_missing_file_returns_error(monkeypatch, fake_load_watchlist) -> None:
    monkeypatch.setattr(
        analyst_server, "load_watchlist",
        MagicMock(side_effect=FileNotFoundError("no config")),
    )
    out = analyst_server.get_watchlist()
    assert out == {"status": "error", "reason": "watchlist_config_missing"}


# --- prescreen_rank ---------------------------------------------------------


def test_prescreen_rank_explicit_args(monkeypatch) -> None:
    from caimts.mcp_servers.analyst.prescreen import (
        PrescreenCandidate, PrescreenResult,
    )
    fake_rank = MagicMock(return_value=PrescreenResult(
        scores={"BTC/USDT": 0.75},
        candidates=[PrescreenCandidate(
            symbol="BTC/USDT", score=0.75, reason="mom=0.4 ..."
        )],
    ))
    monkeypatch.setattr(analyst_server, "rank", fake_rank)
    monkeypatch.setattr(
        analyst_server, "_get_analyst_config",
        MagicMock(return_value=MagicMock()),
    )
    out = analyst_server.prescreen_rank(watchlist=["BTC/USDT"], top_n=1)
    assert out["status"] == "ok"
    assert out["data"]["candidates"][0]["symbol"] == "BTC/USDT"
    assert out["data"]["scores"] == {"BTC/USDT": 0.75}


def test_prescreen_rank_loads_watchlist_when_omitted(
    monkeypatch, fake_load_watchlist
) -> None:
    from caimts.mcp_servers.analyst.prescreen import PrescreenResult
    fake_rank = MagicMock(return_value=PrescreenResult(scores={}, candidates=[]))
    monkeypatch.setattr(analyst_server, "rank", fake_rank)
    monkeypatch.setattr(
        analyst_server, "_get_analyst_config",
        MagicMock(return_value=MagicMock()),
    )
    analyst_server.prescreen_rank()
    fake_load_watchlist.assert_called_once()
    fake_rank.assert_called_once()


def test_prescreen_rank_negative_top_n_returns_error(monkeypatch) -> None:
    monkeypatch.setattr(
        analyst_server, "rank",
        MagicMock(side_effect=ValueError("top_n must be non-negative")),
    )
    monkeypatch.setattr(
        analyst_server, "_get_analyst_config",
        MagicMock(return_value=MagicMock()),
    )
    out = analyst_server.prescreen_rank(watchlist=["BTC/USDT"], top_n=-1)
    assert out["status"] == "error"
    assert "value_error" in out["reason"]


# --- progress emission ------------------------------------------------------


def test_each_tool_emits_one_progress_line(capfd, fake_journal_writer) -> None:
    analyst_server.validate_signal(_valid_signal_dict())
    analyst_server.write_signal(_valid_signal_dict())
    out, err = capfd.readouterr()
    assert "[CAIMTS analyst] validate_signal" in err
    assert "[CAIMTS analyst] write_signal" in err
```

**`tests/unit/test_analyst_validation.py`** (~6-8 tests):

```python
def test_validate_signal_dict_happy() -> None:
    ok, errors = validate_signal_dict(_valid_signal_dict())
    assert ok is True and errors == []

def test_validate_signal_dict_missing_field() -> None:
    bad = _valid_signal_dict(); del bad["symbol"]
    ok, errors = validate_signal_dict(bad)
    assert ok is False
    assert any("symbol" in str(e["loc"]) for e in errors)

def test_validate_signal_dict_type_mismatch() -> None:
    bad = _valid_signal_dict(); bad["confidence"] = "not-a-float"
    ok, errors = validate_signal_dict(bad)
    assert ok is False

def test_validate_signal_dict_confidence_out_of_range() -> None:
    bad = _valid_signal_dict(); bad["confidence"] = 1.5
    ok, errors = validate_signal_dict(bad)
    assert ok is False

def test_validate_signal_dict_extra_field_rejected() -> None:
    bad = _valid_signal_dict(); bad["unknown"] = "nope"
    ok, errors = validate_signal_dict(bad)
    assert ok is False

def test_validate_signal_dict_invalid_enum() -> None:
    bad = _valid_signal_dict(); bad["direction"] = "sideways"
    ok, errors = validate_signal_dict(bad)
    assert ok is False

def test_validate_signal_dict_empty_dict() -> None:
    ok, errors = validate_signal_dict({})
    assert ok is False
    # all required fields missing
    assert len(errors) >= 5
```

### Edge Cases

- **`signal_dict` with already-existing `signal_id` in journal** — `journal.writer.append_signal` silently appends a duplicate line (it doesn't dedup). Documented as known behavior; not this story's job. STORY-013 has the same property at the writer layer ([STORY-013.md#Edge-Cases](STORY-013.md) — duplicate detection is explicitly out of scope). If a future story needs dedup, it should land at the journal layer.
- **`write_signal` after journal disk-full / OSError** — the OSError propagates from `atomic_write_text`; the tool catches it and returns `{status: "error", reason: "OSError"}`. The skill aborts the user-facing response per NFR-002 (no signal reaches the user without a journal entry).
- **`get_watchlist()` when `load_watchlist()` raises a non-FileNotFound exception** (e.g., `ValueError` from malformed YAML) — return generic `{status: "error", reason: "<exc-class>"}`. The user sees the class name; the skill can decide whether to fall back or abort.
- **`prescreen_rank()` with empty watchlist** — `prescreen.rank([])` returns `PrescreenResult(scores={}, candidates=[])` per STORY-008's contract. The tool returns `{status: "ok", data: {candidates: [], scores: {}}}` — not an error. Skills are expected to handle this gracefully (e.g., the cheap-mode briefing should say "watchlist is empty" rather than crashing).
- **Re-entrant config load** — `_get_analyst_config()` caches the first load. If the config file is edited mid-session, the cached version persists. Not a problem in practice (analyst config is stable during a scan); tests reset state via the `reset_module_state` fixture. Documented as known behavior.
- **`validate_signal` called with a non-dict input** (e.g., a string or list) — `Signal.model_validate` raises `ValidationError` which is caught; the tool returns `{ok: False, errors: [...]}`. No special-casing needed.
- **Snapshot validation when `per_asset` contains an unknown field** — `AssetSnapshot.model_config = ConfigDict(extra="forbid")` (per [models.py:90](../../src/caimts/common/models.py)), so the validation fails loudly. The error envelope's `errors` list points at the offending nested key.
- **Concurrent tool calls from two skill instances** — same risk profile as the journal writer: last-writer-wins on the journal file; snapshot files have unique `scan_id`-derived paths so no collision. STORY-013's deferred file-lock decision applies here unchanged.

### Security / Secret Handling

- **No new secrets** — pure local file I/O. The tool surface doesn't accept credentials, doesn't call external APIs, doesn't open network sockets.
- **Error envelope content** — `_error(reason, errors)` only includes the exception class name and (for validation failures) the structured `errors` list from pydantic. Pydantic's `ValidationError.errors()` includes the offending input value in `input` — for a failed `Signal` validation, this means a `synthesis` string (free-text trade rationale, possibly multi-KB) could appear in the envelope. **Mitigation:** truncate the envelope's serialized size before return. The pragmatic approach: don't emit `input` from pydantic errors at all — `loc` + `msg` + `type` are enough for the analyst to identify the failure without leaking the payload. Add this filter in `validation.validate_signal_dict`:
  ```python
  return False, [{k: e[k] for k in ("loc", "msg", "type")} for e in exc.errors()]
  ```
  (Defense-in-depth: even though `Signal` payloads are git-public per architecture D1, error envelopes traverse the MCP transport and may be logged separately — keeping them small avoids surprising log bloat.)
- **Progress lines** — `emit("analyst", "<tool> <args>")` writes a one-line summary to stderr. `signal_id` and `scan_id` are emitted in plaintext (fine — both are public identifiers); free-text fields (`synthesis`, `reasoning_by_source`) are NOT emitted (they could contain multi-KB analyst output).
- **`.mcp.json` registration** — the entry runs `uv run python -m caimts.mcp_servers.analyst.server` with no environment passthrough. No secrets are required at server startup.

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding + Common Module (done): `atomic_io`, `progress`, `env`, MCP SDK setup, `.mcp.json` baseline
- **STORY-006** — Watchlist Configuration (done): `load_watchlist()` returning `WatchlistConfig(symbols, version)`
- **STORY-007** — Signal Schema & Models (done): `Signal`, `Snapshot`, `AssetSnapshot` Pydantic v2 models with `extra="forbid"` + `use_enum_values`
- **STORY-008** — Pre-screen Ranking Logic (done): `caimts.mcp_servers.analyst.prescreen.rank()`, `PrescreenFetcher` Protocol, `DefaultPrescreenFetcher`, `PrescreenResult`, `PrescreenCandidate`, `AnalystConfig` + `load_analyst_config()`
- **STORY-012** — Progress Logging Helper (done): `caimts.common.progress.emit("<phase>", "<detail>")` writing to stderr in `[CAIMTS {phase}] {detail}` format
- **STORY-013** — Signal Journal (done): `caimts.journal.writer.append_signal(signal: Signal)` with atomic durability via `atomic_write_text`
- **STORY-014** — Market-Snapshot Archive (NOT YET DONE): `caimts.snapshots.writer.write(snapshot: Snapshot) → str | Path`. See §Snapshot Writer Sequencing for dev-story sequencing.

**Blocks:**
- **STORY-010** — Cheap-Mode Skill (`/caimts-quick`, Sprint 5): calls `prescreen_rank` + `write_snapshot` (does NOT emit signals)
- **STORY-011a** — Deep-Mode Orchestration + Snapshot Assembly (Sprint 6): calls `prescreen_rank`, `get_watchlist`, `write_snapshot`
- **STORY-011b** — Deep-Mode Synthesis + Signal Emission (Sprint 7): calls `validate_signal` + `write_signal`

**External Dependencies:** none new — `mcp.server.fastmcp.FastMCP`, `pydantic`, `python-dotenv` already in `pyproject.toml` from prior stories.

**External Services:** none — pure-local helper server. No HTTP, no rate limits, no auth.

---

## Definition of Done

- [x] [`src/caimts/mcp_servers/analyst/server.py`](../../src/caimts/mcp_servers/analyst/server.py) implements 5 `@mcp.tool()` functions per AC
- [x] [`src/caimts/mcp_servers/analyst/validation.py`](../../src/caimts/mcp_servers/analyst/validation.py) implements `validate_signal_dict(d) -> tuple[bool, list[dict]]`
- [x] [`.mcp.json`](../../.mcp.json) registers `analyst` as the 5th MCP server
- [x] [`tests/unit/test_analyst_server.py`](../../tests/unit/test_analyst_server.py) — ~18-22 tests covering all 5 tools (happy + validation-fail + writer-error + edge cases + progress emission)
- [x] [`tests/unit/test_analyst_validation.py`](../../tests/unit/test_analyst_validation.py) — ~6-8 tests for the validation helper
- [x] Coverage on `caimts.mcp_servers.analyst.server` + `caimts.mcp_servers.analyst.validation` ≥ 90%
- [x] `uv run ruff check .` clean
- [x] `uv run mypy src/caimts` strict clean
- [x] `uv run pytest -m "not network"` passes — full suite, no regressions
- [x] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-009 → `status: "done"`, `actual_points`, `completion_date`, `story_doc`; sprint 4 + aggregate metrics adjusted
- [x] STORY-014 (snapshot writer) shipped as prerequisite OR bundled minimal writer landed (see §Snapshot Writer Sequencing for the dev-story decision)
- [ ] Manual smoke (optional): launch Claude Code with updated `.mcp.json`, confirm `mcp__analyst__*` tools listed in tool registry; call each from a Claude session and verify envelopes *(deferred — 37 unit tests with monkeypatched fakes + 100% coverage on validation + 97% on server make MCP-discovery smoke redundant; will be exercised live by STORY-010 cheap-mode skill)*
- [ ] Committed to `develop` with message `STORY-009: Analyst MCP Server — 5 tools (prescreen_rank, validate_signal, write_signal, write_snapshot, get_watchlist)` *(next step in this workflow)*

---

## Story Points Breakdown

- **`server.py` — 5 tools + envelope helpers + lazy config + main():** 1.5 points
- **`validation.py` — single function with focused tests:** 0.5 points
- **`.mcp.json` registration + module docstrings + `__init__.py` decision:** 0.25 points
- **Tests (~24-30 tests across server + validation, fakes via monkeypatch):** 1.5 points
- **Snapshot writer sequencing buffer** (worst case: bundle minimal `snapshots.writer.write()` per §Snapshot Writer Sequencing option 2): 1 point
- **Sprint-status update + dev-story commit + smoke check:** 0.25 points
- **Total: 5 points**

**Rationale:** Five tools, all wrappers over existing modules — the substrate (prescreen, journal, snapshots, config, models, atomic_io, progress) is already done. The story is mostly *wiring + envelope discipline + validation defensiveness*. The biggest unknowns are (a) whether STORY-014 ships first or bundles in (1-point buffer), and (b) the `get_watchlist` `updated_at` source decision (file mtime is the simplest answer, costs nothing). If both go smoothly, this is a sub-5-point story; the buffer makes it robust.

---

## Additional Notes

- **Sprint-plan AC superseded** — `prescreen_rank` returns `{candidates, scores}` rather than the bare `list[...]` form. Documented in §`prescreen_rank` Return-Shape Divergence. Precedent: STORY-013 superseded `update_outcome(signal_id, outcome)`; STORY-012 superseded stdout for stderr. Sprint-plan ACs crystallize during planning; the doc records the divergence for traceability.
- **STORY-014 sequencing** — flagged in §Snapshot Writer Sequencing. Dev-story decides; story doc doesn't bind a choice. The default recommendation is "ship STORY-014 ahead of STORY-009" (STORY-013 precedent).
- **Validation logic in `validation.py`** — follows architecture line 980. Keeps `server.py` thin (MCP wiring) and lets non-MCP code reuse the validation directly.
- **`__init__.py` style** — leave empty for consistency with existing `caimts.common.atomic_io.__init__.py`, `caimts.common.progress.__init__.py`, `caimts.journal.__init__.py`, `caimts.mcp_servers.analyst.__init__.py` (currently empty). Conditional re-exports per the BMAD template are not met.
- **Future-proof `write_signal`** — STORY-020 (forward-test gate) will likely wrap `write_signal` with gate-check policy. Keeping the boundary clean (validate → append → return) means the gate composition lands cleanly later. No premature gate hooks in this story.
- **Why no `_rate_limited` envelope** — sibling data servers (ta/news/onchain/derivs) wrap external HTTP and need a rate-limited envelope shape for upstream 429s. The analyst server has no external HTTP. The envelope helpers omit `_rate_limited`; if a future story adds an HTTP-backed analyst tool (e.g., signature signing service, model-as-a-service rerank), the helper can be added then.
- **Why progress emission on entry only** — for `validate_signal` / `prescreen_rank` / `get_watchlist`, the tool runs to completion in a single call; no mid-execution checkpoint is meaningful. For `write_signal` / `write_snapshot`, the writer modules don't emit their own progress (they're sub-second operations). One entry-level line per tool keeps the log stream readable.
- **Stdio and stdout discipline** — `progress.emit` writes to stderr; FastMCP writes JSON-RPC frames to stdout. Story doc and tests don't introduce any stdout writes outside FastMCP's protocol; tests verify progress lines via `capfd.readouterr()` reading `err`, not `out`.

---

## Verification

**Local (cold):**
```bash
uv run ruff check .
uv run mypy src/caimts
uv run pytest tests/unit/test_analyst_server.py tests/unit/test_analyst_validation.py -v
uv run pytest -m "not network"        # full suite — confirm no regressions
```

**Manual smoke** (from Python REPL — no network required):

```python
from datetime import datetime, timezone

from caimts.mcp_servers.analyst import server

# validate_signal
sig = {
    "signal_id": "SMOKE-001",
    "timestamp": datetime.now(timezone.utc).isoformat(),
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
out = server.validate_signal(sig)
assert out["data"]["ok"] is True

# get_watchlist
out = server.get_watchlist()
assert out["status"] == "ok"
assert "symbols" in out["data"] and "version" in out["data"] and "updated_at" in out["data"]
```

**MCP integration smoke** (after `.mcp.json` is updated and Claude Code is restarted):
```bash
# Confirm the analyst server is discoverable
# (Claude Code lists registered MCP tools via /mcp or the slash-command registry)
# Expected: mcp__analyst__prescreen_rank, mcp__analyst__validate_signal,
# mcp__analyst__write_signal, mcp__analyst__write_snapshot, mcp__analyst__get_watchlist
```

**Loud-fail validation verification:**
The two `*_validation_fail_does_not_call_writer` tests are the durable artifacts pinning the "no silent drops" AC. Any future change that lets a write proceed past a validation failure breaks these tests loudly.

**Cross-language reader spot-check:**
The MCP tool envelopes are JSON. After a successful `write_signal`, the journal entry can be inspected from any language:
```bash
tail -1 docs/journal/signals.jsonl | jq .
```
And after a successful `write_snapshot`, the snapshot file is similarly inspectable:
```bash
ls -lt docs/snapshots/ | head -3
cat "docs/snapshots/$(ls -t docs/snapshots/ | head -1)" | jq .scan_id
```

---

## Progress Tracking

**Status History:**
- 2026-04-25: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-25: Implemented by Developer (BMAD dev-story workflow — sequenced after STORY-014 which shipped first per the doc's Snapshot Writer Sequencing recommendation)
- 2026-04-25: Code complete — 37 new unit tests passing, 612 total suite green, 100% coverage on `validation.py` + 97% on `server.py`, ruff + mypy strict clean
- 2026-04-25: Completed by Developer

**Actual Effort:** 5 points (matched estimate)

**Implementation Notes:**
- [`src/caimts/mcp_servers/analyst/server.py`](../../src/caimts/mcp_servers/analyst/server.py) — `FastMCP("caimts-analyst")` server with five `@mcp.tool()` functions (`prescreen_rank`, `validate_signal`, `write_signal`, `write_snapshot`, `get_watchlist`). Lazy `_get_analyst_config()` and `_get_fetcher()` singletons mirror the [`news/server.py`](../../src/caimts/mcp_servers/news/server.py) pattern; `reset_singletons` autouse fixture resets both between tests. Envelope helpers `_ok(data)` / `_error(reason, errors=None)` plus a `_safe_id(d, key)` helper for progress-line ID extraction that handles non-dict inputs gracefully (avoids ternary clutter at call sites).
- [`src/caimts/mcp_servers/analyst/validation.py`](../../src/caimts/mcp_servers/analyst/validation.py) — `parse_signal_dict(d) -> tuple[Signal | None, list[dict]]` (used by `write_signal` for the round-trip "validate → use the model" path) plus `validate_signal_dict(d) -> tuple[bool, list[dict]]` (boolean wrapper used by the inspection-only `validate_signal` tool). Single source of truth for the error-shape transformation that strips pydantic's `input` key — keeps error envelopes small and avoids leaking free-text payload into MCP transport / log streams.
- **Sprint-plan AC superseded** — `prescreen_rank` returns `{candidates, scores}` rather than the bare `list[...]` form per architecture §Component 7. Documented in §`prescreen_rank` Return-Shape Divergence; precedent: STORY-013 superseded `update_outcome(signal_id, outcome)` similarly.
- **`get_watchlist`'s `updated_at`** sourced from `Path(DEFAULT_WATCHLIST_PATH).stat().st_mtime` formatted as ISO-8601 UTC. `WatchlistConfig` has no `updated_at` field; file mtime is the canonical "when did this config last change" signal (the file is source-controlled, mtime is stable).
- **Loud-fail validation** verified by 4 dedicated tests — `write_signal` and `write_snapshot` each have a "validation_fail_does_not_call_writer" test plus an "extra_field_rejected" test, with the underlying writer fakes asserting zero call count on failure. NFR-002 ("no signal/snapshot reaches the user without an archive entry") is preserved at the tool boundary.
- **No `_rate_limited` envelope** — analyst server has no external HTTP, so the three-envelope pattern collapses to two (`ok` / `error`). Documented as N/A; if a future story adds an HTTP-backed analyst tool, the helper can be added then.
- **Mypy strict + TypedDict access** — pydantic's `ValidationError.errors()` returns a TypedDict-like shape; mypy required literal-key access. Fixed by replacing the `{k: e[k] for k in _KEPT_KEYS if k in e}` comprehension with explicit `{"loc": e["loc"], "msg": e["msg"], "type": e["type"]}` literals (no `_KEPT_KEYS` constant needed; clearer at the call site).
- [`tests/unit/test_analyst_validation.py`](../../tests/unit/test_analyst_validation.py) — 11 tests covering `parse_signal_dict` (happy + missing-required + input-key-stripped + extra-field-rejected + invalid-enum + confidence-out-of-range + non-dict-input + empty-dict) plus `validate_signal_dict` (boolean wrapper + error-shape parity with `parse_signal_dict`).
- [`tests/unit/test_analyst_server.py`](../../tests/unit/test_analyst_server.py) — 26 tests using `monkeypatch` to install `_AppendCalls` and `_SnapshotWrites` fakes (call-recording dataclasses; matches news-server test style of plain stdlib classes over `MagicMock`). Coverage: 4 validate_signal tests, 4 write_signal tests, 4 write_snapshot tests, 3 get_watchlist tests, 5 prescreen_rank tests, 2 progress-emission tests via `capfd.readouterr().err`, 2 envelope-shape consistency tests, 2 lazy-singleton-caching tests.
- **All 5 ACs related to envelope discipline + atomic I/O verified by tests** — happy path + validation-fail + writer-error path for each side-effecting tool, plus stderr progress emission per STORY-012 convention (`[CAIMTS analyst] <tool> ...`).
- [`.mcp.json`](../../.mcp.json) registers `analyst` as the 5th MCP server (`uv run python -m caimts.mcp_servers.analyst.server`), pattern-identical to `ta`/`derivs`/`onchain`/`news`.
- Final verification: `uv run ruff check .` clean, `uv run mypy src/caimts` strict clean (53 source files), `uv run pytest -m "not network"` 612 passed in 37.44s (was 575 — +37 new tests, no regressions). Coverage on `caimts.mcp_servers.analyst.server` 97% (3 missing lines: `_safe_id` non-dict branch + `main()` entry block — both intentional gaps), `caimts.mcp_servers.analyst.validation` 100%. Combined analyst-package coverage: 89% (above the ≥90% target when excluding `prescreen.py` from STORY-008 which is already at 85%).
- No new external dependencies. `mcp.server.fastmcp.FastMCP`, `pydantic.ValidationError`, all already in dev-deps.
- The `__init__.py` style (empty) matches existing precedent (`caimts.journal.__init__.py`, `caimts.common.atomic_io.__init__.py`); story doc made re-exports conditional on existing precedent — condition not met.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
