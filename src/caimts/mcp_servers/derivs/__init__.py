"""Derivatives MCP server (STORY-004).

Exposes Binance Futures data — funding rate history, open interest
history, top-trader long/short ratio — as MCP tools. Liquidations are
exposed as a null-with-reason tool until an authenticated Binance feed
is wired up (Binance's free public REST does not expose historical
liquidations without a signed request).
"""
