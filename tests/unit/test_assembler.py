"""Tests for caimts.snapshots.assembler — synthetic MCP envelope → snapshot dict conversion."""

from __future__ import annotations

from typing import Any

from caimts.snapshots.assembler import (
    assemble_derivatives,
    assemble_news_sentiment,
    assemble_onchain,
    assemble_per_asset_responses,
    assemble_snapshot_dict,
    assemble_ta,
    round_ta,
)

# ---------------------------------------------------------------------------
# round_ta
# ---------------------------------------------------------------------------


class TestRoundTA:
    def test_none_passthrough(self) -> None:
        assert round_ta(None) is None

    def test_zero_is_zero(self) -> None:
        assert round_ta(0.0) == 0.0

    def test_small_macd_histogram_preserves_signal(self) -> None:
        assert round_ta(-0.002909730293055501) == -0.00291

    def test_large_price_3_sigfigs(self) -> None:
        assert round_ta(76435.95) == 76400.0

    def test_rsi_2_sigfigs_visible(self) -> None:
        assert round_ta(34.926064168634724) == 34.9

    def test_ema_mid_range(self) -> None:
        assert round_ta(1.4009417584383994) == 1.40

    def test_negative_value(self) -> None:
        assert round_ta(-336.63759377071983) == -337.0

    def test_custom_sigfigs(self) -> None:
        assert round_ta(123.456, sigfigs=4) == 123.5
        assert round_ta(0.00123456, sigfigs=2) == 0.0012


# ---------------------------------------------------------------------------
# _extract_data helpers (tested indirectly via assembly functions)
# ---------------------------------------------------------------------------


def _ok_envelope(data: Any) -> dict[str, Any]:
    return {"status": "ok", "data": data, "reason": None}


def _null_envelope(reason: str) -> dict[str, Any]:
    return {"status": "ok", "data": None, "reason": reason, "provider": "test"}


def _error_envelope(reason: str) -> dict[str, Any]:
    return {"status": "error", "reason": reason}


# ---------------------------------------------------------------------------
# TA assembly
# ---------------------------------------------------------------------------


class TestAssembleTA:
    def test_full_success_all_timeframes(self) -> None:
        ms = _ok_envelope({"last": 1.38, "percentage_24h": -1.15, "quote_volume": 74136937.87})
        i4 = _ok_envelope(
            {
                "rsi": 34.93,
                "macd": -0.013,
                "signal": -0.010,
                "hist": -0.0029,
                "ema20": 1.40,
                "ema50": 1.41,
                "sma50": 1.42,
                "sma200": 1.37,
                "lower": 1.36,
                "middle": 1.41,
                "upper": 1.45,
                "atr": 0.014,
            }
        )
        i1 = _ok_envelope(
            {
                "rsi": 46.11,
                "macd": 0.007,
                "signal": 0.011,
                "hist": -0.0045,
                "ema20": 1.40,
                "ema50": 1.41,
                "sma50": 1.39,
                "sma200": 1.82,
                "lower": 1.33,
                "middle": 1.40,
                "upper": 1.48,
                "atr": 0.044,
            }
        )
        iw = _ok_envelope(
            {
                "rsi": 36.06,
                "macd": -0.237,
                "signal": -0.257,
                "hist": 0.020,
                "ema20": 1.59,
                "ema50": 1.87,
                "sma50": 2.18,
                "sma200": 1.16,
                "lower": 1.01,
                "middle": 1.57,
                "upper": 2.12,
                "atr": 0.241,
            }
        )

        result = assemble_ta(ms, i4, i1, iw)

        # Market summary
        assert result["last"] == 1.38
        assert result["percentage_24h"] == -1.15
        assert result["quote_volume"] == 74100000.0  # 3 sigfigs

        # 4h indicators
        assert result["rsi_4h_latest"] == 34.9
        assert result["macd_4h_latest"] == {"macd": -0.013, "signal": -0.01, "histogram": -0.0029}
        assert result["bbands_4h_latest"] == {"lower": 1.36, "middle": 1.41, "upper": 1.45}
        assert result["atr_4h_latest"] == 0.014

        # 1d indicators
        assert result["rsi_1d_latest"] == 46.1
        assert result["macd_1d_latest"]["histogram"] == -0.0045  # type: ignore[index]

        # 1w indicators
        assert result["rsi_1w_latest"] == 36.1
        assert result["macd_1w_latest"]["histogram"] == 0.02  # type: ignore[index]

    def test_market_summary_error_produces_error_key(self) -> None:
        ms = _error_envelope("market_data_unavailable")
        result = assemble_ta(ms, None, None, None)
        assert result["error"] == "market_data_unavailable"
        assert result["last"] is None

    def test_null_indicators_produce_none_values(self) -> None:
        ms = _ok_envelope({"last": 1.0, "percentage_24h": None, "quote_volume": None})
        result = assemble_ta(ms, None, None, None)
        assert result["rsi_4h_latest"] is None
        assert result["macd_4h_latest"] is None
        assert result["bbands_4h_latest"] is None

    def test_partial_indicators(self) -> None:
        """Indicators with some nulls should handle gracefully."""
        ms = _ok_envelope({"last": 100.0, "percentage_24h": 1.0, "quote_volume": 5000.0})
        i4 = _ok_envelope({"rsi": 50.0})  # Only RSI, no macd/bbands/etc
        result = assemble_ta(ms, i4, None, None)
        assert result["rsi_4h_latest"] == 50.0
        assert result["ema20_4h_latest"] is None


