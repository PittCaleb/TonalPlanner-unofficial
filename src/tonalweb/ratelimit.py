"""A small in-memory limit on sign-in attempts, so the site can't be used to guess passwords against Tonal."""

import time
from collections import defaultdict, deque
from typing import Deque, Dict


class AttemptLimiter:
    def __init__(self, max_attempts: int = 10, window_seconds: int = 600):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        """Records an attempt for `key` and says whether it is within the limit."""
        now = time.monotonic()
        attempts = self._attempts[key]
        while attempts and attempts[0] <= now - self.window_seconds:
            attempts.popleft()
        if len(attempts) >= self.max_attempts:
            return False
        attempts.append(now)
        return True
