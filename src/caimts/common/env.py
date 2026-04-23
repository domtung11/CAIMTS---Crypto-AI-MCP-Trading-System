"""Load `.env` from the project root at import time.

MCP server subprocesses (spawned by Claude Code via `.mcp.json`) don't
inherit the user's shell `.env` by default, so clients that read secrets
via `os.environ` (Santiment, Alchemy, Reddit, ...) would see empty
strings and degrade to `auth_error` null-with-reason envelopes.

Importing this module calls `dotenv.load_dotenv()` which walks up from
the current working directory looking for a `.env` file and merges its
contents into `os.environ`. Idempotent — re-importing is a no-op after
the first call.

Convention: each MCP server's `server.py` imports this module once,
near the top, with a `# noqa: F401` suppression since the import is
purely for its side effect.
"""

from __future__ import annotations

from dotenv import load_dotenv

# `override=False` (the default) means shell-exported vars win over the
# .env file — correct behaviour for CI and test environments that want
# to inject alternate keys without editing the file on disk.
load_dotenv()
