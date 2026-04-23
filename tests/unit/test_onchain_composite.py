"""Unit tests for CompositeOnChainProvider + NullOnChainProvider baseline."""

from __future__ import annotations

import pytest

from caimts.mcp_servers.onchain.provider import (
    CompositeOnChainProvider,
    NullOnChainProvider,
    OnChainProvider,
    OnChainResult,
)


class _StaticProvider:
    """Test-only provider that returns a fixed OnChainResult per method."""

    def __init__(self, name: str, result: OnChainResult) -> None:
        self.name = name
        self._result = result

    def get_exchange_flows(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._result

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        return self._result

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        return self._result


# ---------- NullOnChainProvider sanity ------------------------------------


def test_null_provider_satisfies_protocol() -> None:
    assert isinstance(NullOnChainProvider(), OnChainProvider)


def test_null_provider_always_returns_no_coverage() -> None:
    null = NullOnChainProvider()
    assert null.get_exchange_flows("BTC/USDT") == OnChainResult(
        None, "no_coverage", "null"
    )
    assert null.get_whale_activity("BTC/USDT") == OnChainResult(
        None, "no_coverage", "null"
    )
    assert null.get_network_metrics("BTC/USDT") == OnChainResult(
        None, "no_coverage", "null"
    )


# ---------- Composite contract --------------------------------------------


def test_composite_satisfies_protocol() -> None:
    composite = CompositeOnChainProvider([NullOnChainProvider()])
    assert isinstance(composite, OnChainProvider)


def test_composite_empty_list_raises_at_construction() -> None:
    with pytest.raises(ValueError):
        CompositeOnChainProvider([])


def test_composite_single_provider_passes_through() -> None:
    hit = OnChainResult(value={"k": 1}, reason=None, provider="alpha")
    provider = _StaticProvider("alpha", hit)
    composite = CompositeOnChainProvider([provider])
    assert composite.get_network_metrics("BTC/USDT") == hit
    assert composite.get_exchange_flows("BTC/USDT") == hit
    assert composite.get_whale_activity("BTC/USDT") == hit


def test_composite_first_none_falls_through_to_second() -> None:
    first_miss = OnChainResult(None, "no_coverage", "alpha")
    second_hit = OnChainResult(value={"k": 2}, reason=None, provider="beta")
    composite = CompositeOnChainProvider([
        _StaticProvider("alpha", first_miss),
        _StaticProvider("beta", second_hit),
    ])
    result = composite.get_exchange_flows("ETH/USDT")
    assert result == second_hit
    assert result.provider == "beta"


def test_composite_all_miss_returns_last_result() -> None:
    first = OnChainResult(None, "no_coverage", "alpha")
    second = OnChainResult(None, "chain_not_supported", "beta")
    composite = CompositeOnChainProvider([
        _StaticProvider("alpha", first),
        _StaticProvider("beta", second),
    ])
    result = composite.get_whale_activity("BTC/USDT")
    # Last provider's reason is preserved so caller sees an actual attempt.
    assert result == second


def test_composite_first_hit_does_not_call_second() -> None:
    calls: list[str] = []

    class _Tracked(_StaticProvider):
        def __init__(self, name: str, result: OnChainResult) -> None:
            super().__init__(name, result)

        def get_network_metrics(
            self, symbol: str, window_days: int = 1
        ) -> OnChainResult:
            calls.append(self.name)
            return super().get_network_metrics(symbol, window_days)

    first_hit = OnChainResult(value={"ok": True}, reason=None, provider="alpha")
    second = OnChainResult(None, "no_coverage", "beta")
    composite = CompositeOnChainProvider([
        _Tracked("alpha", first_hit),
        _Tracked("beta", second),
    ])
    composite.get_network_metrics("BTC/USDT")
    assert calls == ["alpha"]


def test_composite_passes_threshold_to_whale_activity() -> None:
    seen: dict[str, int] = {}

    class _ThresholdCapture:
        name = "capture"

        def get_exchange_flows(
            self, symbol: str, window_days: int = 1
        ) -> OnChainResult:
            return OnChainResult(None, "no_coverage", self.name)

        def get_whale_activity(
            self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
        ) -> OnChainResult:
            seen["threshold_usd"] = threshold_usd
            seen["window_days"] = window_days
            return OnChainResult(value={"ok": True}, reason=None, provider=self.name)

        def get_network_metrics(
            self, symbol: str, window_days: int = 1
        ) -> OnChainResult:
            return OnChainResult(None, "no_coverage", self.name)

    composite = CompositeOnChainProvider([_ThresholdCapture()])
    composite.get_whale_activity("ETH/USDT", threshold_usd=5_000_000, window_days=3)
    assert seen["threshold_usd"] == 5_000_000
    assert seen["window_days"] == 3


def test_composite_preserves_provider_ordering() -> None:
    # First provider covers network_metrics; second covers exchange_flows.
    # The composite's per-method routing is "try in order, keep first with value".
    first = _StaticProvider(
        "net_only",
        OnChainResult(value={"daa": 100}, reason=None, provider="net_only"),
    )

    class _FlowsOnly:
        name = "flows_only"

        def get_exchange_flows(
            self, symbol: str, window_days: int = 1
        ) -> OnChainResult:
            return OnChainResult(value={"flow": 42}, reason=None, provider=self.name)

        def get_whale_activity(
            self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
        ) -> OnChainResult:
            return OnChainResult(None, "no_coverage", self.name)

        def get_network_metrics(
            self, symbol: str, window_days: int = 1
        ) -> OnChainResult:
            return OnChainResult(None, "no_coverage", self.name)

    composite = CompositeOnChainProvider([first, _FlowsOnly()])

    # First handles network_metrics → provider should be "net_only".
    net = composite.get_network_metrics("ETH/USDT")
    assert net.provider == "net_only"
    # First returns a value for exchange_flows too (it's _StaticProvider).
    # To check the "fall through" behavior, swap: first returns no_coverage
    # for exchange_flows via composite with the right ordering.
    composite2 = CompositeOnChainProvider([
        _StaticProvider(
            "net_only",
            OnChainResult(None, "no_coverage", "net_only"),
        ),
        _FlowsOnly(),
    ])
    flows = composite2.get_exchange_flows("ETH/USDT")
    assert flows.value == {"flow": 42}
    assert flows.provider == "flows_only"
