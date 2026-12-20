"""Where the signing key comes from, and when it is read again.

The key is built by `secure-*.js`, which `main-*.js` imports and the home page
names, all under a per-build path. So reading it is a chain of three fetches
and then the script engine, and it has to be redone when the site ships a new
build (it rotates the key then) or moves to another host.

A failed read backs off for a minute rather than retrying on every request:
without that, a site whose layout changed would turn each search into three
fetches and a script run that cannot succeed.
"""

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urljoin, urlsplit

import httpx

from app.sources.comix.jskey import KeyReadError, read_key
from app.sources.comix.sign import SiteKey

READ_RETRY_SECONDS = 60.0
BACKOFF_MESSAGE = "Couldn't read the site's key, try again later"

_MAIN_SCRIPT = re.compile(r"""<script[^>]+src=["']([^"']*/dist/main-[^"']+\.js)["']""")
_BUILD_ID = re.compile(r"^main-([a-z0-9]+)-")
_SECURE_IMPORT = re.compile(r"""\./(secure-[\w-]+\.js)""")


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
        self._cached: SiteKey | None = None
        self._retry_at: float | None = None
        self._reread_for: str | None = None

    async def current(self) -> SiteKey:
        async with self._lock:
            home = self._base_url().rstrip("/") + "/"
            host = urlsplit(home).netloc
            if self._cached is not None and self._cached.host == host:
                return self._cached
            if self._retry_at is not None and self._clock() < self._retry_at:
                raise KeyReadError(BACKOFF_MESSAGE)
            try:
                self._cached = await self._extract(home, host)
            except httpx.HTTPError as exc:
                # A 404 on a script is the site shipping a build mid-read, not a
                # missing chapter, and callers map a bare HTTP error to the latter.
                self._retry_at = self._clock() + READ_RETRY_SECONDS
                raise KeyReadError(f"fetching the site's key scripts failed: {exc}") from exc
            except KeyReadError:
                self._retry_at = self._clock() + READ_RETRY_SECONDS
                raise
            return self._cached

    async def retire(self) -> None:
        async with self._lock:
            self._cached = None

    async def note_build(self, build_id: str | None) -> None:
        """The site names its build on every answer; a newer one means a new key.

        Compared as base-36 numbers because that is how the extension orders them.
        An id seen once is not acted on twice, or a site that reports a build
        newer than the one its own page names would be re-read on every request.
        """
        if not build_id:
            return
        async with self._lock:
            if self._cached is None or self._cached.build is None:
                return
            if build_id == self._reread_for:
                return
            theirs, ours = _base36(build_id), _base36(self._cached.build)
            if theirs is not None and ours is not None and theirs > ours:
                self._reread_for = build_id
                self._cached = None

    async def _extract(self, home: str, host: str) -> SiteKey:
        page = await self._fetch(home)
        main = _MAIN_SCRIPT.search(page)
        if main is None:
            raise KeyReadError("the home page names no main-*.js script; the site's layout changed")
        main_url = urljoin(home, main.group(1))
        build = _BUILD_ID.match(main_url.rsplit("/", 1)[-1])
        if build is None:
            raise KeyReadError(f"could not read a build id from {main_url}")
        imported = _SECURE_IMPORT.search(await self._fetch(main_url))
        if imported is None:
            raise KeyReadError("main-*.js imports no secure-*.js; the site's layout changed")
        secure = await self._fetch(urljoin(main_url, imported.group(1)))
        # Off the event loop: the script is CPU work with a twenty second limit.
        kid, material = await asyncio.to_thread(read_key, secure, base_url=home.rstrip("/"))
        return SiteKey.of(kid, material, build=build.group(1), host=host)


def _base36(value: str) -> int | None:
    try:
        return int(value, 36)
    except ValueError:
        return None
