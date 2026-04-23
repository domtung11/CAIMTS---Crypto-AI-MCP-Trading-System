"""On-chain MCP server (STORY-003).

Exposes free-tier on-chain metrics from Santiment (with a pluggable
`OnChainProvider` interface so paid providers can be added later
without changing tool signatures). Per FR-002, every tool returns
`null` + a structured reason when a metric isn't available for the
requested asset or plan tier — never a hard failure.

On the Santiment free tier (SANAPI FREE), only a handful of metrics
are accessible for recent time windows (notably `daily_active_addresses`).
Restricted metrics (exchange flows, whale activity) return
`reason: "requires_pro_plan"` with the tier-gate message so the
analyst treats the gap explicitly.
"""
