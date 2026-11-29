"""Remembers which sources have been failing, so a search stops asking them.

A match_search or suggest_build run asks every enabled source about every title.
When a site is down, blocked or gone (a 403, a 522, a name that no longer
resolves) it fails the same way for every title in the list, and one run logged
the same five failures per seed for dozens of seeds. The failures were never
news after the first one, and each cost a request, a timeout's worth of waiting
and a line that buried the sources that did answer.

State is per process and in memory. It is a politeness cache, not a record: a
restart forgets it and costs one more round of failures, which is cheaper than a
table every handler would have to keep honest. sources/ stays free of the
database either way.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

# Three in a row rather than one: a single 5xx or a timeout is routine for a
# scraped site, and benching it for that would hide a source that mostly works.
FAILURES_TO_TRIP = 3
COOLDOWN_SECONDS = 600.0


@dataclass
class _State:
    failures: int = 0
    benched_until: float = 0.0


class SourceHealth:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._state: dict[str, _State] = {}

    def allows(self, site: str) -> bool:
        """False while the site is benched. Once the cooldown ends one request is
        let through; if it fails the count is still past the threshold, so the
        site is benched again at once instead of earning three more tries."""
        state = self._state.get(site)
        return state is None or self._clock() >= state.benched_until

    def record_success(self, site: str) -> None:
        self._state.pop(site, None)

    def record_failure(self, site: str) -> bool:
        """Count a failure; True when this one benched the site, so the caller
        can say so once rather than on every skipped search after it."""
        state = self._state.setdefault(site, _State())
        state.failures += 1
        if state.failures < FAILURES_TO_TRIP:
            return False
        state.benched_until = self._clock() + COOLDOWN_SECONDS
        return True


def describe(exc: BaseException) -> str:
    """The message, or the class name when there is none.

    `id.dojingnet search failed:` ended in nothing, because some httpx errors
    carry an empty string; a log line that says no more than that is no
    diagnosis at all.
    """
    return str(exc).strip() or type(exc).__name__


health = SourceHealth()
