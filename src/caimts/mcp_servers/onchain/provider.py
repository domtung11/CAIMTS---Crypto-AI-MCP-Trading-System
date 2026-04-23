"""On-chain provider abstraction (STORY-003).

Defines the `OnChainProvider` Protocol: the three tool signatures the
MCP server invokes. Concrete implementations (Santiment, Glassnode,
CryptoQuant, ...) plug in here without changing downstream code.

`OnChainResult` is the uniform return shape — a value OR a reason
code for why the value is absent. The server translates this into
the standard MCP envelope.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(slots=True)
class OnChainResult:
    """Result of an on-chain metric lookup.

    On success: `value` is populated, `reason` is None.
    On miss: `value` is None, `reason` is a short code describing why
    (e.g. "no_santiment_coverage", "requires_pro_plan", "rate_limited",
    "http_error", "unknown_slug"). `provider` names the source that
    produced the result (or attempted to).
    """

    value: Any | None
    reason: str | None
    provider: str


@runtime_checkable
class OnChainProvider(Protocol):
    """Interface every on-chain provider implements.

    `window_days` is a simple count for the lookback period. Providers
    are responsible for mapping this to their upstream's time format
    and reporting `requires_pro_plan` (or similar) when a requested
    window falls outside the allowed tier.
    """

    name: str

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult: ...

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult: ...

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult: ...


class NullOnChainProvider:
    """Fallback provider that always returns `no_coverage`.

    Useful as a last-resort in a composite so the server still returns
    a structured envelope instead of crashing when all upstream
    providers fail. Also handy in tests.
    """

    name = "null"

    def _miss(self) -> OnChainResult:
        return OnChainResult(value=None, reason="no_coverage", provider=self.name)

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


class CompositeOnChainProvider:
    """Chains multiple providers; returns the first with a non-None value.

    Given an ordered list of providers, each call walks the list and
    returns the first `OnChainResult` whose `value` is not None. If every
    provider returns None, the composite returns the LAST attempted
    result so the caller still sees a reason code from an actual attempt
    (instead of a synthesized generic miss).

    Typical wiring:
        CompositeOnChainProvider([CoinMetricsProvider(), BitqueryProvider()])
    CoinMetrics is first because it's keyless and has no quota; Bitquery
    is second because its monthly query budget is precious. Methods each
    provider doesn't cover return `no_coverage` and fall through cleanly.

    Raises ValueError at construction time if given an empty provider list.
    """

    name = "composite"

    def __init__(self, providers: list[OnChainProvider]) -> None:
        if not providers:
            raise ValueError("CompositeOnChainProvider requires >=1 provider")
        self._providers = list(providers)

    def _try(self, method: str, *args: Any, **kwargs: Any) -> OnChainResult:
        last: OnChainResult | None = None
        for provider in self._providers:
            last = getattr(provider, method)(*args, **kwargs)
            if last.value is not None:
                return last
        assert last is not None  # provider list non-empty guarantees a result
        return last

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._try("get_exchange_flows", symbol, window_days)

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        return self._try(
            "get_whale_activity", symbol, threshold_usd, window_days
        )

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._try("get_network_metrics", symbol, window_days)
