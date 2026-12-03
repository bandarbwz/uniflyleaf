"""Conservative per-client pacing, not an organization-wide billing control."""

import math
import time
from collections import deque
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime


def retry_seconds(value):
    """Parse Retry-After seconds/date without ever displaying an untrusted header."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(value)
            seconds = (date - datetime.now(UTC)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(math.ceil(seconds), 604800)


class RequestBudget:
    """Reserve UTF-8 bytes plus output tokens and overhead as a conservative estimate."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = deque()
        self.blocked_until = 0

    def reserve(self, size):
        now = self.clock()
        while self.entries and self.entries[0][0] <= now - 60:
            self.entries.popleft()
        if size > 7400:
            raise ValueError("Request exceeds the conservative local token budget.")
        wait = max(0, self.blocked_until - now)
        if sum(n for _, n in self.entries) + size > 7400:
            wait = max(wait, self.entries[0][0] + 60 - now)
        if wait > 0:
            raise ValueError(f"Please wait {math.ceil(wait)} seconds; no request sent.")
        self.entries.append((now, size))

    def cooldown(self, seconds):
        self.blocked_until = max(self.blocked_until, self.clock() + seconds)
