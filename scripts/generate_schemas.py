"""Regenerate JSON Schema files under docs/schemas/.

Usage:
    uv run python scripts/generate_schemas.py

Emits `docs/schemas/signal.schema.json` and `docs/schemas/snapshot.schema.json`
from the Pydantic models in `caimts.common.models`. Output is deterministic
(sorted keys, 2-space indent) so git diffs surface schema changes directly.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from caimts.common.atomic_io import atomic_write_json  # noqa: E402
from caimts.common.models import Signal, Snapshot  # noqa: E402

SCHEMA_DIR = PROJECT_ROOT / "docs" / "schemas"


def main() -> None:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)

    signal_path = SCHEMA_DIR / "signal.schema.json"
    snapshot_path = SCHEMA_DIR / "snapshot.schema.json"

    atomic_write_json(
        signal_path,
        Signal.model_json_schema(),
        indent=2,
        sort_keys=True,
    )
    atomic_write_json(
        snapshot_path,
        Snapshot.model_json_schema(),
        indent=2,
        sort_keys=True,
    )

    print(f"Wrote {signal_path.relative_to(PROJECT_ROOT)}")
    print(f"Wrote {snapshot_path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
