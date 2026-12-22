"""Where the signing keys come from, and when they are read again.

The home page names `polyfill-*.js` under a per-build path, that script imports a
small runtime beside it, and running the two yields the keys (`jskeys.py`). The
site rebuilds daily and rotates them then, so a key is kept only until a request
answers `key_retired`.

A failed read backs off for a minute rather than retrying on every request:
without that, a site whose layout changed would turn each search into several
fetches and a script run that cannot succeed.
"""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.sources.mangafire.jskeys import KeyReadError, import_specs, read_keys

READ_RETRY_SECONDS = 60.0
BACKOFF_MESSAGE = "Couldn't read the site's keys, try again later"
MAX_IMPORTS = 8

_SCRIPT = re.compile(r"""https:[^"']+/polyfill-[^"']+\.js""")


@dataclass(frozen=True)
class SiteKeys:
    prefix: str
    sign: bytes
    data: bytes


class KeyStore:
    def __init__(
        self,
        fetch_text: Callable[[str], Awaitable[str]],
        base_url: Callable[[], str],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._fetch = fetch_text
        self._base_url = base_url
        self._clock = clock
        self._lock = asyncio.Lock()
        self._cached: SiteKeys | None = None
        self._retry_at: float | None = None

    async def current(self) -> SiteKeys:
        async with self._lock:
            if self._cached is not None:
                return self._cached
            if self._retry_at is not None and self._clock() < self._retry_at:
                raise KeyReadError(BACKOFF_MESSAGE)
            try:
                self._cached = await self._extract()
            except httpx.HTTPError as exc:
                # A 404 on a script is the site shipping a build mid-read, not a
                # missing chapter, and callers map a bare HTTP error to the latter.
                self._retry_at = self._clock() + READ_RETRY_SECONDS
                raise KeyReadError(f"fetching the site's key scripts failed: {exc}") from exc
            except KeyReadError:
                self._retry_at = self._clock() + READ_RETRY_SECONDS
                raise
            return self._cached

    async def retire(self, used: SiteKeys) -> None:
        """Forget `used`, unless another request already replaced it.

        Several requests in flight can all be refused by the same retired key;
        only the first should pay for a read.
        """
        async with self._lock:
            if self._cached is used:
                self._cached = None

    async def _extract(self) -> SiteKeys:
        home = self._base_url().rstrip("/") + "/"
        page = await self._fetch(home)
        found = _SCRIPT.search(page)
        if found is None:
            raise KeyReadError("the home page names no polyfill-*.js script; the site's layout changed")
        script_url = found.group(0)
        script = await self._fetch(script_url)

        modules: dict[str, str] = {}
        pending = [(script_url, script)]
        while pending:
            parent_url, source = pending.pop()
            for spec in import_specs(source):
                if spec in modules:
                    continue
                if len(modules) >= MAX_IMPORTS:
                    raise KeyReadError("the site's script imports too many modules")
                modules[spec] = await self._fetch(urljoin(parent_url, spec))
                pending.append((urljoin(parent_url, spec), modules[spec]))

        # Off the event loop: the script is CPU work with a twenty second limit.
        prefix, sign, data = await asyncio.to_thread(
            read_keys, script, modules, base_url=home.rstrip("/")
        )
        return SiteKeys(prefix=prefix, sign=sign, data=data)
