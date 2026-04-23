"""Token-bucket rate limiter for MCP servers (NFR-009)."""

from __future__ import annotations

import threading
import time


class TokenBucket:
    """Thread-safe token bucket.

    capacity: max tokens the bucket holds.
    refill_rate: tokens added per refill_interval_seconds.
    refill_interval_seconds: cadence for refill arithmetic (tokens accrue
        continuously — the interval just defines the rate unit).

    Example: capacity=60, refill_rate=60, refill_interval_seconds=60
    means "60 tokens per 60 seconds" (Reddit's 60/min limit).
    """

    def __init__(
        self,
        capacity: int,
        refill_rate: float,
        refill_interval_seconds: float,
    ) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if refill_rate <= 0:
            raise ValueError("refill_rate must be positive")
        if refill_interval_seconds <= 0:
            raise ValueError("refill_interval_seconds must be positive")

        self._capacity = capacity
        self._tokens_per_second = refill_rate / refill_interval_seconds
        self._tokens: float = float(capacity)
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def _refill_locked(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        if elapsed <= 0:
            return
        self._tokens = min(self._capacity, self._tokens + elapsed * self._tokens_per_second)
        self._last_refill = now

    def acquire(self, tokens: int = 1) -> bool:
        """Non-blocking. Returns True if tokens were consumed, False otherwise."""
        if tokens <= 0:
            raise ValueError("tokens must be positive")
        with self._lock:
            self._refill_locked()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def remaining(self) -> int:
        """Integer floor of currently available tokens (after refill)."""
        with self._lock:
            self._refill_locked()
            return int(self._tokens)
