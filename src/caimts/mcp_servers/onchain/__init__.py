"""On-chain MCP server (STORY-003 + STORY-003b).

Combines two keyless-to-keyed data sources on a single MCP surface:

- **Santiment (STORY-003):** authenticated GraphQL client behind the
  `OnChainProvider` protocol. Serves `get_exchange_flows`,
  `get_whale_activity`, `get_network_metrics`. On SANAPI FREE, only
  `daily_active_addresses` (network_metrics) returns recent data;
  exchange/whale metrics return `reason: "requires_pro_plan"` per the
  null-with-reason contract (FR-002).

- **DeFiLlama (STORY-003b):** keyless REST client used directly by the
  server. Serves `get_chain_tvl`, `get_dex_volume`,
  `get_stablecoin_supply` — all real-time. Covers L1/L2 native tokens
  (BTC, ETH, SOL, BNB, MATIC, ARB, OP, AVAX, etc.). Non-DeFi tickers
  (DOGE, XRP, LINK, UNI) return `reason: "not_a_defi_chain"`.

Every tool returns `null` + a structured reason when a metric isn't
available for the requested asset or plan tier — never a hard failure.
"""
