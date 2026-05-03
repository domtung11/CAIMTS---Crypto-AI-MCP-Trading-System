# CAIMTS — Crypto AI MCP Trading System

On-demand, AI-assisted crypto swing-trading signal generator powered by multi-source data exposed through Python MCP servers.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│               Claude Code / OpenCode                    │
│                                                         │
│   /caimts-quick (pulse)     /caimts-analyze (deep)      │
└───────┬───────┬───────┬───────┬─────────────────────────┘
        │       │       │       │
   ┌────┴───┐ ┌─┴───┐ ┌─┴─────┐ ┌─┴───┐
    │   TA   │ │Deriv│ │Onchain│ │News │
    │ 4 tools│ │4    │ │6 tools│ │3    │   ← 5 MCP servers (23 tools)
   └────┬───┘ └──┬──┘ └───┬───┘ └──┬──┘
        │        │        │        │
   Binance   Binance   CoinMet   RSS
   spot      Futures   Alchemy   Reddit
                       DeFiLlama Fear&Greed
                                │
                       ┌────────┴────────┐
                       │ Analyst Server  │  prescreen · validate
                       │ write_signal    │  write_snapshot
                       └────────┬────────┘
                                │
                   ┌────────────┴───────────┐
                   ▼                        ▼
            journal/ (JSONL)         snapshots/ (JSON)
```

## Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)** — package manager
- **Claude Code** or **OpenCode** — AI coding assistant
- Optional API keys (copy `.env.example` to `.env`):
  - `ALCHEMY_API_KEY` — exchange flows, whale activity
  - `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` — social sentiment

Everything else runs keyless (Binance, CoinMetrics Community, DeFiLlama, RSS feeds, Fear & Greed Index).

## Quick Start

```bash
# 1. Clone the repo
git clone <repo-url> caimts
cd caimts

# 2. Install dependencies
uv sync

# 3. Configure environment (optional — most features work without API keys)
cp .env.example .env
# Edit .env with your keys if you have them

# 4. Verify everything works
uv run pytest -q

# 5. Open in Claude Code / OpenCode and run your first scan
#    Type: /caimts-quick
```

## Usage

Two slash commands, two modes:

| Command | Mode | What it does | Token cost |
|---------|------|-------------|------------|
| `/caimts-quick` | Cheap | Ranks the watchlist with TA + light enrichment. Produces a natural-language daily briefing and persists a quick-mode snapshot. | Low |
| `/caimts-analyze` | Deep | Per-candidate fan-out across TA, on-chain, derivatives, and news for the top-12 prescreened assets. Reasons across all 4 sources, emits high-conviction swing-trade signals (confidence >= 0.70), validates and journals them, and persists a deep-mode snapshot with signal IDs. | High |

Both commands source watchlist from `config/watchlist.yaml` and prescreen weights from `config/analyst.yaml`.

### Configuration files

| File | Purpose |
|------|---------|
| `config/watchlist.yaml` | Assets to scan (symbol list or top-N preset, max 30) |
| `config/analyst.yaml` | Prescreen weights, thresholds, top-N forwarding |
| `config/news.yaml` | RSS feeds, subreddits, per-asset keywords |

## Project Structure

```
├── config/          # Watchlist, analyst, news YAML configs
├── docs/            # BMAD artifacts: PRD, architecture, stories, sprint plans, snapshots
├── scripts/         # Utilities (schema generation, deep scan orchestrator)
├── src/caimts/
│   ├── common/      # Shared models, config, rate limiting, atomic I/O
│   ├── journal/     # Signal journal writer/reader (JSONL, atomic writes)
│   ├── mcp_servers/ # 5 MCP servers: ta, derivs, onchain, news, analyst
│   ├── snapshots/   # Market snapshot archive writer/reader
│   ├── dashboard/   # Streamlit dashboard (future)
│   ├── outcomes/    # Outcome capture (future)
│   └── validation/  # Signal validation
└── tests/
    ├── unit/        # 36 unit tests
    ├── integration/ # Network integration tests
    └── fixtures/    # Sample RSS, Reddit, OHLCV data
```

## Status / Roadmap

**18/25 stories done. 0 in-progress. 7 remaining.**

```
EPIC-001  Data Foundation        ████████████████████  9/9 done
EPIC-002  Signal Engine          ████████████████████  4/4 done
EPIC-003  Persistence Layer      ██████████████░░░░░░  2/3
EPIC-004  Review Interfaces      ░░░░░░░░░░░░░░░░░░░░  0/4
EPIC-005  Validation & Monitor   ░░░░░░░░░░░░░░░░░░░░  0/2
```

Next up: STORY-015 (outcome capture), then Streamlit dashboard and forward-testing gates.

Full story-level tracking: `docs/sprint-status.yaml`

## Changelog

### Sprint 1-2 — Foundation
- Project scaffold with strict mypy, ruff, pytest
- **TA MCP server** — OHLCV, indicators (rsi, macd, ema, sma, bbands, atr), market summary, orderbook depth (Binance spot via ccxt)
- **Derivs MCP server** — funding rate, open interest, long/short ratio, liquidations (Binance Futures)
- **Onchain MCP server** — network metrics (CoinMetrics), exchange flows + whale activity (Alchemy), chain TVL + DEX volume + stablecoin supply (DeFiLlama)
- **News MCP server** — RSS aggregation (5 feeds), Reddit social sentiment (VADER), trending topics, Fear & Greed Index
- Watchlist configuration with top-N preset and explicit symbol support

### Sprint 3-4 — Analyst Infrastructure
- Signal schema and pydantic v2 validation
- Deterministic prescreen ranking (momentum, volume spike, funding anomaly, 24h change)
- **Analyst MCP server** — prescreen_rank, validate_signal, write_signal, write_snapshot, get_watchlist
- Signal journal (JSONL with atomic writes)
- Market snapshot archive writer/reader

### Sprint 5 — Cheap Mode
- `/caimts-quick` skill — full end-to-end daily pulse: prescreen ranking, TA scan, light enrichment (funding rate, on-chain pulse), natural-language briefing, snapshot persistence

### Sprint 6 — Deep Mode (done)
- `/caimts-analyze` skill — per-candidate multi-source fan-out, multi-source synthesis, high-conviction signal emission (confidence >= 0.70), signal validation + journal write, deep-mode snapshot persistence with signal IDs

### Sprint 7 — Deep-Mode Synthesis (done)
- STORY-011b complete — skill upgraded from orchestration-only v1 to full synthesis v2 with signal pipeline
- AI-driven multi-source reasoning per candidate across all 4 data sources (TA, on-chain, derivatives, news)
- Structured signal markdown output in chat per FR-009, zero-signal "noteworthy mentions" fallback

## Development

```bash
uv sync                          # Install dependencies
uv run pytest -q                 # Run tests
uv run pytest -m network         # Network integration tests
uv run ruff check .              # Lint
uv run ruff format --check .     # Format check
uv run mypy                      # Typecheck
```

### Conventions
- **Python 3.12+** with strict mypy and ruff (E, F, W, I, B, UP, N, SIM)
- **pydantic v2** models with `extra="forbid"` — unknown fields fail loud
- All MCP tools return envelope dicts: `{"status": "ok", "data": ...}` or `{"status": "error", "reason": "..."}`
- **Null-with-reason** pattern for unavailable data
- Errors surface immediately — no silent swallowing, no retry loops

## License

MIT
