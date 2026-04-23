"""On-chain MCP server (STORY-003b + STORY-003c + STORY-003d).

Combines three free-tier on-chain data sources under one MCP surface,
serving six tools covering network metrics, exchange flows, whale
activity, chain TVL, DEX volume, and stablecoin supply.

- **CoinMetrics (STORY-003c):** keyless REST client implementing the
  `OnChainProvider` Protocol for `get_network_metrics`. Covers the
  liquid majors (BTC, ETH, SOL, BNB, ADA, XRP, etc.) with daily active
  addresses and transaction count via CoinMetrics' Community tier — no
  API key, no monthly quota.

- **Alchemy (STORY-003d):** authenticated JSON-RPC client implementing
  `OnChainProvider` for `get_exchange_flows` and `get_whale_activity`
  via `alchemy_getAssetTransfers`. Covers native-currency transfers on
  Ethereum, BSC, Polygon (MATIC/POL), and Avalanche. Requires
  `ALCHEMY_API_KEY` (free tier at https://www.alchemy.com/ — 300M
  compute units per month, effectively unlimited for scan workloads).
  Missing key degrades gracefully to `auth_error` null-with-reason
  responses via the `AlchemyAuthErrorProvider` stub. Supersedes the
  Bitquery wiring briefly shipped in STORY-003c (dropped because
  Bitquery's "1k points trial" free tier made it unworkable).

- **DeFiLlama (STORY-003b):** keyless REST client used directly by the
  server (not via the Protocol). Serves `get_chain_tvl`, `get_dex_volume`,
  `get_stablecoin_supply` — all real-time. Covers L1/L2 native tokens.
  Non-DeFi tickers return `reason: "not_a_defi_chain"`.

The three Protocol-backed tools (network/flows/whale) route through a
`CompositeOnChainProvider([CoinMetricsProvider(), AlchemyProvider()])`
that tries each provider in order and returns the first non-None result.
Each provider returns `no_coverage` for methods it doesn't own, letting
the composite fall through cleanly without any per-method routing logic
at the server layer.

Every tool returns `null` + a structured reason when a metric isn't
available for the requested asset, plan tier, or chain — never a hard
failure. Reason codes in active use:

  unknown_slug          — ticker not in the provider's asset map
  chain_not_supported   — ticker maps to a chain Alchemy doesn't cover
  no_address_coverage   — chain supported but no curated CEX addresses yet
  price_unavailable     — whale-threshold conversion failed (Binance lookup)
  auth_error            — ALCHEMY_API_KEY missing or rejected by upstream
  rate_limited          — token bucket drained or upstream 429
  http_error            — non-rate-limit transport failure
  no_data               — upstream returned an empty series
  not_a_defi_chain      — DeFiLlama: ticker isn't an L1/L2 DeFi chain
  no_coverage           — composite fallthrough: no provider has data

Note on whale-activity semantics under Alchemy: where Bitquery's earlier
wiring queried chain-wide whale transfers above a threshold, Alchemy's
address-centric API drives a slightly different (and arguably cleaner)
definition — whale-sized movements *involving the curated CEX address
set*. That excludes DeFi swaps and bridge noise, leaving pure CEX-
adjacent positioning signal.
"""
