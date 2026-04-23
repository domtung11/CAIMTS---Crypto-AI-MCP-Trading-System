"""Santiment GraphQL client + OnChainProvider implementation (STORY-003).

Two layers:

- `SantimentClient` (low-level) — issues authenticated GraphQL requests
  to https://api.santiment.net/graphql with a TokenBucket + TTLCache.
  Raises narrow exceptions so callers can distinguish tier gates from
  unknown slugs from transport errors.

- `SantimentProvider` — implements the `OnChainProvider` Protocol by
  translating the three on-chain tool signatures into Santiment metric
  queries, with a hardcoded ticker→slug map for the common majors.
  Returns `OnChainResult` with structured reasons for every miss.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.provider import OnChainResult
from caimts.mcp_servers.ta.cache import TTLCache

logger = logging.getLogger(__name__)

SANTIMENT_BASE_URL = "https://api.santiment.net/graphql"

# Free-tier conservative rate limit. Santiment SANAPI FREE has daily/monthly
# quotas; we keep the per-minute cap low to avoid burst-bans.
_FREE_TIER_RATE_PER_MIN = 10
_DEFAULT_CACHE_TTL_SECONDS = 300.0  # on-chain data moves slowly; 5 min is fine

# Small starter map. Expand as needed — Santiment slugs don't match tickers.
# An unknown ticker returns `unknown_slug` so analysts treat it as a gap.
_DEFAULT_TICKER_TO_SLUG: dict[str, str] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "BNB": "bnb",
    "XRP": "xrp",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "MATIC": "matic-network",
    "LINK": "link",
    "LTC": "litecoin",
    "TRX": "tron",
    "PEPE": "pepe",
    "SHIB": "shiba-inu",
    "SUI": "sui",
}


class SantimentAuthError(Exception):
    """Missing or invalid SANTIMENT_API_KEY."""


class SantimentRateLimitedError(Exception):
    """Local bucket drain or upstream 429 — try again later."""


class SantimentHTTPError(Exception):
    """Non-auth, non-rate-limit HTTP failure reaching Santiment."""


class SantimentUnknownSlugError(Exception):
    """Santiment doesn't recognize the slug we sent."""


class SantimentRestrictedError(Exception):
    """Metric is gated behind a higher plan tier (free-tier block)."""


def _window_to_graphql(window_days: int) -> tuple[str, str, str]:
    """Map a `window_days` int to (from, to, interval) GraphQL strings."""
    if window_days <= 0:
        raise ValueError(f"window_days must be positive (got {window_days})")
    interval = "1h" if window_days <= 2 else "1d"
    return f"utc_now-{window_days}d", "utc_now", interval


