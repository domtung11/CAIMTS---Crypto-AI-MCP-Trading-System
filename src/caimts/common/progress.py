"""Plain-text progress emitter (NFR-001).

Skills and MCP servers call ``emit(phase, detail)`` between major phases so
the user (and `caimts.common.progress`-aware viewers) can follow a long
``/caimts-analyze`` run instead of watching a silent black box.

Output goes to **stderr**, not stdout: stdio-transport MCP servers reserve
stdout for JSON-RPC frames, and any non-JSON write to stdout corrupts the
next tool response. Stderr is the only safe channel — Claude Code surfaces
it in its log stream, which is what the user actually sees as progress.

Format::

    [CAIMTS {phase}] {detail}

with a single trailing newline, ``flush=True`` so each line is visible
immediately. The function treats ``phase`` and ``detail`` as opaque text
— no escaping, no truncation, no newline sanitization. Callers that want
single-line output replace newlines themselves before calling.

Phase-naming convention
-----------------------

The ``phase`` string is opaque to ``emit()``, but callers across the
codebase follow these patterns so log streams stay scannable:

* MCP server tools — ``phase = "<server-name>"``
  e.g. ``emit("ta", "get_ohlcv BTC/USDT 4h limit=200")``
* Skill orchestration with step counter — ``phase = "<skill-id>/<n>-of-<total>"``
  e.g. ``emit("analyze/3-of-5", "Fetching on-chain for ETH/USDT")``
* Skill phase markers (no counter) — ``phase = "<skill-id>:<phase-name>"``
  e.g. ``emit("caimts-quick:prescreen", "ranking 30 symbols")``

These are conventions, not validated formats — extend if the project grows
new caller types. STORY-012 pins the format string and stream target with
unit tests; adjust the tests in lockstep with any future contract change.
"""

from __future__ import annotations

import sys

# Ensure stderr uses UTF-8 on all platforms.  On Windows, sys.stderr defaults
# to cp1252 / ASCII, which silently corrupts non-ASCII characters.  The
# reconfigure() call is a no-op if stderr is already UTF-8 (Linux / macOS).
sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]


def emit(phase: str, detail: str) -> None:
    """Emit a progress line to stderr.

    Format: ``[CAIMTS {phase}] {detail}`` with a single trailing newline,
    flushed immediately. Both ``phase`` and ``detail`` are passed through
    verbatim — no escaping, no sanitization.

    See the module docstring for the phase-naming convention used by MCP
    servers and skills.
    """
    print(f"[CAIMTS {phase}] {detail}", file=sys.stderr, flush=True)
