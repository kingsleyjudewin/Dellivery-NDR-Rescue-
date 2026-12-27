"""Keeps each TMS key under its rate limit. In memory, so one process is assumed (ARCHITECTURE.md).

Calls that can wait (read-backs and background work) stop early, so that the last places in a busy
minute go to the calls a customer's write needs.
"""
import asyncio
import time
from collections import deque


class Limiter:
    def __init__(self, limit=28, background_limit=12, window=60.0, clock=time.monotonic, sleep=asyncio.sleep,
                 write_reserve=8):
        self.limit, self.background_limit, self.window = limit, background_limit, window
        self.open_to_waiting = max(1, limit - write_reserve)
        self.clock, self.sleep = clock, sleep
        self.sent: dict[str, deque[tuple[float, bool]]] = {}
        self.blocked_until: dict[str, float] = {}

    def pause(self, tenant: str, seconds: float) -> None:
        """The TMS said 429: nothing goes out for this key until then."""
        self.blocked_until[tenant] = max(self.blocked_until.get(tenant, 0), self.clock() + seconds)

    def wait_time(self, tenant: str, background: bool = False, can_wait: bool = False) -> float:
        now = self.clock()
        calls = self.sent.setdefault(tenant, deque())
        while calls and now - calls[0][0] >= self.window:
            calls.popleft()
        waits = [self.blocked_until.get(tenant, 0) - now]
        if len(calls) >= self.limit:
            waits.append(calls[0][0] + self.window - now)
        behind = [at for at, was_background in calls if was_background]
        if background and len(behind) >= self.background_limit:
            waits.append(behind[0] + self.window - now)
        if (background or can_wait) and len(calls) >= self.open_to_waiting:  # wait until the minute is less busy
            waits.append(calls[len(calls) - self.open_to_waiting][0] + self.window - now)
        return max(0.0, *waits)

    async def acquire(self, tenant: str, deadline: float, background: bool = False, can_wait: bool = False) -> bool:
        """False if no call is possible before the deadline."""
        while (wait := self.wait_time(tenant, background, can_wait)) > 0:
            if self.clock() + wait > deadline:
                return False
            await self.sleep(wait)
        self.sent[tenant].append((self.clock(), background))
        return True
