"""Thread-safe rate limiter for controlling Gemini API call frequency.

Guarantees strict compliance with RPM (Requests Per Minute) limits (e.g. 22 RPM for
gemini-3.5-flash-lite free/tier allocations) by spacing out consecutive API requests
and dynamically backing off on rate-limit (429) events.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import List, Optional

logger = logging.getLogger(__name__)


class RateLimiter:
    """Thread-safe rate limiter enforcing requests-per-minute (RPM) constraints.

    Provides both:
    1. Minimum interval throttling (spaces consecutive requests by at least 60.0 / RPM seconds).
    2. Sliding window check (ensures no more than RPM requests within any rolling 60-second window).
    3. Adaptive backoff trigger on 429 RESOURCE_EXHAUSTED errors.

    Can be completely disabled or bypassed in unit tests by setting rpm=0 or enabled=False.
    """

    def __init__(
        self,
        rpm: float = 22.0,
        safety_buffer_seconds: float = 0.05,
        enabled: bool = True,
    ) -> None:
        """Initializes the RateLimiter.

        Args:
            rpm: Maximum allowed requests per minute (default: 22.0).
                 If <= 0, rate limiting is disabled.
            safety_buffer_seconds: Extra margin added to interval to prevent edge-condition spikes.
            enabled: Master switch. If False, acquire() returns immediately.
        """
        self.rpm = float(rpm)
        self.safety_buffer = max(0.0, float(safety_buffer_seconds))
        self.enabled = enabled and (self.rpm > 0)
        self.min_interval = (60.0 / self.rpm + self.safety_buffer) if self.enabled else 0.0

        self._lock = threading.Lock()
        self._last_call_time: float = 0.0
        self._cooldown_until: float = 0.0
        self._call_timestamps: List[float] = []

    def acquire(self) -> float:
        """Blocks until it is safe to make an API request under the configured RPM limit.

        Returns:
            The duration in seconds that the caller was throttled (slept).
        """
        if not self.enabled:
            return 0.0

        with self._lock:
            now = time.monotonic()

            # Clean timestamps older than 60 seconds from the sliding window
            cutoff = now - 60.0
            self._call_timestamps = [t for t in self._call_timestamps if t > cutoff]

            wait_interval = 0.0

            # 1. Active 429 backoff cooldown
            if self._cooldown_until > now:
                wait_interval = max(wait_interval, self._cooldown_until - now)

            # 2. Minimum interval between consecutive calls
            if self._last_call_time > 0:
                elapsed_since_last = now - self._last_call_time
                if elapsed_since_last < self.min_interval:
                    wait_interval = max(wait_interval, self.min_interval - elapsed_since_last)

            # 3. Sliding window limit (max RPM calls per 60s)
            if len(self._call_timestamps) >= int(self.rpm):
                oldest_in_window = self._call_timestamps[0]
                window_wait = (oldest_in_window + 60.0 + self.safety_buffer) - now
                if window_wait > wait_interval:
                    wait_interval = window_wait

            # Execute throttle sleep if needed
            if wait_interval > 0:
                time.sleep(wait_interval)
                now = time.monotonic()

            # Record timestamp of this call
            self._last_call_time = now
            self._call_timestamps.append(now)

            return wait_interval

    def record_rate_limit(self, backoff_seconds: float = 5.0) -> None:
        """Informs the rate limiter that an external 429 rate limit occurred, forcing a cooldown.

        Args:
            backoff_seconds: Duration to pause before permitting the next request.
        """
        if not self.enabled:
            return

        with self._lock:
            self._cooldown_until = max(self._cooldown_until, time.monotonic() + backoff_seconds)

    def reset(self) -> None:
        """Resets the internal call tracking state."""
        with self._lock:
            self._last_call_time = 0.0
            self._cooldown_until = 0.0
            self._call_timestamps.clear()
