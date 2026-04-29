"""Analyst-side helpers as MCP tools (STORY-009 — 5th MCP server).

Exposes five tools backed by existing modules — no new business logic
in this server, only MCP wiring + envelope discipline + validation
defensiveness:

- ``prescreen_rank(watchlist?, top_n?)`` — wraps ``prescreen.rank()``
  (STORY-008); resolves omitted args from config.
- ``validate_signal(signal_dict)`` — pure-validation via pydantic; never
  raises, returns ``{ok, errors}`` data.
- ``write_signal(signal_dict)`` — validates, then ``journal.writer.append_signal``
  (STORY-013). Loud-fail on validation failure (no silent drops per NFR-002).
- ``write_snapshot(snapshot_dict)`` — validates, then ``snapshots.writer.write``
  (STORY-014). Same loud-fail policy.
- ``get_watchlist()`` — wraps ``config.load_watchlist()`` (STORY-006);
  ``updated_at`` derived from the watchlist file's mtime in UTC ISO-8601.

Envelope shapes (no ``rate_limited`` — this server has no external HTTP):

- success:           ``{"status": "ok", "data": ...}``
- validation failure:``{"status": "error", "reason": "validation_failed", "errors": [...]}``
- I/O / config error:``{"status": "error", "reason": "<exc-class>"}``
- watchlist missing: ``{"status": "error", "reason": "watchlist_config_missing"}``

Per architecture Q2, this is the unified MCP surface for analyst-side
side effects — skills (cheap-mode + deep-mode) call these tools rather
than importing the underlying modules directly, so all writes are
traceable through stdio MCP frames.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

import caimts.common.env  # noqa: F401 — side effect: load .env into os.environ
from caimts.common.config import (
    DEFAULT_WATCHLIST_PATH,
    AnalystConfig,
    load_analyst_config,
    load_watchlist,
)
from caimts.common.models import Snapshot
from caimts.common.progress import emit
from caimts.journal import writer as journal_writer
from caimts.mcp_servers.analyst import validation
from caimts.mcp_servers.analyst.prescreen import (
    DefaultPrescreenFetcher,
    PrescreenFetcher,
    rank,
)
from caimts.snapshots import writer as snapshots_writer
from caimts.snapshots.assembler import assemble_snapshot_dict

mcp = FastMCP("caimts-analyst")

_analyst_config: AnalystConfig | None = None
_fetcher: PrescreenFetcher | None = None


# ---------- shared helpers ------------------------------------------------


def _get_analyst_config() -> AnalystConfig:
    """Return the lazily-loaded analyst config.

    Cached because each ``prescreen_rank`` call would otherwise re-parse
    ``config/analyst.yaml``. Tests reset via the ``reset_singletons``
    fixture (matches ``news/server.py`` pattern).
    """
    global _analyst_config
    if _analyst_config is None:
        _analyst_config = load_analyst_config()
    return _analyst_config


def _get_fetcher() -> PrescreenFetcher:
    """Return the lazily-constructed pre-screen fetcher.

    Caching matters: ``DefaultPrescreenFetcher`` instantiates
    ``BinanceClient`` + ``BinanceFuturesClient`` (ccxt connection
    pools), so reusing across calls within a single server lifetime
    avoids per-call setup. Tests install fakes via monkeypatch.
    """
    global _fetcher
    if _fetcher is None:
        _fetcher = DefaultPrescreenFetcher()
    return _fetcher


def _ok(data: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data}


def _error(reason: str, errors: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": "error", "reason": reason}
    if errors is not None:
        payload["errors"] = errors
    return payload


def _safe_id(d: Any, key: str) -> str:
    """Pull an ``id``-like field from a possibly-malformed input for progress."""
    if isinstance(d, dict):
        return str(d.get(key, "<missing>"))
    return "<not-a-dict>"


# ---------- tools ----------------------------------------------------------


@mcp.tool()
def prescreen_rank(
    watchlist: list[str] | None = None,
    top_n: int | None = None,
) -> dict[str, Any]:
    """Score the watchlist deterministically and return the top-N candidates.

    When ``watchlist`` is omitted, loads ``config/watchlist.yaml`` and
    uses its resolved symbol list. When ``top_n`` is omitted, the
    underlying ``prescreen.rank`` falls back to
    ``config.prescreen.top_n``.

    Returns ``{candidates: [{symbol, score, reason}], scores: {symbol: score}}``
    — superset of the sprint-plan AC ``list[{symbol, score, reason}]`` and
    architecture ``{candidates, scores}``. ``scores`` covers every
    deduped watchlist member (used by ``Snapshot.prescreen_scores`` in
    STORY-011a snapshot assembly).
    """
    emit(
        "analyst",
        f"prescreen_rank watchlist_len={len(watchlist) if watchlist else 'auto'} top_n={top_n}",
    )
    try:
        if watchlist is None:
            watchlist = load_watchlist().symbols
        cfg = _get_analyst_config()
        result = rank(watchlist, top_n=top_n, fetcher=_get_fetcher(), config=cfg)
    except ValueError as exc:
        return _error(f"value_error:{str(exc)[:200]}")
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok(
        {
            "candidates": [
                {"symbol": c.symbol, "score": c.score, "reason": c.reason}
                for c in result.candidates
            ],
            "scores": dict(result.scores),
        }
    )


@mcp.tool()
def validate_signal(signal_dict: dict[str, Any]) -> dict[str, Any]:
    """Validate a signal dict against the Signal schema.

    Pure inspection — no I/O, no side effects. Returns
    ``{ok: True}`` on success or ``{ok: False, errors: [...]}`` on
    pydantic validation failure (each error item ``{loc, msg, type}``).
    The outer envelope is always ``status: "ok"`` because "ran the
    validator and got a result" is itself a successful tool run; the
    inner ``ok`` reflects whether the *input* validated.
    """
    emit("analyst", f"validate_signal signal_id={_safe_id(signal_dict, 'signal_id')}")
    ok, errors = validation.validate_signal_dict(signal_dict)
    if ok:
        return _ok({"ok": True})
    return _ok({"ok": False, "errors": errors})


@mcp.tool()
def write_signal(signal_dict: dict[str, Any]) -> dict[str, Any]:
    """Validate then atomically append a signal to the journal.

    Loud-fail on validation: if the dict doesn't parse as a ``Signal``,
    returns an error envelope WITHOUT calling the journal writer (no
    silent drops per NFR-002). On a successful append, returns
    ``{signal_id}`` so the calling skill can surface it in chat.

    Re-validates rather than trusting an upstream ``validate_signal``
    call — defense in depth. Validation cost is negligible compared to
    the journal write.
    """
    emit("analyst", f"write_signal signal_id={_safe_id(signal_dict, 'signal_id')}")
    signal, errors = validation.parse_signal_dict(signal_dict)
    if signal is None:
        return _error("validation_failed", errors=errors)
    try:
        journal_writer.append_signal(signal)
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({"signal_id": signal.signal_id})


@mcp.tool()
def write_snapshot(snapshot_dict: dict[str, Any]) -> dict[str, Any]:
    """Validate then atomically write a snapshot to the archive.

    Loud-fail on validation per the same policy as ``write_signal``.
    On success, calls ``snapshots.writer.write(snapshot)`` and returns
    the resolved ``{path}`` so the calling skill can echo the location
    in chat.
    """
    emit("analyst", f"write_snapshot scan_id={_safe_id(snapshot_dict, 'scan_id')}")
    try:
        snapshot = Snapshot.model_validate(snapshot_dict)
    except ValidationError as exc:
        errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return _error("validation_failed", errors=errors)
    try:
        path = snapshots_writer.write(snapshot)
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok({"path": str(path)})


@mcp.tool()
def assemble_and_write(
    scan_id: str,
    mode: str,
    timestamp: str,
    duration_seconds: float,
    watchlist: list[str],
    watchlist_version: str,
    prescreen_scores: dict[str, float],
    candidates: list[str],
    per_asset: dict[str, dict[str, Any]],
    market_pulse_summary: str | None = None,
) -> dict[str, Any]:
    """Assemble and atomically write a deep-mode snapshot in one call.

    Combines what would otherwise be two separate steps (``assemble_snapshot_dict``
    + ``write_snapshot``) into a single MCP tool.  The caller provides the
    already-assembled ``per_asset`` dict (one entry per candidate, each with
    ``ta`` / ``onchain`` / ``derivatives`` / ``news_sentiment`` panels) and
    the top-level metadata collected during Phases 1–4.

    The ``assemble_snapshot_dict`` step is still run internally so the caller
    benefits from field-discipline enforcement (``signals_generated`` always
    ``[]``, ``run_metadata`` populated, ``liquidations`` always null-with-reason,
    etc.) without having to import the assembler manually.

    Returns ``{path}`` on success; ``{errors: [...]}`` on validation failure.
    """
    emit(
        "analyst",
        f"assemble_and_write scan_id={scan_id[:8] if len(scan_id) >= 8 else scan_id} "
        f"mode={mode} candidates={len(candidates)}",
    )

    snapshot_dict = assemble_snapshot_dict(
        scan_id=scan_id,
        mode=mode,
        timestamp=timestamp,
        duration_seconds=duration_seconds,
        watchlist=watchlist,
        watchlist_version=watchlist_version,
        prescreen_scores=prescreen_scores,
        candidates=candidates,
        per_asset=per_asset,
        market_pulse_summary=market_pulse_summary,
    )

    try:
        snapshot = Snapshot.model_validate(snapshot_dict)
    except ValidationError as exc:
        errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return _error("validation_failed", errors=errors)

    try:
        path = snapshots_writer.write(snapshot)
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)

    return _ok({"path": str(path)})


@mcp.tool()
def get_watchlist() -> dict[str, Any]:
    """Return the resolved watchlist with version + last-modified timestamp.

    ``symbols`` and ``version`` come from ``WatchlistConfig``;
    ``updated_at`` is the watchlist file's mtime formatted as ISO-8601
    UTC. ``WatchlistConfig`` itself has no ``updated_at`` field — the
    file mtime is the canonical "when did this watchlist last change"
    signal (the file is source-controlled, so mtime is stable).

    Returns ``{status: "error", reason: "watchlist_config_missing"}``
    when the YAML file is absent (skill can fall back gracefully).
    """
    emit("analyst", "get_watchlist")
    try:
        wl = load_watchlist()
        mtime = Path(DEFAULT_WATCHLIST_PATH).stat().st_mtime
        updated_at = datetime.fromtimestamp(mtime, tz=UTC).isoformat()
    except FileNotFoundError:
        return _error("watchlist_config_missing")
    except Exception as exc:  # noqa: BLE001
        return _error(type(exc).__name__)
    return _ok(
        {
            "symbols": wl.symbols,
            "version": wl.version,
            "updated_at": updated_at,
        }
    )


def main() -> None:
    """Run the stdio MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