# ---------------------------------------------------------------------------
# On-chain assembly
# ---------------------------------------------------------------------------


class TestAssembleOnchain:
    def test_full_success(self) -> None:
        result = assemble_onchain(
            _ok_envelope({"daily_active_addresses_latest": 1000}),
            _ok_envelope({"chain": "Bitcoin", "current_tvl": 5e9}),
            _ok_envelope({"total_volume": 1e8}),
            _ok_envelope({"current_supply_usd": 2e9, "net_flow": 1e6}),
        )
        assert result["network_metrics"] == {"daily_active_addresses_latest": 1000}
        assert result["network_metrics_reason"] is None
        assert result["chain_tvl"] == {"chain": "Bitcoin", "current_tvl": 5e9}
        assert result["chain_tvl_reason"] is None
        assert result["dex_volume"] == {"total_volume": 1e8}
        assert result["dex_volume_reason"] is None
        assert result["stablecoin_supply"] == {"current_supply_usd": 2e9, "net_flow": 1e6}
        assert result["stablecoin_supply_reason"] is None

    def test_null_with_reason_pattern(self) -> None:
        result = assemble_onchain(
            _ok_envelope({"daily_active_addresses_latest": 500}),
            _null_envelope("not_a_defi_chain"),
            _null_envelope("not_a_defi_chain"),
            _error_envelope("http_error"),
        )
        assert result["network_metrics"] is not None
        assert result["network_metrics_reason"] is None
        assert result["chain_tvl"] is None
        assert result["chain_tvl_reason"] == "not_a_defi_chain"
        assert result["dex_volume"] is None
        assert result["dex_volume_reason"] == "not_a_defi_chain"
        assert result["stablecoin_supply"] is None
        assert result["stablecoin_supply_reason"] == "http_error"

    def test_all_eight_keys_always_present(self) -> None:
        result = assemble_onchain(None, None, None, None)
        assert set(result.keys()) == {
            "network_metrics",
            "network_metrics_reason",
            "chain_tvl",
            "chain_tvl_reason",
            "dex_volume",
            "dex_volume_reason",
            "stablecoin_supply",
            "stablecoin_supply_reason",
        }


# ---------------------------------------------------------------------------
# Derivatives assembly
# ---------------------------------------------------------------------------


