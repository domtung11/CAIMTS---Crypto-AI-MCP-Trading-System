"""VADER-based sentiment scoring + keyword matching for STORY-005.

Two classes live here:

- `SentimentScorer` — thin wrapper around VADER's
  `SentimentIntensityAnalyzer` with a crypto-slang lexicon booster.
  Default VADER was trained on generic social media; the booster teaches
  it that ``rekt`` is very negative and ``moon`` is very positive.
  Scores are in ``[-1.0, +1.0]`` (VADER's ``compound`` value) and are
  deterministic — same text always scores the same.

- `KeywordMatcher` — case-insensitive word-boundary matcher so
  ``ETH`` doesn't match ``method`` and ``BTC`` doesn't match ``abtcx``.
  Compiles one regex per symbol, caches it for the life of the matcher.

The matcher is the critical piece: without word boundaries, keyword
filtering surfaces noise on every call. The explicit regex tests in
`test_news_keyword_matcher.py` pin the boundary behaviour.
"""

from __future__ import annotations

import re
from typing import Any

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# Crypto-native slang that vanilla VADER gets wrong. Values mirror
# VADER's own intensity scale (-4..+4). Updated via
# `SentimentIntensityAnalyzer.lexicon.update()` at scorer construction.
CRYPTO_LEXICON_BOOSTER: dict[str, float] = {
    # Strong negatives.
    "rekt": -3.5,
    "rug": -3.5,
    "rugpull": -3.5,
    "rugged": -3.5,
    "scam": -3.5,
    "shitcoin": -3.0,
    "shill": -2.0,
    "ngmi": -2.5,
    "cope": -1.5,
    "dump": -2.0,
    "dumping": -2.0,
    "dumped": -2.0,
    "bearish": -2.5,
    "capitulation": -3.0,
    "liquidated": -3.0,
    "liq": -2.5,
    # Strong positives.
    "moon": 2.5,
    "mooning": 2.5,
    "pump": 1.5,
    "pumping": 1.5,
    "pumped": 1.5,
    "wagmi": 3.0,
    "lfg": 2.5,
    "bullish": 2.5,
    "hodl": 1.5,
    "hodling": 1.5,
    "bullrun": 2.5,
    "breakout": 2.0,
    "ath": 1.5,
}


class SentimentScorer:
    """VADER scorer with crypto-slang booster applied at construction."""

    def __init__(
        self,
        analyzer: SentimentIntensityAnalyzer | None = None,
        booster: dict[str, float] | None = None,
    ) -> None:
        self._analyzer = analyzer if analyzer is not None else SentimentIntensityAnalyzer()
        lex_update = booster if booster is not None else CRYPTO_LEXICON_BOOSTER
        # VADER's lexicon is case-insensitive in practice: it lowercases
        # tokens during scoring, so lowercase keys in our booster.
        self._analyzer.lexicon.update({k.lower(): float(v) for k, v in lex_update.items()})

    def score(self, text: str) -> float:
        """Return VADER's `compound` score in [-1.0, +1.0].

        Returns 0.0 on empty / whitespace-only input.
        """
        if not text or not text.strip():
            return 0.0
        scores: dict[str, Any] = self._analyzer.polarity_scores(text)
        raw = scores.get("compound", 0.0)
        try:
            return float(raw)
        except (TypeError, ValueError):
            return 0.0

    def aggregate(self, texts: list[str]) -> float:
        """Mean compound score across many texts, rounded to 3 decimals.

        Empty input → 0.0. Invidual empty strings contribute 0.0.
        """
        if not texts:
            return 0.0
        scored = [self.score(t) for t in texts]
        mean = sum(scored) / len(scored)
        return round(mean, 3)


class KeywordMatcher:
    """Case-insensitive word-boundary matcher for asset keywords.

    Backed by a compiled regex per symbol. ``ETH`` matches "eth is up"
    and "Ethereum pumped" (when both ``eth`` and ``ethereum`` are listed
    as keywords) but not "the method failed". Compiled regexes are
    cached — adding a symbol doesn't recompile existing ones.
    """

    def __init__(self, asset_keywords: dict[str, list[str]]) -> None:
        self._asset_keywords = {
            self._canonical(sym): [kw for kw in kws if kw.strip()]
            for sym, kws in asset_keywords.items()
        }
        self._compiled: dict[str, re.Pattern[str]] = {}

    @staticmethod
    def _canonical(symbol: str) -> str:
        return symbol.strip().upper().split("/", 1)[0]

    def has_keywords(self, symbol: str) -> bool:
        """Return True if `symbol` has any configured keywords."""
        key = self._canonical(symbol)
        kws = self._asset_keywords.get(key)
        return bool(kws)

    def keywords_for(self, symbol: str) -> list[str]:
        key = self._canonical(symbol)
        return list(self._asset_keywords.get(key, []))

    def _pattern(self, symbol: str) -> re.Pattern[str] | None:
        key = self._canonical(symbol)
        cached = self._compiled.get(key)
        if cached is not None:
            return cached
        kws = self._asset_keywords.get(key)
        if not kws:
            return None
        # Escape each keyword; `\b` boundaries ensure "eth" doesn't
        # match inside "method". `re.IGNORECASE` so we match "ETH",
        # "eth", "Eth" interchangeably.
        escaped = "|".join(re.escape(k) for k in kws)
        pattern = re.compile(rf"\b(?:{escaped})\b", re.IGNORECASE)
        self._compiled[key] = pattern
        return pattern

    def matches(self, text: str, symbol: str) -> bool:
        """Return True if any keyword for `symbol` appears in `text`."""
        if not text:
            return False
        pattern = self._pattern(symbol)
        if pattern is None:
            return False
        return pattern.search(text) is not None
