---
description: Deep-mode multi-source crypto market scan for the CAIMTS watchlist
agent: build
---
Load the `caimts-analyze` skill via the skill tool and execute its workflow. Follow all phases from the SKILL.md exactly: Phase 1 load watchlist + scan_id, Phase 2 prescreen top-12, Phase 3 trending pulse, Phase 4 per-candidate fan-out across all 4 data sources, Phase 5 assemble + write snapshot. v1 is orchestration-only — emit NO signals, write NO journal entries. When calling MCP tools, use OpenCode's naming convention (<server>__<tool>) instead of Claude Code's (mcp__<server>__<tool>).