class TestAssembleDerivatives:
    def test_full_series_extracts_latest_entry(self) -> None:
        fr_series = [
            {"funding_rate": 0.01, "timestamp_ms": 1},
            {"funding_rate": 0.02, "timestamp_ms": 2},
            {"funding_rate": 0.03, "timestamp_ms": 3},  # <-- latest
        ]
        oi_series = [
            {"open_interest_amount": 1000},
            {"open_interest_amount": 2000},  # <-- latest
        ]
        lsr_series = [
            {"long_short_ratio": 1.5},
            {"long_short_ratio": 1.6},  # <-- latest
        ]

        result = assemble_derivatives(
            _ok_envelope(fr_series),
            _ok_envelope(oi_series),
            _ok_envelope(lsr_series),
        )
        assert result["funding_rate"] == {"funding_rate": 0.03, "timestamp_ms": 3}
        assert result["open_interest"] == {"open_interest_amount": 2000}
        assert result["long_short_ratio"] == {"long_short_ratio": 1.6}

    def test_liquidations_always_null_with_reason(self) -> None:
        result = assemble_derivatives(None, None, None)
        assert result["liquidations"] is None
        assert result["liquidations_reason"] == "binance_historical_liquidations_require_auth"

    def test_errors_record_reason(self) -> None:
        result = assemble_derivatives(
            _error_envelope("not_supported"),
            None,
            _error_envelope("not_supported"),
        )
        assert result["funding_rate"] is None
        assert result["funding_rate_reason"] == "not_supported"
        assert result["long_short_ratio_reason"] == "not_supported"


# ---------------------------------------------------------------------------
# News / sentiment assembly
# ---------------------------------------------------------------------------


class TestAssembleNewsSentiment:
    def test_success(self) -> None:
        result = assemble_news_sentiment(
            _ok_envelope([{"headline": "Bitcoin pumps", "source": "cointelegraph"}]),
            _ok_envelope({"score": 0.75, "sample_count": 10}),
        )
        assert result["recent_news"] == [{"headline": "Bitcoin pumps", "source": "cointelegraph"}]
        assert result["recent_news_reason"] is None
        assert result["social_sentiment"] == {"score": 0.75, "sample_count": 10}
        assert result["social_sentiment_reason"] is None

    def test_reddit_auth_missing(self) -> None:
        result = assemble_news_sentiment(
            _ok_envelope([]),
            _null_envelope("reddit_auth_missing"),
        )
        assert result["social_sentiment"] is None
        assert result["social_sentiment_reason"] == "reddit_auth_missing"


# ---------------------------------------------------------------------------
# Per-asset orchestrator
# ---------------------------------------------------------------------------


class TestAssemblePerAssetResponses:
    def test_returns_symbol_and_all_four_panels(self) -> None:
        responses: dict[str, dict[str, Any] | None] = {
            "market_summary": _ok_envelope(
                {"last": 100.0, "percentage_24h": 2.0, "quote_volume": 10000.0}
            ),
            "indicators_4h": _ok_envelope(
                {
                    "rsi": 50.0,
                    "macd": 1.0,
                    "signal": 0.5,
                    "hist": 0.5,
                    "ema20": 99.0,
                    "ema50": 98.0,
                    "sma50": 97.0,
                    "sma200": 95.0,
                    "lower": 94.0,
                    "middle": 96.0,
                    "upper": 98.0,
                    "atr": 1.5,
                }
            ),
            "indicators_1d": _ok_envelope(
                {
                    "rsi": 55.0,
                    "macd": 2.0,
                    "signal": 1.0,
                    "hist": 1.0,
                    "ema20": 95.0,
                    "ema50": 93.0,
                    "sma50": 92.0,
                    "sma200": 90.0,
                    "lower": 88.0,
                    "middle": 91.0,
                    "upper": 94.0,
                    "atr": 2.0,
                }
            ),
            "indicators_1w": _ok_envelope(
                {
                    "rsi": 60.0,
                    "macd": 5.0,
                    "signal": 3.0,
                    "hist": 2.0,
                    "ema20": 80.0,
                    "ema50": 78.0,
                    "sma50": 76.0,
                    "sma200": 70.0,
                    "lower": 65.0,
                    "middle": 75.0,
                    "upper": 85.0,
                    "atr": 4.0,
                }
            ),
            "network_metrics": _ok_envelope({"daily_active_addresses_latest": 500}),
            "chain_tvl": _ok_envelope({"chain": "TestChain", "current_tvl": 1e6}),
            "dex_volume": _null_envelope("not_a_defi_chain"),
            "stablecoin_supply": _null_envelope("not_a_defi_chain"),
            "funding_rate": _ok_envelope([{"funding_rate": 0.01}]),
            "open_interest": _ok_envelope([{"open_interest_amount": 10000}]),
            "long_short_ratio": _ok_envelope([{"long_short_ratio": 1.5}]),
            "recent_news": _ok_envelope([{"headline": "test"}]),
            "social_sentiment": _null_envelope("reddit_auth_missing"),
        }

        symbol, asset = assemble_per_asset_responses("TEST/USDT", responses)

        assert symbol == "TEST/USDT"
        assert "ta" in asset
        assert "onchain" in asset
        assert "derivatives" in asset
        assert "news_sentiment" in asset
        assert asset["ta"]["last"] == 100.0  # type: ignore[index]
        assert asset["onchain"]["network_metrics"] is not None  # type: ignore[index]
        assert asset["onchain"]["dex_volume_reason"] == "not_a_defi_chain"  # type: ignore[index]
        assert (
            asset["derivatives"]["liquidations_reason"]  # type: ignore[index]
            == "binance_historical_liquidations_require_auth"
        )
        assert (
            asset["news_sentiment"]["social_sentiment_reason"]  # type: ignore[index]
            == "reddit_auth_missing"
        )


