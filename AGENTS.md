# CAIMTS - Crypto AI MCP Trading System

## Build / Lint / Test Commands
- Install: `uv sync`
- Tests: `uv run pytest -q`
- Tests with coverage: `uv run pytest --cov=src/caimts --cov-report=term`
- Network tests: `uv run pytest -m network`
- Lint: `uv run ruff check .`
- Format check: `uv run ruff format --check .`
- Typecheck: `uv run mypy`
- Run all checks in order: `uv run ruff check .`; `uv run ruff format --check .`; `uv run mypy`; `uv run pytest -q`

## Project Structure
- `src/caimts/` — Main package
  - `common/` — Shared models (pydantic), config, rate limiting (TokenBucket), atomic I/O, progress emitter
  - `mcp_servers/` — 5 MCP servers: ta (Binance/ccxt), derivs (Binance Futures), onchain (DeFiLlama + CoinMetrics), news (RSS + Reddit), analyst (prescreen + journal + snapshot)
  - `journal/` — Signal journal writer/reader (JSONL with atomic writes)
  - `snapshots/` — Market snapshot archive writer/reader
  - `dashboard/` — Streamlit dashboard (future)
  - `outcomes/` — Outcome capture (future)
  - `validation/` — Signal validation
- `docs/` — BMAD workflow docs, stories, architecture, sprint plans, snapshots
- `tests/` — pytest test suite (unit/ + network integration)
- `config/` — Watchlist and analyst configuration YAML
- `scripts/` — Utility scripts

## BMAD Workflow
This project follows the BMAD Method development methodology. Sprint tracking in `docs/sprint-status.yaml`. Workflow status in `docs/bmm-workflow-status.yaml`.
Current status: STORY-011a in-progress (deep-mode orchestration skill). Total: 16 stories done, 1 in-progress, 8 remaining.

## Code Conventions
- Python 3.12+, strict mypy, ruff linting (line-length 100, select E,F,W,I,B,UP,N,SIM)
- pydantic v2 models with `extra="forbid"` — field name mismatches fail loud
- All MCP tools return envelope dicts: `{"status": "ok", "data": ...}` or `{"status": "error", "reason": "..."}`
- Errors surface immediately — no silent swallowing, no retry loops
- Null-with-reason pattern for unavailable data (each tool populated with `{"<tool>": <data|None>, "<tool>_reason": <str|None>}`)
- Project skills in `.claude/skills/caimts-analyze/SKILL.md` and `.claude/skills/caimts-quick/SKILL.md`
- Global BMAD skills at `~/.claude/skills/bmad/`

## MCP Tool Naming (OpenCode vs Claude Code)
SKILL.md files reference Claude Code MCP tools as `mcp__<server>__<tool>` (e.g., `mcp__ta__get_market_summary`).
In OpenCode, MCP tools use `<server>__<tool>` prefixing (e.g., `ta__get_market_summary`).
When executing skills, map MCP tool names between conventions — the tool name suffix is identical.
