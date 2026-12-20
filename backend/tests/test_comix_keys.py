"""Finding, caching and rotating the site key, with the script engine faked."""

import asyncio

import httpx
import pytest

from app.sources.comix import keys as keys_module
from app.sources.comix.jskey import KeyReadError
from app.sources.comix.keys import KeyStore

pytestmark = pytest.mark.asyncio

HOME = (
    '<html><script type="module" src="/assets/build/abc/dist/main-tqblsl-UOZw2HbF.js" defer>'
    "</script></html>"
)
PAGES = {
    "https://comix.li/": HOME,
    "https://comix.li/assets/build/abc/dist/main-tqblsl-UOZw2HbF.js": (
        'import"./x.js";import{i as a}from"./secure-tqblsl-CmiwFvGp.js";'
    ),
    "https://comix.li/assets/build/abc/dist/secure-tqblsl-CmiwFvGp.js": "SECURE-SCRIPT",
}


class Env:
    def __init__(self, pages=None):
        self.pages = dict(PAGES if pages is None else pages)
        self.fetched: list[str] = []
        self.reads = 0
        self.fail_reads = False
        self.now = 1000.0
        self.base = "https://comix.li"

    async def fetch(self, url: str) -> str:
        self.fetched.append(url)
        return self.pages[url]

    def store(self) -> KeyStore:
        return KeyStore(self.fetch, lambda: self.base, clock=lambda: self.now)


@pytest.fixture
def env(monkeypatch):
    e = Env()

    def fake_read_key(script, *, base_url, **_):
        e.reads += 1
        assert script == "SECURE-SCRIPT"
        if e.fail_reads:
            raise KeyReadError("no holder")
        return "kid1", bytes(1088)

    monkeypatch.setattr(keys_module, "read_key", fake_read_key)
    return e


async def test_extracts_key_through_home_main_secure_chain(env):
    key = await env.store().current()
    assert key.kid == "kid1"
    assert key.build == "tqblsl"
    assert key.host == "comix.li"
    assert env.fetched == list(PAGES)


async def test_cached_key_is_reused(env):
    store = env.store()
    await store.current()
    await store.current()
    assert env.reads == 1


async def test_retire_forces_a_new_read(env):
    store = env.store()
    await store.current()
    await store.retire()
    await store.current()
    assert env.reads == 2


async def test_moved_domain_forces_a_new_read(env):
    store = env.store()
    await store.current()
    env.base = "https://comix.ws"
    env.pages.update({k.replace("comix.li", "comix.ws"): v for k, v in PAGES.items()})
    key = await store.current()
    assert key.host == "comix.ws"
    assert env.reads == 2


async def test_failed_read_backs_off_for_a_minute_then_retries(env):
    store = env.store()
    env.fail_reads = True
    with pytest.raises(KeyReadError):
        await store.current()
    fetched = len(env.fetched)
    with pytest.raises(KeyReadError, match="try again later"):
        await store.current()
    assert len(env.fetched) == fetched  # backed off without touching the site
    env.now += 61
    env.fail_reads = False
    assert (await store.current()).kid == "kid1"


async def test_newer_build_drops_the_cache_once(env):
    store = env.store()
    await store.current()
    await store.note_build("tqblsm")  # base 36, one above tqblsl
    await store.current()
    assert env.reads == 2
    await store.note_build("tqblsm")  # same id again: already re-read for it
    await store.current()
    assert env.reads == 2


async def test_older_or_unparseable_build_is_ignored(env):
    store = env.store()
    await store.current()
    await store.note_build("aaaa")
    await store.note_build("not a build!")
    await store.note_build(None)
    await store.current()
    assert env.reads == 1


async def test_missing_main_script_raises_named_error(env):
    env.pages["https://comix.li/"] = "<html>no scripts</html>"
    with pytest.raises(KeyReadError, match="main"):
        await env.store().current()


async def test_missing_secure_import_raises_named_error(env):
    env.pages["https://comix.li/assets/build/abc/dist/main-tqblsl-UOZw2HbF.js"] = "nothing"
    with pytest.raises(KeyReadError, match="secure"):
        await env.store().current()


async def test_concurrent_current_reads_once(env):
    store = env.store()
    await asyncio.gather(*(store.current() for _ in range(5)))
    assert env.reads == 1


async def test_a_404_while_reading_the_key_is_a_key_read_error_with_backoff(env):
    """It used to escape as an HTTP error, which list_pages reads as 'chapter gone'."""

    async def missing(url: str) -> str:
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("404", request=request, response=httpx.Response(404, request=request))

    store = KeyStore(missing, lambda: env.base, clock=lambda: env.now)
    with pytest.raises(KeyReadError, match="404"):
        await store.current()
    with pytest.raises(KeyReadError, match="try again later"):
        await store.current()


async def test_a_connection_failure_while_reading_the_key_is_a_key_read_error(env):
    async def down(url: str) -> str:
        raise httpx.ConnectError("down", request=httpx.Request("GET", url))

    with pytest.raises(KeyReadError):
        await KeyStore(down, lambda: env.base, clock=lambda: env.now).current()
