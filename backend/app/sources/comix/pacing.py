"""Spacing for chapter-list requests.

Upstream waits 2.5 to 5 seconds between them unless a site cookie is present,
because the site raises its Turnstile check on a client that pages through
chapter lists quickly. Seen here too: a search went through and the very next
chapter-list call was refused with `captcha_required`.
"""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable


class RequestPacer:
    def __init__(
        self,
        min_gap: float = 2.5,
        max_gap: float = 5.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rand: Callable[[float, float], float] = random.uniform,
    ) -> None:
        self._min, self._max = min_gap, max_gap
        self._clock, self._sleep, self._rand = clock, sleep, rand
        self._next = 0.0

    async def wait(self) -> None:
        # The slot is claimed before sleeping, so concurrent callers queue behind
        # each other instead of all waking at once.
        now = self._clock()
        start = max(now, self._next)
        self._next = start + self._rand(self._min, self._max)
        if start > now:
            await self._sleep(start - now)
