---
description: Deep-mode multi-source crypto market scan for the CAIMTS watchlist
agent: build
---
Load the `caimts-analyze` skill via the skill tool and execute its workflow. Follow all 3 steps from the SKILL.md exactly: Step 1 data gathering (run_deep_scan.py --output-summary), Step 2 read summary + reason across all 4 sources per candidate + construct signals with confidence >= 0.70 + write _signals.json, Step 3 signal finalization (run_deep_scan.py --signals-file), then cleanup temp files. Emit structured signal markdown in chat per KR-009. When calling MCP tools, use OpenCode's naming convention (<server>__<tool>) instead of Claude Code's (mcp__<server>__<tool>).
