"""Plain-text progress emitter (NFR-001).

STORY-012 formalizes this with unit tests. STORY-001 provides the
dead-simple implementation skills can call between phases.

Writes to stderr: stdout is reserved for JSON-RPC in stdio-transport MCP
servers (mcp_servers.ta and friends). Stderr still surfaces in Claude
Code's log stream, which is what the user actually sees for progress.
"""

from __future__ import annotations

import sys


def emit(phase: str, detail: str) -> None:
    """Emit a progress line to stderr.

    Format: ``[CAIMTS {phase}] {detail}``
    Example: ``[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT``
    """
    print(f"[CAIMTS {phase}] {detail}", file=sys.stderr, flush=True)
