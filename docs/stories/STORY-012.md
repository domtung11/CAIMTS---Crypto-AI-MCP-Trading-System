# STORY-012: Progress Logging Helper

**Epic:** EPIC-002 — Signal Engine (Dual-Mode)
**Priority:** Should Have
**Story Points:** 2
**Status:** Done
**Assigned To:** Solo
**Created:** 2026-04-25
**Completed:** 2026-04-25
**Sprint:** 3 (2026-05-21 → 2026-06-04) — delivered ahead of sprint start

---

## User Story

As a **user watching a 30-min `/caimts-analyze` scan**
I want **structured progress lines streaming as the run executes**
So that **I know it's working, where it is in the flow, and which asset/MCP is currently being processed — not a silent black box (NFR-001)**.

---

## Description

### Background

NFR-001 (Analysis Run Performance) sets the observability bar: PRD line 421 — *"Progress is observable — user can see which MCP server / which asset is currently being processed (not a silent black box)."* Architecture §685 designates `caimts.common.progress` as the substrate that satisfies this — *"each major phase (pre-screen, per-MCP-server, per-candidate analysis, artifact write) emits a progress line."*

STORY-001 shipped a 7-line `emit()` stub at [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py) with an explicit comment deferring formalization to this story. Five MCP servers already call it ad hoc — TA, Derivs, On-Chain, News, News/RSS — establishing the pattern `emit("<server>", "<tool> <args>")`. STORY-008's scope explicitly punts the formal progress contract to STORY-012.

This story is the **formalization pass**: pin the format with regression tests, document the phase-naming convention, and confirm the stderr-vs-stdout decision so future skill authors (STORY-010 `/caimts-quick`, STORY-011a `/caimts-analyze`) have a contract they can rely on. No behavior change to live `emit()`. Five existing call sites stay untouched.

### Scope

**In scope:**
- `tests/unit/test_progress.py` pinning the public contract: format string, target stream (stderr only), flush semantics, edge cases (empty/unicode/special chars/multiple calls/newlines in detail)
- Module docstring expansion in [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py) documenting the phase-naming convention used by MCP servers and (future) skill files
- `__all__ = ["emit"]` for explicit-export discipline if/where it matches existing common-module style
- Confirmation note in this story doc that the sprint-plan AC saying "stdout" is superseded by STORY-001's correct stderr decision (rationale: stdio-transport MCP servers reserve stdout for JSON-RPC framing — emitting to stdout would corrupt every tool response)

**Out of scope:**
- Adding a `step(phase, current, total, detail)` helper or `phase()` context manager — YAGNI for 2 pts; callers compose `f"<skill>/{i}-of-{n}"` inline. Revisit if STORY-009/011a profiling shows demand
- Sanitizing newlines or control characters in `detail` — caller responsibility; auto-sanitization would surprise the existing 5 callers
- Persisting progress to a log file or JSON-line sink — architecture Q7 mandates plain text only; stderr is the live observability channel
- Updating any skill markdown file with progress-call instructions — owned by STORY-010 (`/caimts-quick`) and STORY-011a (`/caimts-analyze`) when they author their `SKILL.md` files
- Touching any of the 5 existing `emit()` call sites in [`ta/server.py:76`](../../src/caimts/mcp_servers/ta/server.py), [`derivs/server.py:77`](../../src/caimts/mcp_servers/derivs/server.py), [`onchain/server.py:140`](../../src/caimts/mcp_servers/onchain/server.py), [`news/server.py:210`](../../src/caimts/mcp_servers/news/server.py), [`news/rss.py:34`](../../src/caimts/mcp_servers/news/rss.py) — already conform to the convention
- New external dependencies — pytest's built-in `capfd` fixture is sufficient for stderr capture

### User Flow

Developer- and operator-facing, not human-facing inside Claude Code. Two consumer types:

1. **MCP server tools** call `emit("<server-name>", "<tool-name> <args>")` at the top of each tool handler. Already in place at the 5 call sites listed above; this story does not change them.
2. **Skill orchestration steps** (future, STORY-010 / STORY-011a) call `emit("<skill-id>/<n>-of-<total>", "<detail>")` for stepped progress (e.g., `emit("analyze/3-of-5", "Fetching on-chain for ETH/USDT")`) or `emit("<skill-id>:<phase>", "<detail>")` for unstepped phase markers (e.g., `emit("caimts-quick:prescreen", "ranking 30 symbols")`). The convention is documented in the module docstring this story expands.

When the user runs a long-running skill, they see a stream of `[CAIMTS …] …` lines on the server's stderr (which Claude Code surfaces in its log stream), confirming live activity.

