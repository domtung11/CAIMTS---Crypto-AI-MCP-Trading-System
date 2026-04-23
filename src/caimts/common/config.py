"""Config loaders.

STORY-001: minimal watchlist loader returning symbols + version hash.
STORY-006 will add top-N preset, include/exclude filters, and validation.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict


class WatchlistConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbols: list[str]
    version: str


DEFAULT_WATCHLIST_PATH = Path("config/watchlist.yaml")


def _hash_symbols(symbols: list[str]) -> str:
    normalized = "|".join(sorted(symbols))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def load_watchlist(path: Path | str = DEFAULT_WATCHLIST_PATH) -> WatchlistConfig:
    """Load a watchlist YAML file.

    Returns a WatchlistConfig with a stable, content-addressable `version`
    derived from the sorted symbol list (so snapshot metadata can record
    which watchlist produced it — per FR-005).
    """
    p = Path(path)
    with p.open(encoding="utf-8") as f:
        raw: Any = yaml.safe_load(f)

    if not isinstance(raw, dict) or "symbols" not in raw:
        raise ValueError(f"Watchlist file {p} must define a 'symbols' list")

    symbols_raw = raw["symbols"]
    if not isinstance(symbols_raw, list) or not all(isinstance(s, str) for s in symbols_raw):
        raise ValueError(f"'symbols' in {p} must be a list of strings")

    symbols: list[str] = list(symbols_raw)
    return WatchlistConfig(symbols=symbols, version=_hash_symbols(symbols))
