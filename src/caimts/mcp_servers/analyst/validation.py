"""Signal-dict validation helpers (STORY-009).

Pure functions that wrap ``Signal.model_validate(...)`` in non-raising
shapes — the contracts the analyst MCP server's ``validate_signal`` and
``write_signal`` tools both consume.

The helpers live outside ``server.py`` so non-MCP code paths (future
dev-mode CLI tools, in-skill pre-flight checks) can call them directly
without paying the FastMCP / stdio cost. Architecture line 980 lists
``analyst/validation.py`` as a designed-in module file alongside
``server.py`` and ``prescreen.py``.

Pydantic's ``ValidationError.errors()`` includes the offending input
value in each error item; for a failed ``Signal`` validation the
``synthesis`` string (free-text trade rationale, possibly multi-KB) can
appear there. We strip ``input`` from each returned error for two
reasons:

1. Envelope-size discipline — error envelopes traverse the MCP transport
   and may be logged separately; large free-text payloads in error
   responses bloat logs unhelpfully.
2. Defense-in-depth — even though ``Signal`` payloads are git-public per
   architecture D1, error envelopes have a different audience (skill
   debugging output, not the durable journal).

Each returned error retains ``loc`` / ``msg`` / ``type`` — enough for
the caller to identify what failed without leaking the payload.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from caimts.common.models import Signal


def parse_signal_dict(
    signal_dict: Any,
) -> tuple[Signal | None, list[dict[str, Any]]]:
    """Parse + validate a dict against the Signal schema.

    Returns ``(signal, [])`` on success or ``(None, errors)`` where each
    ``errors`` item is the subset ``{loc, msg, type}`` of pydantic's
    error report. ``input`` is intentionally dropped (see module docstring).

    Never raises — non-pydantic exceptions (e.g., ``signal_dict`` is a
    string rather than a dict) are surfaced as a normal validation error
    by Pydantic, not propagated.
    """
    try:
        signal = Signal.model_validate(signal_dict)
    except ValidationError as exc:
        return None, [
            {"loc": e["loc"], "msg": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
    return signal, []


def validate_signal_dict(
    signal_dict: Any,
) -> tuple[bool, list[dict[str, Any]]]:
    """Boolean wrapper around ``parse_signal_dict``.

    ``validate_signal`` MCP tool wants the boolean form — whether the
    input is structurally valid — without the model itself. Same error
    shape as ``parse_signal_dict``.
    """
    signal, errors = parse_signal_dict(signal_dict)
    return signal is not None, errors