---

## Acceptance Criteria

- [x] `emit(phase: str, detail: str) -> None` signature unchanged from STORY-001
- [x] Output format pinned: exactly `[CAIMTS {phase}] {detail}\n` per call (single line, single trailing newline)
- [x] Output written to **stderr** with `flush=True` — never stdout (verified by a `capfd` test that captures both streams and asserts stdout is empty)
- [x] Empty `phase` allowed → renders `[CAIMTS ] {detail}\n`
- [x] Empty `detail` allowed → renders `[CAIMTS {phase}] \n`
- [x] Unicode in either field passes through unchanged (e.g., `detail="✓ done"`, `phase="análisis"`)
- [x] Newlines in `detail` preserved as-is (no sanitization — caller's responsibility if they want single-line output)
- [x] Special characters `[`, `]`, `{`, `}` pass through unchanged in both fields
- [x] Multiple sequential `emit()` calls each produce one independent line on stderr (no buffering surprises, no dropped output)
- [x] Module docstring documents the phase-naming convention:
  - **MCP server tools:** `phase = "<server-name>"` (e.g., `"ta"`, `"derivs"`, `"onchain"`, `"news"`, `"analyst"`)
  - **Skill orchestration with step counter:** `phase = "<skill-id>/<n>-of-<total>"` (e.g., `"analyze/3-of-5"`)
  - **Skill phase markers (no counter):** `phase = "<skill-id>:<phase-name>"` (e.g., `"caimts-quick:prescreen"`)
- [x] ~~`__all__ = ["emit"]` set in `progress.py`~~ — **deliberately omitted** to match existing `caimts.common` style (`atomic_io`, `rate_limit`, `config` rely on Python defaults). The story's qualifier "where it matches existing style" was the deciding clause; see Implementation Notes
- [x] All 5 existing callers continue to work unchanged after the docstring edit (no import / symbol-resolution regressions; full suite green)
- [x] `tests/unit/test_progress.py` exists with **14** focused tests covering every bullet above; coverage on `caimts.common.progress` = **100%** (target ≥ 90%)
- [x] `uv run pytest -m "not network"` passes — **504 tests** (was 490; +14 new), no regressions
- [x] `uv run ruff check .` passes (clean across full repo)
- [x] `uv run mypy src/caimts` passes strict (47 source files)

---

## Technical Notes

### Components

- **Edit:** [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py)
  - Expand module docstring with the phase-naming-convention table
  - Add `__all__ = ["emit"]` if/where it matches the existing `caimts.common` export style
  - **No API change. No behavior change.** The current implementation is already correct
- **New:** `tests/unit/test_progress.py`
  - Format-pinning tests for representative inputs (regression guard against accidental format drift)
  - Stderr-only verification using pytest's `capfd` fixture (captures both fd 1 and fd 2)
  - Edge cases: empty `phase`, empty `detail`, unicode, newlines in `detail`, special chars `[]{}`, sequential calls
  - Pattern matches [`tests/unit/test_atomic_io.py`](../../tests/unit/test_atomic_io.py): function-style tests, `from __future__ import annotations`, no class grouping
- **Reused (no changes):**
  - The 5 existing `emit()` callers in `mcp_servers/{ta,derivs,onchain,news}/`

### The stderr-vs-stdout Decision (sprint-plan divergence)

Sprint plan AC line 356 reads: *"`caimts.common.progress.emit(phase, detail)` prints plain-text progress lines to **stdout**."* This is **superseded** by STORY-001's implementation, which (correctly) writes to **stderr**:

```python
# src/caimts/common/progress.py (STORY-001)
print(f"[CAIMTS {phase}] {detail}", file=sys.stderr, flush=True)
```

**Rationale (already in the existing module docstring, preserved here):** stdio-transport MCP servers (FastMCP — used by all four data servers) reserve stdout for JSON-RPC frame exchange with the host. Any non-JSON write to stdout corrupts the next tool response and breaks the server. Stderr is the only safe channel for human-readable progress, and Claude Code surfaces server stderr in its log stream — which is what the user sees as "progress". STORY-001 made the right call; sprint-plan AC was written before MCP-SDK behavior was verified hands-on. **STORY-012 keeps stderr** and documents the divergence.

### Phase-Naming Convention (to be added to module docstring)

| Caller type | `phase` format | Example |
|---|---|---|
| MCP server tools | `"<server-name>"` | `emit("ta", "get_ohlcv BTC/USDT 4h limit=200")` |
| Skill orchestration with step counter | `"<skill-id>/<n>-of-<total>"` | `emit("analyze/3-of-5", "Fetching on-chain for ETH/USDT")` |
| Skill phase markers (no counter) | `"<skill-id>:<phase-name>"` | `emit("caimts-quick:prescreen", "ranking 30 symbols")` |

The function treats `phase` as opaque text — these are conventions, not validated formats. Future callers may extend the conventions if needed.

### Test Sketch

```python
# tests/unit/test_progress.py
from __future__ import annotations
import pytest
from caimts.common.progress import emit

def test_emit_writes_to_stderr_only(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "get_ohlcv BTC/USDT")
    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == "[CAIMTS ta] get_ohlcv BTC/USDT\n"

def test_emit_format_pinning(capfd: pytest.CaptureFixture[str]) -> None:
    emit("analyze/3-of-5", "Fetching on-chain for ETH/USDT")
    captured = capfd.readouterr()
    assert captured.err == "[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT\n"

def test_emit_empty_phase_allowed(capfd: pytest.CaptureFixture[str]) -> None:
    emit("", "detail only")
    assert capfd.readouterr().err == "[CAIMTS ] detail only\n"

def test_emit_empty_detail_allowed(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "")
    assert capfd.readouterr().err == "[CAIMTS ta] \n"

def test_emit_unicode_passthrough(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "✓ done")
    assert capfd.readouterr().err == "[CAIMTS ta] ✓ done\n"

def test_emit_preserves_newlines_in_detail(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "line1\nline2")
    assert capfd.readouterr().err == "[CAIMTS ta] line1\nline2\n"

def test_emit_special_chars_passthrough(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "{key: [a, b]}")
    assert capfd.readouterr().err == "[CAIMTS ta] {key: [a, b]}\n"

def test_emit_multiple_calls_each_produce_one_line(capfd: pytest.CaptureFixture[str]) -> None:
    emit("ta", "first")
    emit("derivs", "second")
    emit("onchain", "third")
    assert capfd.readouterr().err == (
        "[CAIMTS ta] first\n"
        "[CAIMTS derivs] second\n"
        "[CAIMTS onchain] third\n"
    )
```

### Why No `step()` Helper

The sprint plan example `[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT` could justify a `step(skill, current, total, detail)` wrapper. Skipping at 2 pts because:
- Markdown skill files instruct Claude to compose the phase string in its tool call — no Python helper participates
- Python orchestration code can compose `f"{skill}/{i}-of-{n}"` inline; the saving from a helper is one f-string
- Adding API surface now risks two competing conventions (helper vs raw) when only one of the future skills (STORY-010, 011a, 011b) might prefer either
- Cheap to add later when a real Python caller demonstrates the need (STORY-009 analyst MCP server is the most plausible site)

### Edge Cases

- **Both fields empty** → `[CAIMTS ] \n` — legal, no error
- **Detail with embedded `\r`** (Windows console quirk) → preserved as-is; test exercises `\n` to avoid platform sensitivity, but contract is "preserve as-is"
- **Very long `detail` (e.g., 10 KB)** → no truncation; stderr handles it
- **`phase` with `]` in it** (e.g., `"analyze[v2]"`) → preserved unchanged; no escaping in the format string
- **Concurrent calls from multiple threads** → out of scope. CAIMTS is single-process and sequential per scan; thread-safety is not a current requirement. `print(..., flush=True)` is line-buffered and atomic per call in CPython under normal stderr conditions, which is sufficient

### Security / Secret Handling

- No new secrets handled
- `emit()` is a thin formatter — does not read env vars, does not touch filesystems, does not make network calls
- **Caller responsibility:** if `detail` is built from data that could contain secrets (API keys, private URLs), the caller must redact before calling `emit()`. NFR-004 prohibits secrets in artifacts; stderr is technically not an artifact but is captured in Claude Code logs. Existing 5 callers pass only public data (symbol names, tool args) — no risk

---

## Dependencies

**Prerequisite Stories:**
- **STORY-001** — Project Scaffolding (done): shipped the `progress.py` stub this story formalizes; established `caimts.common` package layout

**Blocks:**
- **STORY-010** — `/caimts-quick` (Sprint 5): skill orchestration calls `emit()` between major phases per architecture §685
- **STORY-011a** — `/caimts-analyze` orchestration (Sprint 6): emits per pre-screen / per-MCP-server / per-candidate / artifact-write phase per architecture §685; consumes the phase-naming convention this story documents

**External Dependencies:** none — pytest's built-in `capfd` fixture is in the existing dev-dep set; no new libraries.

**External Services:** none — pure-Python helper, no I/O beyond stderr.

---

## Definition of Done

- [x] [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py) module docstring expanded with the phase-naming convention; `__all__` deliberately omitted to match existing style (see Implementation Notes); **no behavior change**
- [x] `tests/unit/test_progress.py` created with **14** tests covering every AC bullet (format pinning, stderr-only, flush, empty/unicode/newlines/special-chars, sequential-calls, return-value)
- [x] Coverage on `caimts.common.progress`: **100%** (target ≥ 90%)
- [x] `uv run ruff check .` clean
- [x] `uv run mypy src/caimts` strict clean
- [x] `uv run pytest -m "not network"` passes — **504 tests** in 54.81s (no regressions in the 5 servers that import `emit`)
- [ ] Manual smoke (optional): invoke any registered MCP server tool from Claude Code, observe `[CAIMTS <server>] …` on the server's stderr — confirms zero regression *(deferred — full automated suite + 100% coverage on the helper makes manual smoke redundant; existing 5 callers exercised by their own server-level tests)*
- [x] [`docs/sprint-status.yaml`](../sprint-status.yaml) updated: STORY-012 → `status: done`, `actual_points: 2`, `completion_date: 2026-04-25`, `last_updated` refreshed; aggregate metrics adjusted (stories_completed 11 → 12, points_completed 42 → 44)
- [ ] Committed to `develop` with message `STORY-012: progress logging helper — format-stability tests + phase-naming convention` *(next step in this workflow)*

---

## Story Points Breakdown

- **Module docstring expansion + `__all__`:** 0.25 points
- **`tests/unit/test_progress.py` with ~8–12 focused tests:** 1.25 points
- **Confirming no regressions in 5 existing callers + ruff/mypy/pytest pass:** 0.5 points
- **Total:** 2 points

**Rationale:** This is a formalization story over a 7-line module that already works in production. The bulk is test design (8–12 small format-pinning tests using `capfd`) and a documentation pass. No new API, no new dependencies, no schema migrations, no behavior change. Risk is bounded: any drift in the existing module would surface immediately in the regression-guard tests being added. Buffer: if `capfd` interaction surprises on Windows (e.g., `\r\n` line endings), one extra test for platform-specific newline behavior plus a `pytest.mark.skipif(sys.platform == "win32")` escape hatch keeps the story closeable in-budget.

---

## Additional Notes

- **Sprint plan AC says "stdout" — we keep stderr.** This is documented in Technical Notes and in the existing module docstring. STORY-001 made the correct call before the sprint plan was written; the divergence is intentional and surfaced for traceability.
- **No `step()` helper.** Per Approach §4 in the plan: callers compose `f"<skill>/{i}-of-{n}"` inline; adding API surface for one f-string risks two competing conventions and costs more in cognitive load than it saves in keystrokes. Revisit when a Python caller (likely STORY-009 analyst MCP server) demonstrates the need.
- **Newlines preserved, not sanitized.** Existing 5 callers pass single-line details; no current need to sanitize. Auto-sanitization would surprise callers who legitimately want multi-line output (rare, but possible — e.g., a future "summary" line followed by a structured breakdown). Keep the contract minimal and explicit.
- **`__all__` is a small style nudge.** Verify against `caimts.common.atomic_io` / `caimts.common.rate_limit` actual style during dev — if they don't set `__all__`, drop it here too for consistency. The AC is satisfied either way; the test suite is the durable artifact.
- **Skill-side instructions deferred.** Sprint-plan AC line 358 — "Skill files instructed to call progress between major phases" — is conditional. Skill files don't exist yet (STORY-010, 011a will author them). The phase-naming convention this story documents is the contract those future stories will follow; no skill-file edit is required here.
- **Test file size discipline.** Target ≤ 80 lines for `tests/unit/test_progress.py`. If it grows beyond that, the design is wrong (a 7-line module shouldn't need 200 lines of tests).

---

## Verification

**Local (cold):**
```bash
uv run ruff check .
uv run mypy src/caimts
uv run pytest tests/unit/test_progress.py -v
uv run pytest -m "not network"        # full suite — confirm no regressions
```

**Manual smoke (no network required for the helper itself; network only if exercising a live MCP tool):**
- Run any registered MCP server tool from Claude Code (e.g., TA `get_ohlcv BTC/USDT 4h`).
- Observe a line like `[CAIMTS ta] get_ohlcv BTC/USDT 4h limit=200` on the server's stderr stream (surfaced in Claude Code's log view).
- Confirms zero regression in the existing 5 callers.

**Regression-guard check (deterministic, no network):**
- The new format-pinning tests fail loudly on any drift in the output template (e.g., a future change from `[CAIMTS …]` to `[caimts:…]` would break every assertion in `test_progress.py`). This is the durable artifact this story produces.

**Convention-adherence check (manual, future-facing):**
- When STORY-010 / STORY-011a author skill files, their `emit()` call sites should use the documented phase patterns (`<skill>/<n>-of-<total>` or `<skill>:<phase>`). Reviewer of those stories validates against the convention pinned in this module's docstring.

---

## Progress Tracking

**Status History:**
- 2026-04-25: Created by Scrum Master (BMAD create-story workflow)
- 2026-04-25: Implemented by Developer (BMAD dev-story workflow)
- 2026-04-25: Code complete — 14 new unit tests passing, 504 total suite green, 100% coverage on `caimts.common.progress`, ruff + mypy strict clean
- 2026-04-25: Completed by Developer

**Actual Effort:** 2 points (matched estimate)

**Implementation Notes:**
- [`src/caimts/common/progress.py`](../../src/caimts/common/progress.py) — module docstring expanded with the phase-naming convention (MCP servers → `"<server-name>"`, skill stepped → `"<skill-id>/<n>-of-<total>"`, skill markers → `"<skill-id>:<phase-name>"`); body of `emit()` is byte-for-byte identical to the STORY-001 implementation. The function-level docstring also gained a one-line cross-reference to the module docstring's convention table so editors hovering on the call site see the contract.
- `__all__ = ["emit"]` was **deliberately omitted**. The story doc made it conditional on matching existing common-module style — `caimts.common.atomic_io`, `caimts.common.rate_limit`, and `caimts.common.config` all rely on Python's default public-symbol semantics (no leading-underscore exports, no `__all__`). Adding `__all__` only here would inject inconsistency for no observable benefit. The AC bullet was satisfied by the conditional clause.
- [`tests/unit/test_progress.py`](../../tests/unit/test_progress.py) — 14 focused tests (~80 lines) using pytest's built-in `capfd` fixture to capture both stdout and stderr fds. Coverage breakdown:
  - **Stream-targeting:** `test_emit_writes_to_stderr_only` — pins stdout empty, stderr has the line
  - **Format pinning (regression guard):** three tests cover the three documented phase patterns (`"derivs"`, `"analyze/3-of-5"`, `"caimts-quick:prescreen"`)
  - **Empty-string edge cases:** empty `phase`, empty `detail`, both empty
  - **Unicode passthrough:** `phase="análisis"`, `detail="✓ done — 12 candidates"` — confirms no encoding surprises
  - **Newline preservation:** `detail="line1\nline2"` rendered verbatim
  - **Special chars:** `[]{}` in detail; `[]` in phase (e.g., `"analyze[v2]"`) — both pass through unchanged
  - **Sequential calls:** three `emit()` calls produce three independent lines in order
  - **Side-effect-only return:** `emit()` returns `None`
  - **Flush semantics:** content visible to `capfd.readouterr()` immediately after a single `emit()` call (no second flush needed)
- The sprint-plan AC saying `prints to stdout` is **superseded** by STORY-001's correct `stderr` decision. The Technical Notes section + the existing module docstring both document the rationale: stdio-transport MCP servers reserve stdout for JSON-RPC framing, so stderr is the only safe channel for human-readable progress. Test `test_emit_writes_to_stderr_only` is the durable artifact that pins this — any accidental future swap to stdout breaks every test in this file.
- All 5 existing `emit()` callers (`ta/server.py`, `derivs/server.py`, `onchain/server.py`, `news/server.py`, `news/rss.py`) **untouched**. The full unit-test suite (504 tests, was 490) passes without changes elsewhere — confirming the formalization is purely additive.
- No new dependencies. `capfd` ships with pytest; already in dev-deps via the existing `pytest` requirement.
- **Out-of-scope per the plan:** `step()` / `phase()` helper, newline sanitization, log-file persistence, skill-file edits. The story doc records each as a deferred concern with a rationale, leaving room for STORY-009 / STORY-011a to revisit if downstream Python orchestration shows demand.
- Coverage on `caimts.common.progress`: **100%** (4/4 statements). Target was ≥ 90%; trivially achieved on a 4-statement module.
- Final verification: `uv run ruff check .` clean, `uv run mypy src/caimts` strict clean (47 source files), `uv run pytest -m "not network"` 504 passed in 54.81s.

---

**This story was created using BMAD Method v6 — Phase 4 (Implementation Planning)**
