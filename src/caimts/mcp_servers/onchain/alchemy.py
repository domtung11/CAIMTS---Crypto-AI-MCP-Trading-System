"""Alchemy JSON-RPC client + OnChainProvider implementation (STORY-003d).

Replaces the Bitquery wiring shipped in STORY-003c. Rationale: Bitquery's
free "Developer" tier provisions 1,000 points as a one-time trial (not
monthly) and now pushes V2 OAuth2 as the default, so new signups may not
even get the V1 X-API-KEY this code needs. Alchemy's free tier grants
300M compute units per month — effectively unlimited for our scan
cadence (~6,000 CU per `get_exchange_flows` call = ~50k scans/month
before the quota matters).

Architecture: same `OnChainProvider` Protocol contract as the Bitquery
provider. The composite wiring and curated exchange-address map are
reused unchanged.

Two layers:

- `AlchemyClient` (low-level) — issues JSON-RPC requests to Alchemy's
  per-chain EVM endpoints (`eth-mainnet.g.alchemy.com`, etc.) via
  `alchemy_getAssetTransfers`. Handles API-key-in-URL auth, a per-chain
  TokenBucket + TTLCache, and exception translation for 401 / 429 / 5xx
  / JSON-RPC errors.

- `AlchemyProvider` — implements `OnChainProvider`:
  - `get_exchange_flows` fans out per CEX address (20 on ETH, 5 on BSC, 3
    on Polygon) across both directions (to/from), aggregates counts and
    native-unit totals, then multiplies by a spot-price snapshot to get
    USD totals.
  - `get_whale_activity` reuses the exact same per-address fetch (so the
    second tool called in a scan hits the TTLCache for every underlying
    RPC) and filters transfers client-side where `value >= min_native`.
    Semantic shift vs. Bitquery: whale activity is now "whale-sized
    movements involving curated CEX addresses" rather than chain-wide,
    which is arguably a cleaner signal for swing-trading anyway.
  - `get_network_metrics` returns `no_coverage` — CoinMetrics owns that
    method in the composite.

Scope: native-currency transfers only (category "external"). ERC20
token tracking (e.g., ARB/OP governance tokens, stablecoins) is a
future extension via `contractAddresses` filtering. Solana is not
supported yet — Alchemy's Solana endpoint uses a different RPC model
(`getSignaturesForAddress` + transaction parsing) that would warrant
its own story.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.exchange_addresses import addresses_for_network
from caimts.mcp_servers.onchain.provider import OnChainResult
from caimts.mcp_servers.ta.cache import TTLCache

logger = logging.getLogger(__name__)

# Alchemy compute-units budget (free tier): 300M/month, CUPS limit ~220.
# Bucket set to 10/sec sustained (600/min) — sits well under the CUPS
# cap even when a full watchlist scan fires in parallel. TTL 600s means
# both `get_exchange_flows` and `get_whale_activity` in the same scan
# share a single round trip per (chain, address, direction, window).
_DEFAULT_RATE_PER_MIN = 600
_DEFAULT_CACHE_TTL_SECONDS = 600.0

# `alchemy_getAssetTransfers` caps each response at 1000 rows and returns
# a `pageKey` when more results exist. Busy CEX hot wallets (Binance 14
# on Ethereum saw 1000+ ETH inflows in a single day during live probing)
# hit this cap routinely, so the client walks pageKey until exhaustion
# or until `max_pages` is reached — whichever comes first. Default
# ceiling allows up to 10 pages = 10,000 rows per (address, direction)
# which covers any realistic window on the majors and bounds memory +
# compute-unit consumption.
_PAGE_SIZE = 1000
_DEFAULT_MAX_PAGES = 10

# Per-chain JSON-RPC bases. API key is appended as a URL path suffix.
CHAIN_RPC_BASE: dict[str, str] = {
    "ethereum": "https://eth-mainnet.g.alchemy.com/v2",
    "bsc": "https://bnb-mainnet.g.alchemy.com/v2",
    "matic": "https://polygon-mainnet.g.alchemy.com/v2",
    "arbitrum": "https://arb-mainnet.g.alchemy.com/v2",
    "optimism": "https://opt-mainnet.g.alchemy.com/v2",
    "avalanche": "https://avax-mainnet.g.alchemy.com/v2",
    "base": "https://base-mainnet.g.alchemy.com/v2",
}

# Avg block times (seconds). Used to convert `window_days` to a
# `fromBlock` hint — intentionally conservative (overestimates blocks
# per day slightly so we never under-fetch the window). Alchemy caps
# `alchemy_getAssetTransfers` at 1000 rows per call; busy addresses
# over multi-day windows could need pagination (punt for now — flag in
# integration test if it bites).
CHAIN_BLOCK_TIME_SEC: dict[str, float] = {
    "ethereum": 12.0,
    "bsc": 3.0,
    "matic": 2.0,
    "arbitrum": 0.25,
    "optimism": 2.0,
    "avalanche": 2.0,
    "base": 2.0,
}


@dataclass(frozen=True)
class AlchemyRoute:
    """Per-ticker routing info consumed by the provider.

    `chain`: internal slug (also the key in `exchange_addresses.py`).
    `asset`: native-currency symbol Alchemy reports on transfers.
    `category`: Alchemy `category` filter (``"external"`` = native
        transfer; ``"erc20"`` = ERC20 token transfer).
    `price_currency`: ticker to pass into the USD price-snapshot lookup
        (typically equal to `asset`).
    """

    chain: str
    asset: str
    category: str
    price_currency: str


# Starter route map — native-currency transfers on the chains we have
# curated CEX addresses for. Extend in lock-step with `exchange_addresses.py`.
DEFAULT_TICKER_TO_ALCHEMY_ROUTE: dict[str, AlchemyRoute] = {
    "ETH":   AlchemyRoute("ethereum",  "ETH",   "external", "ETH"),
    "BNB":   AlchemyRoute("bsc",       "BNB",   "external", "BNB"),
    "MATIC": AlchemyRoute("matic",     "MATIC", "external", "MATIC"),
    "POL":   AlchemyRoute("matic",     "MATIC", "external", "MATIC"),
    "AVAX":  AlchemyRoute("avalanche", "AVAX",  "external", "AVAX"),
}


class AlchemyAuthError(Exception):
    """Missing `ALCHEMY_API_KEY` or upstream 401/403."""


class AlchemyRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class AlchemyHTTPError(Exception):
    """Non-auth, non-rate-limit HTTP / JSON-RPC failure."""


class AlchemyClient:
    """JSON-RPC client targeting Alchemy's per-chain EVM endpoints.

    Raises `AlchemyAuthError` at construction time if no `ALCHEMY_API_KEY`
    is available. Each call consumes a bucket token; responses are
    cached per (chain, method, params-tuple).
    """

    def __init__(
        self,
        api_key: str | None = None,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
        ticker_to_route: dict[str, AlchemyRoute] | None = None,
        max_pages: int = _DEFAULT_MAX_PAGES,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("ALCHEMY_API_KEY", "")
        if not key:
            raise AlchemyAuthError("ALCHEMY_API_KEY not set")
        if max_pages <= 0:
            raise ValueError(f"max_pages must be positive (got {max_pages})")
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
            else dict(DEFAULT_TICKER_TO_ALCHEMY_ROUTE)
        )
        self._max_pages = max_pages

    def route_for_ticker(self, symbol: str) -> AlchemyRoute | None:
        """Return the `AlchemyRoute` for `symbol`, or None if unmapped."""
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_route.get(ticker)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise AlchemyRateLimitedError("local_bucket_drained")

    def _url_for_chain(self, chain: str) -> str:
        base = CHAIN_RPC_BASE.get(chain)
        if base is None:
            raise AlchemyHTTPError(f"unsupported_chain:{chain}")
        return f"{base}/{self._api_key}"

    def _rpc(
        self, chain: str, method: str, params: list[Any]
    ) -> Any:
        """Issue a single JSON-RPC call; translate errors.

        Returns the JSON-RPC `result` value verbatim. Caller is
        responsible for shape validation.
        """
        url = self._url_for_chain(chain)
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        try:
            resp = self._http.post(
                url, json=body, headers={"Content-Type": "application/json"}
            )
        except httpx.HTTPError as exc:
            raise AlchemyHTTPError(type(exc).__name__) from exc

        if resp.status_code in (401, 403):
            raise AlchemyAuthError(f"status={resp.status_code}")
        if resp.status_code == 429:
            raise AlchemyRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise AlchemyHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise AlchemyHTTPError(f"status={resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise AlchemyHTTPError("non_json_response") from exc

        if not isinstance(payload, dict):
            raise AlchemyHTTPError("unexpected_shape")

        error = payload.get("error")
        if error:
            # JSON-RPC errors arrive with HTTP 200. Surface the message.
            message = ""
            if isinstance(error, dict):
                message = str(error.get("message", ""))
            raise AlchemyHTTPError(message or "jsonrpc_error")
        return payload.get("result")

    def latest_block(self, chain: str) -> int:
        """Return the latest block number for a chain (int).

        Cached for the TTLCache default (10 min) — swing-trading signal
        windows are hours-to-days, so a 10-min-stale block number is
        well within acceptable drift.
        """
        cache_key = ("alchemy_latest_block", chain)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return int(cached)
        self._acquire_or_raise()
        result = self._rpc(chain, "eth_blockNumber", [])
        if not isinstance(result, str) or not result.startswith("0x"):
            raise AlchemyHTTPError("unexpected_block_number_shape")
        block_int = int(result, 16)
        self._cache.set(cache_key, block_int)
        return block_int

    def _parse_transfer_entry(
        self, entry: Any, target_asset: str
    ) -> dict[str, Any] | None:
        """Normalize one raw transfer dict from the JSON-RPC response.

        Returns None on any shape / value parse failure so the caller
        can drop the row without crashing the rest of the page.
        """
        if not isinstance(entry, dict):
            return None

        row_asset = entry.get("asset")
        # For "external" category the asset should always match the chain
        # native; accept rows with matching asset, skip everything else
        # (guards against ERC20 tokens leaking into a native-flow query).
        if row_asset is not None and str(row_asset).upper() != target_asset:
            return None

        raw_value = entry.get("value")
        if raw_value is None:
            return None
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            return None
        if value != value:  # NaN guard
            return None

        block_num_raw = entry.get("blockNum")
        try:
            block_num = int(block_num_raw, 16) if isinstance(block_num_raw, str) else 0
        except (TypeError, ValueError):
            block_num = 0

        metadata = entry.get("metadata") or {}
        timestamp = None
        if isinstance(metadata, dict):
            ts_raw = metadata.get("blockTimestamp")
            if isinstance(ts_raw, str):
                timestamp = ts_raw

        return {
            "value": value,
            "asset": (str(row_asset).upper() if row_asset else target_asset),
            "from": str(entry.get("from", "")).lower(),
            "to": str(entry.get("to", "")).lower(),
            "block_num": block_num,
            "timestamp": timestamp,
        }

    def fetch_transfers(
        self,
        chain: str,
        address: str,
        asset: str,
        category: str,
        direction: str,
        window_days: int,
    ) -> list[dict[str, Any]]:
        """Return normalized transfer rows for a single address + direction.

        `direction` is ``"to"`` or ``"from"``. Rows shape::

            {
              "value": float,        # native-unit amount
              "asset": str,          # "ETH", "BNB", ...
              "from": str,           # 0x... lowercase
              "to": str,             # 0x... lowercase
              "block_num": int,
              "timestamp": str | None,
            }

        Walks `pageKey` pagination up to ``self._max_pages`` pages
        (default 10 = 10k rows per address/direction). Busy CEX hot
        wallets (e.g., Binance 14 on Ethereum) consistently exceed a
        single 1000-row page so this is necessary to avoid silent
        undercounting for realistic swing-trade windows. The per-page
        loop raises any client error immediately — we don't return a
        partial result that looks complete.
        """
        if direction not in ("to", "from"):
            raise ValueError(f"direction must be 'to' or 'from' (got {direction!r})")
        if window_days <= 0:
            raise ValueError(f"window_days must be positive (got {window_days})")

        cache_key = (
            "alchemy_transfers",
            chain, address.lower(), asset.upper(), category, direction, window_days,
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        latest = self.latest_block(chain)
        block_time = CHAIN_BLOCK_TIME_SEC.get(chain, 12.0)
        blocks_per_day = max(int(86_400 / block_time), 1)
        from_block = max(latest - window_days * blocks_per_day, 0)

        base_params: dict[str, Any] = {
            "fromBlock": hex(from_block),
            "toBlock": "latest",
            "category": [category],
            "excludeZeroValue": True,
            "order": "desc",
            "maxCount": hex(_PAGE_SIZE),
            "withMetadata": True,
        }
        if direction == "to":
            base_params["toAddress"] = address
        else:
            base_params["fromAddress"] = address

        target_asset = asset.upper()
        rows: list[dict[str, Any]] = []
        page_key: str | None = None
        for _ in range(self._max_pages):
            params_obj = dict(base_params)
            if page_key is not None:
                params_obj["pageKey"] = page_key

            self._acquire_or_raise()
            result = self._rpc(chain, "alchemy_getAssetTransfers", [params_obj])
            if not isinstance(result, dict):
                raise AlchemyHTTPError("unexpected_transfers_shape")

            raw_transfers = result.get("transfers")
            if raw_transfers is None:
                raw_transfers = []
            if not isinstance(raw_transfers, list):
                raise AlchemyHTTPError("unexpected_transfers_list_shape")

            for entry in raw_transfers:
                parsed = self._parse_transfer_entry(entry, target_asset)
                if parsed is not None:
                    rows.append(parsed)

            next_key = result.get("pageKey")
            if not next_key or not isinstance(next_key, str):
                break
            page_key = next_key

        self._cache.set(cache_key, rows)
        return rows

    def close(self) -> None:
        self._http.close()


class AlchemyProvider:
    """Implements `OnChainProvider` for exchange-flow + whale-activity
    via Alchemy's `alchemy_getAssetTransfers`.

    `get_network_metrics` returns `no_coverage` — CoinMetrics owns that
    method in the composite wiring.
    """

    name = "alchemy"

    def __init__(
        self,
        client: AlchemyClient | None = None,
        address_map_fn: Callable[[str], list[str]] | None = None,
        price_snapshot: Callable[[str], float | None] | None = None,
    ) -> None:
        self._client = client if client is not None else AlchemyClient()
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

    def _fetch_address_transfers(
        self,
        route: AlchemyRoute,
        addresses: list[str],
        window_days: int,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | OnChainResult:
        """Shared per-address fan-out.

        Returns (inbound_rows, outbound_rows) on success or an
        `OnChainResult` miss on any client failure. Caller short-circuits
        on miss.
        """
        inbound: list[dict[str, Any]] = []
        outbound: list[dict[str, Any]] = []
        for addr in addresses:
            for direction, bucket in (("to", inbound), ("from", outbound)):
                try:
                    rows = self._client.fetch_transfers(
                        route.chain, addr, route.asset, route.category,
                        direction, window_days,
                    )
                except AlchemyRateLimitedError:
                    return self._miss("rate_limited")
                except AlchemyAuthError:
                    return self._miss("auth_error")
                except AlchemyHTTPError:
                    return self._miss("http_error")
                except ValueError:
                    return self._miss("invalid_window")
                bucket.extend(rows)
        return inbound, outbound

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        route = self._client.route_for_ticker(symbol)
        if route is None:
            return self._miss("chain_not_supported")
        addresses = self._address_map_fn(route.chain)
        if not addresses:
            return self._miss("no_address_coverage")

        fetched = self._fetch_address_transfers(route, addresses, window_days)
        if isinstance(fetched, OnChainResult):
            return fetched
        inbound, outbound = fetched

        inflow_native = sum(row["value"] for row in inbound)
        outflow_native = sum(row["value"] for row in outbound)

        spot = self._price_snapshot(route.price_currency)
        inflow_usd: float | None = inflow_native * spot if spot else None
        outflow_usd: float | None = outflow_native * spot if spot else None
        net_flow_usd: float | None = None
        if inflow_usd is not None and outflow_usd is not None:
            net_flow_usd = outflow_usd - inflow_usd

        data: dict[str, Any] = {
            "symbol": symbol,
            "chain": route.chain,
            "asset": route.asset,
            "window_days": window_days,
            "inflow_count": len(inbound),
            "inflow_amount_native": inflow_native,
            "inflow_amount_usd": inflow_usd,
            "outflow_count": len(outbound),
            "outflow_amount_native": outflow_native,
            "outflow_amount_usd": outflow_usd,
            "net_flow_native": outflow_native - inflow_native,
            "net_flow_usd": net_flow_usd,
            "exchange_address_count": len(addresses),
            "spot_price_usd": spot,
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
        addresses = self._address_map_fn(route.chain)
        if not addresses:
            return self._miss("no_address_coverage")

        spot = self._price_snapshot(route.price_currency)
        if spot is None or spot <= 0:
            return self._miss("price_unavailable")

        min_amount_native = threshold_usd / spot

        fetched = self._fetch_address_transfers(route, addresses, window_days)
        if isinstance(fetched, OnChainResult):
            return fetched
        inbound, outbound = fetched

        whales = [
            row for row in (inbound + outbound)
            if row["value"] >= min_amount_native
        ]
        total_native = sum(row["value"] for row in whales)

        data: dict[str, Any] = {
            "symbol": symbol,
            "chain": route.chain,
            "asset": route.asset,
            "threshold_usd": threshold_usd,
            "spot_price_usd": spot,
            "min_amount_native": min_amount_native,
            "count": len(whales),
            "total_amount_native": total_native,
            "total_amount_usd": total_native * spot,
            "window_days": window_days,
            "exchange_address_count": len(addresses),
        }
        return OnChainResult(value=data, reason=None, provider=self.name)


# ---------- Default price-snapshot factory -------------------------------


def _make_default_price_snapshot() -> Callable[[str], float | None]:
    """USD spot-price lookup backed by a lazy Binance client.

    Takes a native-currency ticker (``"ETH"``, ``"BNB"``, ``"MATIC"``)
    and returns the latest USD-ish spot price from Binance's
    ``<TICKER>/USDT`` pair. Returns ``None`` on any error so the
    provider falls through to a `price_unavailable` miss instead of
    crashing. Client is built lazily so ccxt's startup cost is paid
    only when a whale-activity query actually needs a price.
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
        except Exception:  # pragma: no cover - import guards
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


# ---------- Auth-error stub + factory ------------------------------------


class AlchemyAuthErrorProvider:
    """Sentinel provider returned when `ALCHEMY_API_KEY` is missing.

    Keeps the composite pipeline shape stable when Alchemy isn't
    configured. Every method returns an `auth_error` miss so the user
    sees a clear envelope pointing at the unconfigured key instead of
    a silent `no_coverage` that looks like a data-coverage gap.
    """

    name = "alchemy"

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


def build_alchemy_or_stub() -> AlchemyProvider | AlchemyAuthErrorProvider:
    """Return a live `AlchemyProvider` if credentials are present, else
    an `AlchemyAuthErrorProvider` stub so the composite can degrade
    gracefully.
    """
    try:
        return AlchemyProvider()
    except AlchemyAuthError:
        return AlchemyAuthErrorProvider()
