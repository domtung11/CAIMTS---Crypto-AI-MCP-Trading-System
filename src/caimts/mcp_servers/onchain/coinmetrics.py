"""CoinMetrics Community client + OnChainProvider implementation (STORY-003c).

Keyless access to CoinMetrics' Community-tier asset-metrics endpoint.
Replaces Santiment's `daily_active_addresses` tool with a richer real-time
substitute (active addresses, transaction count, transfer value in USD)
covering the liquid majors without an API key or monthly quota.

Two layers:

- `CoinMetricsClient` (low-level) — issues keyless REST requests to
  `https://community-api.coinmetrics.io/v4/timeseries/asset-metrics`
  behind a TokenBucket + TTLCache. Raises narrow exceptions so callers
  distinguish unknown slugs from transport errors from rate-limit
  pushback.

- `CoinMetricsProvider` — implements the `OnChainProvider` Protocol for
  `get_network_metrics`; `get_exchange_flows` and `get_whale_activity`
  return structured `no_coverage` results since Community tier doesn't
  expose address-level labels (Bitquery fills that gap in the composite
  alongside this provider).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from caimts.common.rate_limit import TokenBucket
from caimts.mcp_servers.onchain.provider import OnChainResult
from caimts.mcp_servers.ta.cache import TTLCache

logger = logging.getLogger(__name__)

API_BASE = "https://community-api.coinmetrics.io"

# CoinMetrics Community throttles at ~10 req/s in practice. Bucket
# conservatively — single-scan workloads never come close.
_DEFAULT_RATE_PER_MIN = 600
_DEFAULT_CACHE_TTL_SECONDS = 300.0  # 5 min — network metrics update daily

# Lowercase slugs per CoinMetrics catalog (`GET /v4/catalog-all/assets`).
# Full watchlist coverage — every symbol in config/watchlist.yaml has an entry.
# Symbols not yet confirmed in the Community tier catalogue surface as
# unknown_slug at request time; the composite falls through to Alchemy.
DEFAULT_TICKER_TO_CM_SLUG: dict[str, str] = {
    "ADA": "ada",
    "APT": "apt",
    "ARB": "arb",
    "ATOM": "atom",
    "AVAX": "avax",
    "BCH": "bch",
    "BNB": "bnb",
    "BTC": "btc",
    "DOGE": "doge",
    "DOT": "dot",
    "ETC": "etc",
    "ETH": "eth",
    "FIL": "fil",
    "HBAR": "hbar",
    "ICP": "icp",
    "LINK": "link",
    "LTC": "ltc",
    "MATIC": "matic",
    "NEAR": "near",
    "OP": "op",
    "PEPE": "pepe",
    "POL": "matic",
    "RENDER": "rndr",
    "SHIB": "shib",
    "SOL": "sol",
    "SUI": "sui",
    "TON": "ton",
    "TRX": "trx",
    "UNI": "uni",
    "VET": "vet",
    "XRP": "xrp",
}

# Default metrics for the network-metrics tool. All free-tier exposed
# for major assets; missing metrics on a given asset return None per-row.
DEFAULT_NETWORK_METRICS: tuple[str, ...] = (
    "AdrActCnt",
    "TxCnt",
)


class CoinMetricsRateLimitedError(Exception):
    """Local bucket drain or upstream 429."""


class CoinMetricsUnknownSlugError(Exception):
    """CoinMetrics rejected the asset slug (HTTP 400 / not-found)."""


class CoinMetricsTierUnavailableError(Exception):
    """CoinMetrics rejected the request as not-in-tier (HTTP 403).

    Distinct from ``CoinMetricsUnknownSlugError`` because the slug IS
    valid but the requested metric/asset combo isn't included in the
    free Community tier (e.g., ``AdrActCnt`` for ``sol``). The provider
    surfaces this as ``reason="tier_unavailable"`` so the analyst can
    distinguish a real tier-coverage gap from a transport error and
    decide whether to fall through to another provider or surface the
    gap in the briefing.
    """


class CoinMetricsHTTPError(Exception):
    """Non-rate-limit, non-unknown-slug, non-tier HTTP failure."""


def _parse_metric_value(raw: Any) -> float | None:
    """Cast a CoinMetrics metric value to float.

    Values arrive as strings (e.g. ``"1012345"``) or ``None``. Malformed
    strings (e.g. ``"NaN"``, ``"error"``) become ``None`` so downstream
    aggregation drops them instead of crashing.
    """
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    # CoinMetrics occasionally surfaces "NaN" as the string; float() accepts
    # it but we want to treat it as missing.
    if value != value:  # NaN check
        return None
    return value


class CoinMetricsClient:
    """Keyless HTTP client for CoinMetrics Community asset metrics."""

    def __init__(
        self,
        http: httpx.Client | None = None,
        bucket: TokenBucket | None = None,
        cache: TTLCache | None = None,
        ticker_to_slug: dict[str, str] | None = None,
    ) -> None:
        self._http = http or httpx.Client(timeout=15.0)
        self._bucket = bucket or TokenBucket(
            capacity=_DEFAULT_RATE_PER_MIN,
            refill_rate=_DEFAULT_RATE_PER_MIN,
            refill_interval_seconds=60,
        )
        self._cache = cache or TTLCache(default_ttl=_DEFAULT_CACHE_TTL_SECONDS)
        self._ticker_to_slug = (
            dict(ticker_to_slug) if ticker_to_slug is not None else dict(DEFAULT_TICKER_TO_CM_SLUG)
        )

    def slug_for_ticker(self, symbol: str) -> str | None:
        """Extract the base ticker and map to a CoinMetrics slug."""
        ticker = symbol.strip().upper().split("/", 1)[0]
        return self._ticker_to_slug.get(ticker)

    def _acquire_or_raise(self) -> None:
        if not self._bucket.acquire():
            raise CoinMetricsRateLimitedError("local_bucket_drained")

    @staticmethod
    def _extract_error_message(resp: httpx.Response) -> str:
        """Pull a human-readable message from a CoinMetrics 4xx error body.

        Both 400 (unknown slug) and 403 (tier-unavailable) responses use
        the same envelope shape — ``{"error": {"type": ..., "message": ...}}``
        — so the extraction is shared. Falls back to a truncated raw body
        on parse failure.
        """
        try:
            body = resp.json()
        except ValueError:
            return resp.text[:200]
        if not isinstance(body, dict):
            return ""
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message", ""))
        if isinstance(err, str):
            return err
        return ""

    def _get_json(self, url: str, params: dict[str, str]) -> Any:
        try:
            resp = self._http.get(url, params=params)
        except httpx.HTTPError as exc:
            raise CoinMetricsHTTPError(type(exc).__name__) from exc
        if resp.status_code == 429:
            raise CoinMetricsRateLimitedError("upstream_429")
        if resp.status_code == 403:
            # Tier limitation — the slug is valid but the requested
            # metric/asset combo isn't in the free Community tier (e.g.,
            # AdrActCnt for SOL). Translate to a structured miss so the
            # analyst sees "needs paid plan" rather than generic http_error.
            message = self._extract_error_message(resp)
            raise CoinMetricsTierUnavailableError(message or "tier_unavailable")
        if resp.status_code == 400:
            # Most 400s here are "Asset not found" — treat as unknown slug
            # so the provider returns a structured miss, not http_error.
            message = self._extract_error_message(resp)
            raise CoinMetricsUnknownSlugError(message or "bad_request")
        if resp.status_code >= 500:
            raise CoinMetricsHTTPError(f"status={resp.status_code}")
        if resp.status_code >= 400:
            raise CoinMetricsHTTPError(f"status={resp.status_code}")
        try:
            return resp.json()
        except ValueError as exc:
            raise CoinMetricsHTTPError("non_json_response") from exc

    def fetch_asset_metrics(
        self, slug: str, metrics: list[str], window_days: int
    ) -> list[dict[str, Any]]:
        """Fetch daily metrics for a single asset over the last `window_days`.

        Returns rows shaped
        ``[{"time": str, "asset": str, "<metric>": float | None, ...}, ...]``
        ordered oldest→newest. Missing metrics on a given day become
        ``None`` in the row; string values are cast to float. Empty
        response → ``[]``.
        """
        if window_days <= 0:
            raise ValueError(f"window_days must be positive (got {window_days})")
        if not metrics:
            raise ValueError("metrics must be non-empty")

        metric_key = ",".join(metrics)
        cache_key = ("cm_asset_metrics", slug, metric_key, window_days)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        now_utc = datetime.now(UTC)
        end_date = now_utc.date()
        start_date = (now_utc - timedelta(days=window_days)).date()
        params = {
            "assets": slug,
            "metrics": metric_key,
            "start_time": start_date.isoformat(),
            "end_time": end_date.isoformat(),
            "frequency": "1d",
            "page_size": "1000",
        }

        self._acquire_or_raise()
        payload = self._get_json(f"{API_BASE}/v4/timeseries/asset-metrics", params)
        if not isinstance(payload, dict):
            raise CoinMetricsHTTPError("unexpected_shape")
        raw_data = payload.get("data")
        if raw_data is None:
            # Some responses omit `data` when empty; treat as []
            raw_data = []
        if not isinstance(raw_data, list):
            raise CoinMetricsHTTPError("unexpected_data_shape")

        rows: list[dict[str, Any]] = []
        for entry in raw_data:
            if not isinstance(entry, dict):
                continue
            row: dict[str, Any] = {
                "time": str(entry.get("time")) if entry.get("time") is not None else None,
                "asset": str(entry.get("asset")) if entry.get("asset") is not None else None,
            }
            for metric in metrics:
                row[metric] = _parse_metric_value(entry.get(metric))
            rows.append(row)

        # CoinMetrics returns oldest→newest; preserve ordering.
        self._cache.set(cache_key, rows)
        return rows

    def close(self) -> None:
        self._http.close()


class CoinMetricsProvider:
    """Implements `OnChainProvider` for network metrics via CoinMetrics.

    Only `get_network_metrics` has real coverage here — CoinMetrics
    Community doesn't expose labeled exchange addresses or whale-threshold
    aggregates. The other two methods return structured `no_coverage`
    results so a composite provider (`CompositeOnChainProvider`) can
    fall through to Bitquery or any future provider that covers those
    methods.
    """

    name = "coinmetrics"

    def __init__(
        self,
        client: CoinMetricsClient | None = None,
        metrics: tuple[str, ...] | None = None,
    ) -> None:
        self._client = client if client is not None else CoinMetricsClient()
        self._metrics = tuple(metrics) if metrics is not None else DEFAULT_NETWORK_METRICS

    def _miss(self, reason: str) -> OnChainResult:
        return OnChainResult(value=None, reason=reason, provider=self.name)

    def get_exchange_flows(self, symbol: str, window_days: int = 1) -> OnChainResult:
        return self._miss("no_coverage")

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        return self._miss("no_coverage")

    def get_network_metrics(self, symbol: str, window_days: int = 1) -> OnChainResult:
        slug = self._client.slug_for_ticker(symbol)
        if slug is None:
            return self._miss("unknown_slug")
        try:
            rows = self._client.fetch_asset_metrics(slug, list(self._metrics), window_days)
        except CoinMetricsRateLimitedError:
            return self._miss("rate_limited")
        except CoinMetricsTierUnavailableError:
            return self._miss("tier_unavailable")
        except CoinMetricsUnknownSlugError:
            return self._miss("unknown_slug")
        except CoinMetricsHTTPError:
            return self._miss("http_error")
        except ValueError:
            return self._miss("invalid_window")

        daa_values = [
            r["AdrActCnt"] for r in rows if "AdrActCnt" in r and r.get("AdrActCnt") is not None
        ]
        tx_values = [r["TxCnt"] for r in rows if "TxCnt" in r and r.get("TxCnt") is not None]

        data: dict[str, Any] = {
            "symbol": symbol,
            "asset_slug": slug,
            "window_days": window_days,
            "daily_active_addresses_latest": daa_values[-1] if daa_values else None,
            "daily_active_addresses_average": (
                sum(daa_values) / len(daa_values) if daa_values else None
            ),
            "transaction_count_latest": tx_values[-1] if tx_values else None,
            "transaction_count_average": (sum(tx_values) / len(tx_values) if tx_values else None),
            "series": rows,
        }
        return OnChainResult(value=data, reason=None, provider=self.name)
