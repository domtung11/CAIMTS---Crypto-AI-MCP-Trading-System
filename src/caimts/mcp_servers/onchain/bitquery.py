"""Bitquery GraphQL client + OnChainProvider implementation (STORY-003c).

Free-tier real-time on-chain whale/flow signal for EVM chains (Ethereum,
BSC, Polygon, Arbitrum, Optimism, Avalanche) and Solana.

Two layers:

- `BitqueryClient` (low-level) — issues authenticated GraphQL requests
  to https://graphql.bitquery.io/ with a TokenBucket + TTLCache. Raises
  narrow exceptions so callers distinguish auth errors from rate-limit
  pushback from transport failures.

- `BitqueryProvider` — implements the `OnChainProvider` Protocol for
  `get_exchange_flows` and `get_whale_activity` by mapping a trading
  ticker to (schema_root, network, native_currency), looking up the
  curated CEX address list for that network, and converting whale
  thresholds from USD into native units via an injectable price
  snapshot (default: Binance spot). `get_network_metrics` returns
  `no_coverage` — CoinMetrics owns that method in the composite.

Quota discipline: free tier = 10k points/month ≈ 333 queries/day. The
default bucket is 1 query/minute and the default cache TTL is 30
minutes so a single scan of a 10-asset watchlist burns <20 queries
and subsequent rescans within the window reuse cached aggregates.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.exchange_addresses import addresses_for_network
from caimts.mcp_servers.onchain.provider import OnChainResult
from caimts.mcp_servers.ta.cache import TTLCache

logger = logging.getLogger(__name__)

API_BASE = "https://graphql.bitquery.io/"

_DEFAULT_RATE_PER_MIN = 1  # quota-conservative: 1 query/min max
_DEFAULT_CACHE_TTL_SECONDS = 1800.0  # 30 min — whale/flow data is directional, not tick-level

# Per-ticker routing: (schema_root, bitquery_network_name, native_currency_symbol).
# schema_root determines the top-level GraphQL field (`ethereum {...}` or
# `solana {...}`); bitquery_network_name becomes the `network:` argument on
# EVM; native_currency_symbol is the on-chain native asset used for the
# `currency: {is: <symbol>}` filter and for USD price conversion.
DEFAULT_TICKER_TO_BITQUERY_ROUTE: dict[str, tuple[str, str, str]] = {
    "ETH":   ("ethereum", "ethereum",  "ETH"),
    "BNB":   ("ethereum", "bsc",       "BNB"),
    "MATIC": ("ethereum", "matic",     "MATIC"),
    "POL":   ("ethereum", "matic",     "MATIC"),
    "ARB":   ("ethereum", "arbitrum",  "ETH"),
    "OP":    ("ethereum", "optimism",  "ETH"),
    "AVAX":  ("ethereum", "avalanche", "AVAX"),
    "SOL":   ("solana",   "solana",    "SOL"),
}


class BitqueryAuthError(Exception):
    """Missing `BITQUERY_API_KEY` or a 401/403 from upstream."""


class BitqueryRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class BitqueryHTTPError(Exception):
    """Non-auth, non-rate-limit GraphQL/HTTP failure."""


# ---------- GraphQL query templates ----------------------------------------
# Kept as constants (not f-string builders) so respx mock tests can assert
# variable bindings without worrying about whitespace drift.

_EVM_EXCHANGE_FLOWS_QUERY = """
query ExchangeFlows(
  $network: EthereumNetwork!,
  $since: ISO8601DateTime!,
  $exchanges: [String!]!,
  $currency: String!
) {
  ethereum(network: $network) {
    inflows: transfers(
      time: {since: $since}
      receiver: {in: $exchanges}
      currency: {is: $currency}
      amount: {gt: 0}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
    outflows: transfers(
      time: {since: $since}
      sender: {in: $exchanges}
      currency: {is: $currency}
      amount: {gt: 0}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
  }
}
""".strip()

_EVM_WHALE_QUERY = """
query WhaleActivity(
  $network: EthereumNetwork!,
  $since: ISO8601DateTime!,
  $minAmountNative: Float!,
  $currency: String!
) {
  ethereum(network: $network) {
    transfers(
      time: {since: $since}
      amount: {gt: $minAmountNative}
      currency: {is: $currency}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
  }
}
""".strip()

_SOLANA_EXCHANGE_FLOWS_QUERY = """
query ExchangeFlowsSolana(
  $since: ISO8601DateTime!,
  $exchanges: [String!]!,
  $currency: String!
) {
  solana(network: solana) {
    inflows: transfers(
      time: {since: $since}
      receiverAddress: {in: $exchanges}
      currency: {is: $currency}
      amount: {gt: 0}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
    outflows: transfers(
      time: {since: $since}
      senderAddress: {in: $exchanges}
      currency: {is: $currency}
      amount: {gt: 0}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
  }
}
""".strip()

_SOLANA_WHALE_QUERY = """
query WhaleActivitySolana(
  $since: ISO8601DateTime!,
  $minAmountNative: Float!,
  $currency: String!
) {
  solana(network: solana) {
    transfers(
      time: {since: $since}
      amount: {gt: $minAmountNative}
      currency: {is: $currency}
    ) {
      count
      amount
      amount_usd: amount(in: USD)
    }
  }
}
""".strip()


def _since_for_window(window_days: int) -> str:
    """Return an ISO8601 timestamp `window_days` ago in UTC."""
    if window_days <= 0:
        raise ValueError(f"window_days must be positive (got {window_days})")
    return (datetime.now(UTC) - timedelta(days=window_days)).isoformat()


def _sum_numeric(entries: list[dict[str, Any]], key: str) -> float:
    total = 0.0
    for entry in entries:
        value = entry.get(key)
        if value is None:
            continue
        try:
            total += float(value)
        except (TypeError, ValueError):
            continue
    return total


def _sum_int(entries: list[dict[str, Any]], key: str) -> int:
    total = 0
    for entry in entries:
        value = entry.get(key)
        if value is None:
            continue
        try:
            total += int(value)
        except (TypeError, ValueError):
            continue
    return total


class BitqueryClient:
    """Authenticated GraphQL client for Bitquery.

    Raises `BitqueryAuthError` at construction time if no `BITQUERY_API_KEY`
    is found (no lazy failure — upstream providers' protocol calls should
    only be attempted when the client actually has credentials).
    """

    def __init__(
        self,
        api_key: str | None = None,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
        ticker_to_route: dict[str, tuple[str, str, str]] | None = None,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("BITQUERY_API_KEY", "")
        if not key:
            raise BitqueryAuthError("BITQUERY_API_KEY not set")
        self._api_key = key
        self._http = http or httpx.Client(timeout=15.0)
        self._bucket = bucket or TokenBucket(
            capacity=_DEFAULT_RATE_PER_MIN,
            refill_rate=_DEFAULT_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)
        self._ticker_to_route = (
            dict(ticker_to_route)
            if ticker_to_route is not None
            else dict(DEFAULT_TICKER_TO_BITQUERY_ROUTE)
        )

    def route_for_ticker(
        self, symbol: str
    ) -> tuple[str, str, str] | None:
        """Return ``(schema_root, network, native_currency)`` or ``None``."""
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_route.get(ticker)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise BitqueryRateLimitedError("local_bucket_drained")

    def _post(
        self, query: str, variables: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            resp = self._http.post(
                API_BASE,
                headers={
                    "X-API-KEY": self._api_key,
                    "Content-Type": "application/json",
                },
                json={"query": query, "variables": variables},
            )
        except httpx.HTTPError as exc:
            raise BitqueryHTTPError(type(exc).__name__) from exc

        if resp.status_code in (401, 403):
            raise BitqueryAuthError(f"status={resp.status_code}")
        if resp.status_code == 429:
            raise BitqueryRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise BitqueryHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise BitqueryHTTPError(f"status={resp.status_code}")

        try:
            payload: dict[str, Any] = resp.json()
        except ValueError as exc:
            raise BitqueryHTTPError("non_json_response") from exc

        errors = payload.get("errors")
        if errors:
            # GraphQL errors arrive with 200 OK + an errors array. Surface
            # the first message so logs are actionable.
            first = errors[0] if isinstance(errors, list) and errors else {}
            message = str(first.get("message", "")) if isinstance(first, dict) else ""
            raise BitqueryHTTPError(message or "graphql_error")
        return payload

    def fetch_exchange_flows(
        self,
        schema: str,
        network: str,
        currency: str,
        window_days: int,
        exchange_addresses: list[str],
    ) -> dict[str, Any]:
        """Return aggregated inflow/outflow totals for the given window.

        Shape::

            {
              "inflow_count": int,
              "inflow_amount_native": float,
              "inflow_amount_usd": float,
              "outflow_count": int,
              "outflow_amount_native": float,
              "outflow_amount_usd": float,
              "net_flow_native": float,   # outflow - inflow (positive = net out of CEX)
              "net_flow_usd": float,
            }
        """
        if not exchange_addresses:
            raise ValueError("exchange_addresses must be non-empty")

        since = _since_for_window(window_days)
        cache_key = (
            "bitquery_flows",
            schema,
            network,
            currency,
            window_days,
            tuple(sorted(exchange_addresses)),
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        if schema == "ethereum":
            query = _EVM_EXCHANGE_FLOWS_QUERY
            variables: dict[str, Any] = {
                "network": network,
                "since": since,
                "exchanges": exchange_addresses,
                "currency": currency,
            }
        elif schema == "solana":
            query = _SOLANA_EXCHANGE_FLOWS_QUERY
            variables = {
                "since": since,
                "exchanges": exchange_addresses,
                "currency": currency,
            }
        else:
            raise BitqueryHTTPError(f"unsupported_schema:{schema}")

        self._acquire_or_raise()
        payload = self._post(query, variables)

        data = payload.get("data") or {}
        root = data.get(schema) or {}
        inflows_raw = root.get("inflows") or []
        outflows_raw = root.get("outflows") or []
        inflows = inflows_raw if isinstance(inflows_raw, list) else []
        outflows = outflows_raw if isinstance(outflows_raw, list) else []

        inflow_count = _sum_int(inflows, "count")
        inflow_native = _sum_numeric(inflows, "amount")
        inflow_usd = _sum_numeric(inflows, "amount_usd")
        outflow_count = _sum_int(outflows, "count")
        outflow_native = _sum_numeric(outflows, "amount")
        outflow_usd = _sum_numeric(outflows, "amount_usd")

        result = {
            "inflow_count": inflow_count,
            "inflow_amount_native": inflow_native,
            "inflow_amount_usd": inflow_usd,
            "outflow_count": outflow_count,
            "outflow_amount_native": outflow_native,
            "outflow_amount_usd": outflow_usd,
            "net_flow_native": outflow_native - inflow_native,
            "net_flow_usd": outflow_usd - inflow_usd,
        }
        self._cache.set(cache_key, result)
        return result

    def fetch_whale_transfers(
        self,
        schema: str,
        network: str,
        currency: str,
        window_days: int,
        min_amount_native: float,
    ) -> dict[str, Any]:
        """Return whale-transfer aggregate above `min_amount_native`.

        Shape::

            {
              "count": int,
              "total_amount_native": float,
              "total_amount_usd": float,
            }
        """
        if min_amount_native <= 0:
            raise ValueError("min_amount_native must be positive")

        since = _since_for_window(window_days)
        cache_key = (
            "bitquery_whales",
            schema,
            network,
            currency,
            window_days,
            round(min_amount_native, 6),
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        if schema == "ethereum":
            query = _EVM_WHALE_QUERY
            variables: dict[str, Any] = {
                "network": network,
                "since": since,
                "minAmountNative": min_amount_native,
                "currency": currency,
            }
        elif schema == "solana":
            query = _SOLANA_WHALE_QUERY
            variables = {
                "since": since,
                "minAmountNative": min_amount_native,
                "currency": currency,
            }
        else:
            raise BitqueryHTTPError(f"unsupported_schema:{schema}")

        self._acquire_or_raise()
        payload = self._post(query, variables)

        data = payload.get("data") or {}
        root = data.get(schema) or {}
        transfers_raw = root.get("transfers") or []
        transfers = transfers_raw if isinstance(transfers_raw, list) else []

        result = {
            "count": _sum_int(transfers, "count"),
            "total_amount_native": _sum_numeric(transfers, "amount"),
            "total_amount_usd": _sum_numeric(transfers, "amount_usd"),
        }
        self._cache.set(cache_key, result)
        return result

    def close(self) -> None:
        self._http.close()


# ---------- Default price-snapshot factory --------------------------------


def _make_default_price_snapshot() -> Callable[[str], float | None]:
    """Return a USD spot-price lookup backed by a lazy Binance client.

    The lookup takes a native-currency ticker (``"ETH"``, ``"BNB"``,
    ``"SOL"``) and returns the latest USD-ish spot price from Binance's
    ``<TICKER>/USDT`` pair. Returns ``None`` on any error so the provider
    falls through to a `price_unavailable` miss instead of crashing.

    The Binance client is instantiated lazily on first call — avoids
    paying ccxt's init cost (which reads the exchange markets) until
    a whale-activity query actually needs a price conversion.
    """
    holder: dict[str, Any] = {"client": None}

    def _snapshot(currency: str) -> float | None:
        if not currency:
            return None
        try:
            from caimts.mcp_servers.ta.client import (
                BadSymbolError,
                BinanceClient,
                ExchangeError,
                RateLimitedError,
            )
        except Exception:  # pragma: no cover - import guards for partial installs
            return None

        if holder["client"] is None:
            try:
                holder["client"] = BinanceClient()
            except Exception:  # pragma: no cover - ccxt init failure
                return None

        client = holder["client"]
        pair = f"{currency.upper()}/USDT"
        try:
            ticker = client.fetch_ticker(pair)
        except (BadSymbolError, ExchangeError, RateLimitedError, ValueError):
            return None
        last = ticker.get("last") if isinstance(ticker, dict) else None
        if last is None:
            return None
        try:
            return float(last)
        except (TypeError, ValueError):
            return None

    return _snapshot


class BitqueryProvider:
    """Implements `OnChainProvider` for exchange-flow + whale-activity
    via Bitquery.

    `get_network_metrics` returns `no_coverage` — CoinMetrics owns that
    method in the composite wiring.
    """

    name = "bitquery"

    def __init__(
        self,
        client: BitqueryClient | None = None,
        address_map_fn: Callable[[str], list[str]] | None = None,
        price_snapshot: Callable[[str], float | None] | None = None,
    ) -> None:
        self._client = client if client is not None else BitqueryClient()
        self._address_map_fn = address_map_fn or addresses_for_network
        self._price_snapshot = (
            price_snapshot if price_snapshot is not None
            else _make_default_price_snapshot()
        )

    def _miss(self, reason: str) -> OnChainResult:
        return OnChainResult(value=None, reason=reason, provider=self.name)

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._miss("no_coverage")

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        route = self._client.route_for_ticker(symbol)
        if route is None:
            return self._miss("chain_not_supported")
        schema, network, currency = route
        addresses = self._address_map_fn(network)
        if not addresses:
            return self._miss("no_address_coverage")

        try:
            aggregate = self._client.fetch_exchange_flows(
                schema, network, currency, window_days, addresses
            )
        except BitqueryRateLimitedError:
            return self._miss("rate_limited")
        except BitqueryAuthError:
            return self._miss("auth_error")
        except BitqueryHTTPError:
            return self._miss("http_error")
        except ValueError:
            return self._miss("invalid_window")

        data = {
            **aggregate,
            "symbol": symbol,
            "chain": network,
            "currency": currency,
            "window_days": window_days,
            "exchange_address_count": len(addresses),
        }
        return OnChainResult(value=data, reason=None, provider=self.name)

    def get_whale_activity(
        self,
        symbol: str,
        threshold_usd: int = 100_000,
        window_days: int = 1,
    ) -> OnChainResult:
        route = self._client.route_for_ticker(symbol)
        if route is None:
            return self._miss("chain_not_supported")
        schema, network, currency = route

        spot = self._price_snapshot(currency)
        if spot is None or spot <= 0:
            return self._miss("price_unavailable")

        min_amount_native = threshold_usd / spot
        try:
            aggregate = self._client.fetch_whale_transfers(
                schema, network, currency, window_days, min_amount_native
            )
        except BitqueryRateLimitedError:
            return self._miss("rate_limited")
        except BitqueryAuthError:
            return self._miss("auth_error")
        except BitqueryHTTPError:
            return self._miss("http_error")
        except ValueError:
            return self._miss("invalid_window")

        data = {
            **aggregate,
            "symbol": symbol,
            "chain": network,
            "currency": currency,
            "threshold_usd": threshold_usd,
            "spot_price_usd": spot,
            "min_amount_native": min_amount_native,
            "window_days": window_days,
        }
        return OnChainResult(value=data, reason=None, provider=self.name)


# ---------- Auth-error stub + factory ---------------------------------------


class BitqueryAuthErrorProvider:
    """Sentinel provider returned when `BITQUERY_API_KEY` is missing.

    Keeps the composite pipeline shape stable even when Bitquery isn't
    configured. Every method returns an `auth_error` miss so the user
    sees a clear envelope pointing at the unconfigured key instead of a
    silent `no_coverage` that looks like a data-coverage gap.
    """

    name = "bitquery"

    def _miss(self) -> OnChainResult:
        return OnChainResult(value=None, reason="auth_error", provider=self.name)

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._miss()

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        return self._miss()

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._miss()


def build_bitquery_or_stub() -> BitqueryProvider | BitqueryAuthErrorProvider:
    """Return a live `BitqueryProvider` if credentials are present, else a
    `BitqueryAuthErrorProvider` stub so the composite can degrade gracefully.
    """
    try:
        return BitqueryProvider()
    except BitqueryAuthError:
        return BitqueryAuthErrorProvider()
