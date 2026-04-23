"""Tests for caimts.common.rate_limit.TokenBucket."""

from __future__ import annotations

import time

import pytest

from caimts.common.rate_limit import TokenBucket


def test_starts_at_full_capacity() -> None:
    bucket = TokenBucket(capacity=5, refill_rate=1, refill_interval_seconds=1)
    assert bucket.remaining() == 5


def test_acquire_consumes_tokens() -> None:
    bucket = TokenBucket(capacity=3, refill_rate=1, refill_interval_seconds=60)
    assert bucket.acquire() is True
    assert bucket.acquire() is True
    assert bucket.acquire() is True
    # Drained — next acquire fails (and any refill in the elapsed test time is negligible)
    assert bucket.acquire() is False


def test_acquire_multiple_tokens_at_once() -> None:
    bucket = TokenBucket(capacity=5, refill_rate=1, refill_interval_seconds=60)
    assert bucket.acquire(tokens=5) is True
    assert bucket.acquire() is False


def test_refill_over_time() -> None:
    # 10 tokens/sec → after ~0.2s we should have at least 1 token back.
    bucket = TokenBucket(capacity=5, refill_rate=10, refill_interval_seconds=1)
    bucket.acquire(tokens=5)
    assert bucket.acquire() is False
    time.sleep(0.25)
    assert bucket.acquire() is True


def test_capacity_is_upper_bound() -> None:
    # Even after a long wait, bucket never exceeds capacity.
    bucket = TokenBucket(capacity=3, refill_rate=1000, refill_interval_seconds=1)
    time.sleep(0.05)
    assert bucket.remaining() == 3


def test_invalid_parameters_rejected() -> None:
    with pytest.raises(ValueError):
        TokenBucket(capacity=0, refill_rate=1, refill_interval_seconds=1)
    with pytest.raises(ValueError):
        TokenBucket(capacity=1, refill_rate=0, refill_interval_seconds=1)
    with pytest.raises(ValueError):
        TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=0)

    bucket = TokenBucket(capacity=1, refill_rate=1, refill_interval_seconds=1)
    with pytest.raises(ValueError):
        bucket.acquire(tokens=0)