class SantimentClient:
    """Low-level GraphQL client for Santiment.

    Accepts an injected `http` client (for tests), a TokenBucket, and a
    TTLCache. The API key is read from `SANTIMENT_API_KEY` if not
    explicitly provided.
    """

    def __init__(
        self,
        api_key: str | None = None,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("SANTIMENT_API_KEY", "")
        if not key:
            raise SantimentAuthError("SANTIMENT_API_KEY not set")
        self._api_key = key
        self._http = http or httpx.Client(timeout=15.0)
        self._bucket = bucket or TokenBucket(
            capacity=_FREE_TIER_RATE_PER_MIN,
            refill_rate=_FREE_TIER_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise SantimentRateLimitedError("local_bucket_drained")

    def _post(self, query: str) -> dict[str, Any]:
        try:
            resp = self._http.post(
                SANTIMENT_BASE_URL,
                headers={
                    "Authorization": f"Apikey {self._api_key}",
                    "Content-Type": "application/json",
                },
                json={"query": query},
            )
        except httpx.HTTPError as exc:
            raise SantimentHTTPError(type(exc).__name__) from exc

        if resp.status_code == 401 or resp.status_code == 403:
            raise SantimentAuthError(f"status={resp.status_code}")
        if resp.status_code == 429:
            raise SantimentRateLimitedError("upstream_429")
        if resp.status_code >= 500:
            raise SantimentHTTPError(f"status={resp.status_code}")

        try:
            payload: dict[str, Any] = resp.json()
        except ValueError as exc:
            raise SantimentHTTPError("non_json_response") from exc

        errors = payload.get("errors")
        if errors:
            message = str(errors[0].get("message", "")) if errors else ""
            lowered = message.lower()
            if "not found" in lowered and "slug" in lowered:
                raise SantimentUnknownSlugError(message)
            if "upgrade to a higher tier" in lowered or "sanapi free" in lowered:
                raise SantimentRestrictedError(message)
            raise SantimentHTTPError(message or "graphql_error")
        return payload

    def resolve_slug(self, slug: str) -> bool:
        """Return True if Santiment knows about this slug."""
        cache_key = ("slug", slug)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return bool(cached)

        self._acquire_or_raise()
        query = f'{{ projectBySlug(slug: "{slug}") {{ slug ticker }} }}'
        try:
            payload = self._post(query)
        except SantimentUnknownSlugError:
            self._cache.set(cache_key, False)
            return False
        project = (payload.get("data") or {}).get("projectBySlug")
        found = bool(project and project.get("slug"))
        self._cache.set(cache_key, found)
        return found

    def fetch_timeseries(
        self,
        metric: str,
        slug: str,
        window_days: int,
    ) -> list[dict[str, Any]]:
        """Fetch a single metric timeseries for (slug, window)."""
        cache_key = ("ts", metric, slug, window_days)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        start, end, interval = _window_to_graphql(window_days)
        self._acquire_or_raise()
        query = (
            f"{{ getMetric(metric: \"{metric}\") {{ "
            f"timeseriesData(slug: \"{slug}\", from: \"{start}\", "
            f"to: \"{end}\", interval: \"{interval}\") "
            f"{{ datetime value }} }} }}"
        )
        payload = self._post(query)
        rows = (
            ((payload.get("data") or {}).get("getMetric") or {}).get("timeseriesData") or []
        )
        parsed: list[dict[str, Any]] = []
        for r in rows:
            parsed.append(
                {
                    "datetime": str(r.get("datetime")) if r.get("datetime") else None,
                    "value": float(r["value"]) if r.get("value") is not None else None,
                }
            )
        self._cache.set(cache_key, parsed)
        return parsed


class SantimentProvider:
    """Implements `OnChainProvider` by querying Santiment via GraphQL.

    The provider maps tickers (e.g. `BTC`) to Santiment slugs using the
    hardcoded starter map, and translates the three tool signatures into
    metric queries. Plan-gated metrics (exchange flows, whale activity)
    return `requires_pro_plan` on the free tier; `get_network_metrics`
    (`daily_active_addresses`) works on free tier.
    """

    name = "santiment"

    def __init__(
        self,
        client: SantimentClient | None = None,
        ticker_to_slug: dict[str, str] | None = None,
    ) -> None:
        self._client = client if client is not None else SantimentClient()
        self._ticker_to_slug = (
            dict(ticker_to_slug) if ticker_to_slug is not None else dict(_DEFAULT_TICKER_TO_SLUG)
        )

    def _slug_for(self, symbol: str) -> str | None:
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_slug.get(ticker)

    def _miss(self, reason: str) -> OnChainResult:
        return OnChainResult(value=None, reason=reason, provider=self.name)

    def _call_metric(
        self, metric: str, symbol: str, window_days: int
    ) -> OnChainResult | list[dict[str, Any]]:
        """Shared guard + call. Returns either a miss `OnChainResult` or the rows."""
        slug = self._slug_for(symbol)
        if slug is None:
            return self._miss("unknown_slug")
        try:
            rows = self._client.fetch_timeseries(metric, slug, window_days)
        except SantimentRateLimitedError:
            return self._miss("rate_limited")
        except SantimentRestrictedError:
            return self._miss("requires_pro_plan")
        except SantimentUnknownSlugError:
            return self._miss("unknown_slug")
        except SantimentAuthError:
            return self._miss("auth_error")
        except SantimentHTTPError:
            return self._miss("http_error")
        except ValueError:
            return self._miss("invalid_window")
        return rows

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        inflow = self._call_metric("exchange_inflow", symbol, window_days)
        if isinstance(inflow, OnChainResult):
            return inflow
        outflow = self._call_metric("exchange_outflow", symbol, window_days)
        if isinstance(outflow, OnChainResult):
            return outflow

        total_in = sum(r["value"] for r in inflow if r.get("value") is not None)
        total_out = sum(r["value"] for r in outflow if r.get("value") is not None)
        data = {
            "symbol": symbol,
            "window_days": window_days,
            "inflow_total": total_in,
            "outflow_total": total_out,
            "net_flow": total_out - total_in,
            "inflow_series": inflow,
            "outflow_series": outflow,
        }
        return OnChainResult(value=data, reason=None, provider=self.name)

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        if threshold_usd >= 1_000_000:
            metric = "whale_transaction_count_1m_usd_to_inf"
            tier = 1_000_000
        else:
            metric = "whale_transaction_count_100k_usd_to_inf"
            tier = 100_000

        rows = self._call_metric(metric, symbol, window_days)
        if isinstance(rows, OnChainResult):
            return rows

        total_tx = sum(r["value"] for r in rows if r.get("value") is not None)
        data = {
            "symbol": symbol,
            "window_days": window_days,
            "threshold_usd": tier,
            "whale_tx_count": total_tx,
            "series": rows,
        }
        return OnChainResult(value=data, reason=None, provider=self.name)

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        rows = self._call_metric("daily_active_addresses", symbol, window_days)
        if isinstance(rows, OnChainResult):
            return rows

        values = [r["value"] for r in rows if r.get("value") is not None]
        latest = values[-1] if values else None
        average = (sum(values) / len(values)) if values else None
        data = {
            "symbol": symbol,
            "window_days": window_days,
            "daily_active_addresses_latest": latest,
            "daily_active_addresses_average": average,
            "series": rows,
        }
        return OnChainResult(value=data, reason=None, provider=self.name)
