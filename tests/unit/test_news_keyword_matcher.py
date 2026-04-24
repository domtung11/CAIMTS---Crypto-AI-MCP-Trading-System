"""Unit tests for KeywordMatcher — word-boundary regex correctness.

The single most common bug in a keyword filter is substring matching
("ETH" matching "METHOD"). These tests pin that boundary behaviour.
"""

from __future__ import annotations

import pytest

from caimts.mcp_servers.news.sentiment import KeywordMatcher


def _matcher() -> KeywordMatcher:
    return KeywordMatcher(
        {
            "BTC": ["bitcoin", "btc"],
            "ETH": ["ethereum", "eth", "ether"],
            "SOL": ["solana", "sol"],
        }
    )


# ---------- has_keywords / keywords_for ------------------------------------


def test_has_keywords_yes() -> None:
    m = _matcher()
    assert m.has_keywords("BTC") is True
    assert m.has_keywords("btc") is True  # case-insensitive ticker
    assert m.has_keywords("BTC/USDT") is True  # strips quote


def test_has_keywords_no() -> None:
    m = _matcher()
    assert m.has_keywords("UNKNOWN") is False
    assert m.has_keywords("XYZ/USDT") is False
    assert m.has_keywords("") is False


def test_keywords_for_returns_copy() -> None:
    m = _matcher()
    kws = m.keywords_for("ETH")
    kws.append("mutation")
    # Mutation on the returned list doesn't affect the matcher.
    assert "mutation" not in m.keywords_for("ETH")


# ---------- word-boundary correctness --------------------------------------


def test_eth_does_not_match_method() -> None:
    m = _matcher()
    assert m.matches("the method failed", "ETH") is False
    assert m.matches("Method of solving it", "ETH") is False


def test_btc_does_not_match_abtcx() -> None:
    m = _matcher()
    assert m.matches("abtcxyz is a coin?", "BTC") is False


def test_eth_matches_at_word_boundary() -> None:
    m = _matcher()
    assert m.matches("ETH just ripped", "ETH") is True
    assert m.matches("eth dumped", "ETH") is True
    assert m.matches("ethereum hit ATH", "ETH") is True
    assert m.matches("ether prices up", "ETH") is True


def test_btc_matches_variants() -> None:
    m = _matcher()
    assert m.matches("BTC is pumping", "BTC") is True
    assert m.matches("Bitcoin ETF flows surge", "BTC") is True
    assert m.matches("I bought btc", "BTC") is True


def test_matches_inside_punctuation() -> None:
    m = _matcher()
    assert m.matches("BTC, ETH, and SOL all up!", "ETH") is True
    assert m.matches("(eth):breakout", "ETH") is True
    assert m.matches("eth.dev is down", "ETH") is True


def test_empty_text_does_not_match() -> None:
    m = _matcher()
    assert m.matches("", "BTC") is False


def test_unknown_symbol_does_not_match() -> None:
    m = _matcher()
    assert m.matches("XYZ is going nuts", "XYZ") is False


# ---------- caching --------------------------------------------------------


def test_pattern_cached_across_calls() -> None:
    m = _matcher()
    m.matches("first call", "ETH")
    first = m._pattern("ETH")  # noqa: SLF001 — intentional cache inspection
    m.matches("second call", "ETH")
    second = m._pattern("ETH")  # noqa: SLF001
    assert first is second  # same compiled regex instance


# ---------- canonicalization -----------------------------------------------


def test_ticker_canonicalized_to_upper_base() -> None:
    m = _matcher()
    # Various shapes should all hit the same pattern.
    for variant in ("BTC", "btc", "BTC/USDT", " btc/usdt ", "BTC/USD"):
        assert m.matches("bitcoin", variant) is True


# ---------- edge case: special regex chars in keywords ---------------------


def test_keywords_with_regex_metachars_escaped() -> None:
    m = KeywordMatcher({"X": ["a.b", "c+d"]})
    assert m.matches("a.b is a thing", "X") is True
    assert m.matches("aXb", "X") is False  # `.` is literal, not wildcard
    assert m.matches("c+d now", "X") is True
    assert m.matches("cccd", "X") is False


# ---------- asset keywords input robustness --------------------------------


def test_empty_keyword_entries_filtered_at_construction() -> None:
    m = KeywordMatcher({"BTC": ["", "bitcoin", "  "]})
    assert m.keywords_for("BTC") == ["bitcoin"]
    assert m.matches("bitcoin news", "BTC") is True


def test_empty_keyword_list_has_keywords_false() -> None:
    m = KeywordMatcher({"BTC": ["   ", ""]})
    assert m.has_keywords("BTC") is False
    assert m.matches("anything", "BTC") is False


# ---------- regression: literal keyword text ------------------------------


@pytest.mark.parametrize(
    "text,should_match",
    [
        ("eth is up", True),
        ("weth is up", False),  # weth is a different token
        ("the method succeeded", False),
        ("Ethereum conference", True),
    ],
)
def test_boundary_regressions(text: str, should_match: bool) -> None:
    m = _matcher()
    assert m.matches(text, "ETH") is should_match
