"""Comix (comix.li).

A JSON API under `/api/v1`. Every request is signed with a key the site builds in
its own script, and answers may be encrypted - see `sign.py`, `crypt.py` and
`keys.py`. The ordinary way in is the one every source has: `SiteClient` clears
Cloudflare through FlareSolverr.

The site also raises a Turnstile check of its own (`captcha_required`). Nothing
here solves it - it is cleared by a person in a browser, who pastes the
`waf_pass` cookie into Settings, as for MangaFire.

Mirrors: the site answers on comix.li, .ws and .st, and any of them may be down.
Path and query are the same on each, and the signature covers only those, so a
request is simply sent to the next host unchanged.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any, ClassVar
from urllib.parse import quote, urlsplit

import httpx

from app.sources.base import Candidate, ChapterRef, ChapterUnavailable, PageRef, Source
from app.sources.comix import parse
from app.sources.comix.crypt import decrypt
from app.sources.comix.keys import KeyStore
from app.sources.comix.pacing import RequestPacer
from app.sources.comix.sign import sign
from app.sources.net import CatalogueRow, SiteClient, get_client

logger = logging.getLogger(__name__)

SITE = parse.SITE
BASE_URL = parse.BASE_URL
MIRRORS = ("https://comix.li", "https://comix.ws", "https://comix.st")

RATE_LIMIT = {"permits": 2, "period_seconds": 1}

API = "/api/v1"
SEARCH_PAGE_SIZE = 28
CHAPTER_PAGE_SIZE = 100

# A guard, not a limit anyone should reach: 50 pages is 5 000 chapters. It exists
# so a site that never reports its last page cannot hold a job lease until it
# expires: chapter_discover does not renew the 900 s lease, and a paced page can
# cost up to five seconds, so 200 pages would outlive it.
MAX_CHAPTER_PAGES = 50

# Shared by every instance: the registry rebuilds the source on each reload, and a
# fresh pacer per rebuild would forget the gap it was in the middle of.
_CHAPTER_PACER = RequestPacer()

ENCRYPTED_BODY_VERSION = "3"
KEY_REFUSALS = frozenset({"key_retired", "invalid_token"})
BAD_GATEWAY_RETRY_SECONDS = 5.0


class ChallengeRequired(RuntimeError):
    """The site raised its own Turnstile check.

    Named rather than left as a bare 403 because the cure is a person's: clear it
    in a browser and paste the `waf_pass` cookie into Settings. Retrying cannot work.
    """


class ComixSource(Source):
    site: ClassVar[str] = SITE
    domains: ClassVar[tuple[str, ...]] = tuple(sorted(parse.HOSTS))

    def __init__(
        self,
        client: SiteClient | None = None,
        *,
        waf_pass: str = "",
        keys: KeyStore | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        pacer: RequestPacer | None = None,
    ) -> None:
        # The registry builds this without its catalogue row, so the limit is
        # stated here as well as in migration 0034; left out, the client falls
        # back to the default and the first one built for the host owns its bucket.
        self.client = client or get_client(
            CatalogueRow(key=SITE, base_url=BASE_URL, rate_limit=RATE_LIMIT)
        )
        self._sleep = sleep
        self._waf_pass = waf_pass
        self._pacer = pacer or _CHAPTER_PACER
        if waf_pass:
            self.client.set_cookie("waf_pass", waf_pass)
        self._keys = keys or KeyStore(self._fetch_text, lambda: BASE_URL)

    async def search(self, titles: list[str], *, limit: int = 8) -> list[Candidate]:
        query = titles[0] if titles else ""
        payload = await self._get(
            f"{API}/manga",
            [("keyword", query), ("limit", str(SEARCH_PAGE_SIZE)), ("page", "1")],
            f"{BASE_URL}/browse",
        )
        return parse.parse_titles(payload, titles)[:limit]

    async def list_chapters(self, url: str, *, language: str = "en") -> list[ChapterRef]:
        """Every chapter, following the site's own paging."""
        title = parse.title_id(url)
        referer = f"{BASE_URL}/title/{title}"
        chapters: list[ChapterRef] = []
        for page in range(1, MAX_CHAPTER_PAGES + 1):
            if not self._waf_pass:
                await self._pacer.wait()
            payload = await self._get(
                f"{API}/manga/{title}/chapters",
                [
                    ("page", str(page)),
                    ("limit", str(CHAPTER_PAGE_SIZE)),
                    ("order[number]", "desc"),
                    ("v", "0"),
                    ("w", "0"),
                ],
                referer,
            )
            batch = parse.parse_chapters(payload)
            chapters.extend(batch)
            # An empty page ends it whatever the meta promises, for the same lease.
            if not batch or not parse.has_more(payload):
                return chapters
        logger.warning("%s: stopped following chapter pages for %s at %d", SITE, title, page)
        return chapters

    async def list_pages(self, chapter_url: str, *, language: str = "en") -> list[PageRef]:
        chapter = parse.chapter_id(chapter_url)
        try:
            payload = await self._get(
                f"{API}/chapters/{chapter}", [("v", "0"), ("w", "0")], chapter_url
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ChapterUnavailable(f"{SITE} no longer serves chapter {chapter}") from exc
            raise
        pages = parse.parse_pages(payload)
        if not pages:
            raise ChapterUnavailable(f"{SITE} listed no pages for chapter {chapter}")
        return pages

    async def _fetch_text(self, url: str) -> str:
        """A site page or script, from the first mirror that connects.

        The key is read from these before any API call, so a mirror fallback that
        covered only the API would work only while comix.li had been up long
        enough to cache a key.
        """
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        error: httpx.TransportError | None = None
        for host in MIRRORS:
            try:
                response = await self.client.get(host + path)
            except httpx.TransportError as exc:
                error = exc
                continue
            response.raise_for_status()
            return response.text
        assert error is not None
        raise error

    async def _get(
        self, path: str, params: list[tuple[str, str]], referer: str, *, retried: bool = False
    ) -> dict[str, Any]:
        """One signed request, its refusals handled, its answer decrypted if needed.

        The query is built here, in the order given, with `_` last: the signature
        covers the sorted parameters but the site compares what it received.
        """
        key = await self._keys.current()
        signature = sign(key, path, params)
        query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in params)
        target = f"{path}?{query}&_={quote(signature, safe='')}"

        response = await self._send(target, referer)
        if response.status_code < 400:
            await self._keys.note_build(response.headers.get("x-build-id"))
            if response.headers.get("x-enc") == ENCRYPTED_BODY_VERSION:
                return json.loads(decrypt(key, response.content))
            return response.json()

        refusal = _refusal(response)
        if refusal.get("error") == "captcha_required":
            raise ChallengeRequired(
                f"{SITE} raised its own check. Clear it in a browser on comix.li, copy the "
                "waf_pass cookie into Settings, and try again"
            )
        if not retried:
            if refusal.get("code") in KEY_REFUSALS:
                # The key rotated under us: read it again and send the request once more.
                await self._keys.retire()
                return await self._get(path, params, referer, retried=True)
            if response.status_code == 502:
                await self._sleep(BAD_GATEWAY_RETRY_SECONDS)
                return await self._get(path, params, referer, retried=True)
        response.raise_for_status()
        raise AssertionError("unreachable: status < 400 returned above")

    async def _send(self, target: str, referer: str) -> httpx.Response:
        """The request on the first mirror that answers with something under 500."""
        headers = {
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-Rt": "0",
            "Referer": referer,
        }
        last: httpx.Response | None = None
        error: httpx.TransportError | None = None
        for host in MIRRORS:
            try:
                response = await self.client.get(host + target, headers=headers)
            except httpx.TransportError as exc:
                error = exc
                continue
            if response.status_code < 500:
                return response
            last = response
        if last is not None:
            return last
        assert error is not None
        raise error


def _refusal(response: httpx.Response) -> dict[str, Any]:
    if "json" not in response.headers.get("content-type", ""):
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