# ---------------------------------------------------------------------------
# Top-level snapshot dict
# ---------------------------------------------------------------------------


class TestAssembleSnapshotDict:
    def test_minimal_valid_deep_snapshot(self) -> None:
        result = assemble_snapshot_dict(
            scan_id="a3b1c2d4-1111-2222-3333-444455556666",
            mode="deep",
            timestamp="2026-04-29T00:00:00+00:00",
            duration_seconds=120.0,
            watchlist=["BTC/USDT"],
            watchlist_version="abc123",
            prescreen_scores={"BTC/USDT": 0.9},
            candidates=["BTC/USDT"],
            per_asset={
                "BTC/USDT": {
                    "ta": {"last": 76000.0},
                    "onchain": {
                        "network_metrics": {},
                        "network_metrics_reason": None,
                        "chain_tvl": None,
                        "chain_tvl_reason": "not_a_defi_chain",
                        "dex_volume": None,
                        "dex_volume_reason": "not_a_defi_chain",
                        "stablecoin_supply": None,
                        "stablecoin_supply_reason": "not_a_defi_chain",
                    },
                    "derivatives": {
                        "funding_rate": None,
                        "funding_rate_reason": "not_supported",
                        "open_interest": None,
                        "open_interest_reason": "not_supported",
                        "long_short_ratio": None,
                        "long_short_ratio_reason": "not_supported",
                        "liquidations": None,
                        "liquidations_reason": "binance_historical_liquidations_require_auth",
                    },
                    "news_sentiment": {
                        "recent_news": [],
                        "recent_news_reason": None,
                        "social_sentiment": None,
                        "social_sentiment_reason": "reddit_auth_missing",
                    },
                }
            },
            market_pulse_summary="Fear & Greed: 26 (Fear)",
        )

        assert result["schema_version"] == "1.0"
        assert result["mode"] == "deep"
        assert result["signals_generated"] == []
        assert result["candidates"] == ["BTC/USDT"]
        assert "BTC/USDT" in result["per_asset"]  # type: ignore[operator]
        assert result["run_metadata"]["skill_id"] == "caimts-analyze"  # type: ignore[index]
        assert result["per_asset"]["BTC/USDT"]["ta"]["last"] == 76000.0  # type: ignore[index]

    _EMPTY_ASSET = {"ta": {}, "onchain": {}, "derivatives": {}, "news_sentiment": {}}

    def test_signals_generated_defaults_to_empty_list(self) -> None:
        """When signals_generated is not passed, it defaults to [] (011a compat)."""
        result = assemble_snapshot_dict(
            scan_id="a",
            mode="deep",
            timestamp="2026-04-29T00:00:00+00:00",
            duration_seconds=1.0,
            watchlist=["BTC/USDT"],
            watchlist_version="v1",
            prescreen_scores={"BTC/USDT": 0.5},
            candidates=["BTC/USDT"],
            per_asset={"BTC/USDT": self._EMPTY_ASSET},
            market_pulse_summary=None,
        )
        assert result["signals_generated"] == []

    def test_signals_generated_populated_by_caller(self) -> None:
        """STORY-011b callers pass signal IDs from mcp__analyst__write_signal."""
        signal_ids = ["sig-a1b2", "sig-c3d4"]
        result = assemble_snapshot_dict(
            scan_id="a",
            mode="deep",
            timestamp="2026-04-29T00:00:00+00:00",
            duration_seconds=1.0,
            watchlist=["BTC/USDT"],
            watchlist_version="v1",
            prescreen_scores={"BTC/USDT": 0.5},
            candidates=["BTC/USDT"],
            per_asset={"BTC/USDT": self._EMPTY_ASSET},
            market_pulse_summary=None,
            signals_generated=signal_ids,
        )
        assert result["signals_generated"] == ["sig-a1b2", "sig-c3d4"]

    def test_signals_generated_explicit_none(self) -> None:
        """Passing None explicitly should still yield []."""
        result = assemble_snapshot_dict(
            scan_id="a",
            mode="deep",
            timestamp="2026-04-29T00:00:00+00:00",
            duration_seconds=1.0,
            watchlist=["BTC/USDT"],
            watchlist_version="v1",
            prescreen_scores={"BTC/USDT": 0.5},
            candidates=["BTC/USDT"],
            per_asset={"BTC/USDT": self._EMPTY_ASSET},
            market_pulse_summary=None,
            signals_generated=None,
        )
        assert result["signals_generated"] == []

    def test_round_trips_through_snapshot_model(self) -> None:
        from caimts.common.models import Snapshot

        result = assemble_snapshot_dict(
            scan_id="a3b1c2d4-1111-2222-3333-444455556666",
            mode="deep",
            timestamp="2026-04-29T00:00:00+00:00",
            duration_seconds=120.0,
            watchlist=["BTC/USDT", "ETH/USDT"],
            watchlist_version="v1-abc",
            prescreen_scores={"BTC/USDT": 0.8, "ETH/USDT": 0.6},
            candidates=["BTC/USDT"],
            per_asset={
                "BTC/USDT": {
                    "ta": {"rsi_4h_latest": 35.0},
                    "onchain": {
                        "network_metrics": None,
                        "network_metrics_reason": "no_coverage",
                        "chain_tvl": None,
                        "chain_tvl_reason": "not_a_defi_chain",
                        "dex_volume": None,
                        "dex_volume_reason": "not_a_defi_chain",
                        "stablecoin_supply": None,
                        "stablecoin_supply_reason": "not_a_defi_chain",
                    },
                    "derivatives": {
                        "funding_rate": None,
                        "funding_rate_reason": "not_supported",
                        "open_interest": None,
                        "open_interest_reason": "not_supported",
                        "long_short_ratio": None,
                        "long_short_ratio_reason": "not_supported",
                        "liquidations": None,
                        "liquidations_reason": "binance_historical_liquidations_require_auth",
                    },
                    "news_sentiment": {
                        "recent_news": [],
                        "recent_news_reason": None,
                        "social_sentiment": None,
                        "social_sentiment_reason": "reddit_auth_missing",
                    },
                }
            },
            market_pulse_summary="All quiet.",
            signals_generated=["sig-abc123"],
        )

        snapshot = Snapshot(**result)  # type: ignore[arg-type]
        assert snapshot.scan_id == "a3b1c2d4-1111-2222-3333-444455556666"
        assert snapshot.mode == "deep"  # use_enum_values=True → str, not enum
        assert snapshot.prescreen_scores == {"BTC/USDT": 0.8, "ETH/USDT": 0.6}
        assert snapshot.signals_generated == ["sig-abc123"]
