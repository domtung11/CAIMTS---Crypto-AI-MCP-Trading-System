"""Plain-text progress emitter (NFR-001).

STORY-012 formalizes this with unit tests. STORY-001 provides the
dead-simple implementation skills can call between phases.
"""

from __future__ import annotations

import sys


def emit(phase: str, detail: str) -> None:
    """Emit a progress line to stdout.

    Format: ``[CAIMTS {phase}] {detail}``
    Example: ``[CAIMTS analyze/3-of-5] Fetching on-chain for ETH/USDT``
    """
    print(f"[CAIMTS {phase}] {detail}", file=sys.stdout, flush=True)
