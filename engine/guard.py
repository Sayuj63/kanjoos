"""Abuse protection, so a hosted copy cannot burn through the free Groq quota.

- MAX_CHARS: longest prompt we accept.
- Sliding-window rate limit per client IP: remember the timestamps of recent LLM
  requests, forget those older than the window, refuse if too many remain.

Limitation (honest): Vercel may run several copies of the function, and each copy
has its own memory, so this is a per-instance limit, not a perfect global one.
A shared store like Redis would fix that.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque

MAX_CHARS = 8000
MIN_CHARS = 40
WINDOW_SECONDS = 600            # 10 minutes
LIMITS = {"reduce": 6, "test": 4}  # LLM-using requests per IP per window

_hits: dict[tuple[str, str], deque] = defaultdict(deque)


def check_rate(ip: str, bucket: str) -> int:
    """Returns 0 if allowed (and records the hit), else seconds until a slot frees up."""
    now = time.time()
    q = _hits[(ip, bucket)]
    while q and now - q[0] > WINDOW_SECONDS:
        q.popleft()
    if len(q) >= LIMITS[bucket]:
        return int(WINDOW_SECONDS - (now - q[0])) + 1
    q.append(now)
    return 0
