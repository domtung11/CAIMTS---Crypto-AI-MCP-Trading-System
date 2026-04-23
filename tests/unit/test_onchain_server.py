"""Tool-level tests for the on-chain MCP server."""

from __future__ import annotations

from typing import Any

import pytest

from caimts.mcp_servers.onchain import server as onchain_server
from caimts.mcp_servers.onchain.provider import OnChainResult


class _FakeProvider:
    name = "santiment"

    def __init__(self) -> None:
        self.responses: dict[str, OnChainResult] = {}
        self.calls: list[tuple[str, str, int]] = []

    def set(self, tool: str, result: OnChainResult) -> None:
        self.responses[tool] = result

    def get_exchange_flows(self, symbol: str, window_days: int = 1) -> OnChainResult:
        self.calls.append(("flows", symbol, window_days))
        return self.responses["flows"]

    def get_whale_activity(
        self, symbol: str, threshold_usd: int = 100_000, window_days: int = 1
    ) -> OnChainResult:
        self.calls.append(("whales", symbol, window_days))
        return self.responses["whales"]

    def get_network_metrics(
        self, symbol: str, window_days: int = 1
    ) -> OnChainResult:
        self.calls.append(("network", symbol, window_days))
        return self.responses["network"]


@pytest.fixture(autouse=True)
def reset_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(onchain_server, "_provider", None)


def _install(monkeypatch: pytest.MonkeyPatch, fake: _FakeProvider) -> None:
    monkeypatch.setattr(onchain_server, "_provider", fake)


# ---------- happy paths ---------------------------------------------------


def test_exchange_flows_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload: dict[str, Any] = {"symbol": "BTC/USDT", "inflow_total": 1.0}
    fake.set("flows", OnChainResult(value=payload, reason=None, provider="santiment"))
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=1)
    assert result == {"status": "ok", "data": payload, "provider": "santiment"}


def test_whale_activity_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload = {"symbol": "BTC/USDT", "whale_tx_count": 5.0}
    fake.set("whales", OnChainResult(value=payload, reason=None, provider="santiment"))
    _install(monkeypatch, fake)
    result = onchain_server.get_whale_activity("BTC/USDT", threshold_usd=1_000_000)
    assert result["status"] == "ok"
    assert result["data"] == payload


def test_network_metrics_ok_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    payload = {"symbol": "BTC/USDT", "daily_active_addresses_latest": 123.0}
    fake.set("network", OnChainResult(value=payload, reason=None, provider="santiment"))
    _install(monkeypatch, fake)
    result = onchain_server.get_network_metrics("BTC/USDT")
    assert result["status"] == "ok"
    assert result["data"] == payload
    assert result["provider"] == "santiment"


# ---------- null-with-reason --------------------------------------------


def test_exchange_flows_restricted_passes_reason_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "flows",
        OnChainResult(value=None, reason="requires_pro_plan", provider="santiment"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=1)
    assert result == {
        "status": "ok",
        "data": None,
        "reason": "requires_pro_plan",
        "provider": "santiment",
    }


def test_network_metrics_unknown_slug_gives_null_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeProvider()
    fake.set(
        "network",
        OnChainResult(value=None, reason="unknown_slug", provider="santiment"),
    )
    _install(monkeypatch, fake)
    result = onchain_server.get_network_metrics("FAKECOIN/USDT")
    assert result["data"] is None
    assert result["reason"] == "unknown_slug"


# ---------- argument validation ------------------------------------------


def test_negative_window_is_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    result = onchain_server.get_exchange_flows("BTC/USDT", window_days=0)
    assert result == {"status": "error", "reason": "invalid_window"}


def test_whale_threshold_too_low_is_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeProvider()
    _install(monkeypatch, fake)
    result = onchain_server.get_whale_activity("BTC/USDT", threshold_usd=50_000)
    assert result == {"status": "error", "reason": "threshold_too_low"}


# ---------- auth-error surfaces as envelope ------------------------------


def test_missing_api_key_surfaces_auth_error_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Ensure singleton is None and the env var is missing — server should
    # return a null-with-reason envelope instead of crashing.
    monkeypatch.setattr(onchain_server, "_provider", None)
    monkeypatch.delenv("SANTIMENT_API_KEY", raising=False)
    result = onchain_server.get_network_metrics("BTC/USDT")
    assert result["status"] == "ok"
    assert result["data"] is None
    assert result["reason"] == "auth_error"
    assert result["provider"] == "santiment"
