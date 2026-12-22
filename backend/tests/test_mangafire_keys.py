"""Finding, caching and rotating the site keys, with the script engine faked."""

import asyncio

import httpx
import pytest

from app.sources.mangafire import keys as keys_module
from app.sources.mangafire.jskeys import KeyReadError
from app.sources.mangafire.keys import KeyStore, SiteKeys

pytestmark = pytest.mark.asyncio

POLYFILL = "https://s.mfcdn.nl/build/mf24/assets/polyfill-abc-DEF.js"
RUNTIME = "https://s.mfcdn.nl/build/mf24/assets/rolldown-runtime-abc-GHI.js"
PAGES = {
    "https://mangafire.to/": f'<html><script type="module" src="x"></script>"{POLYFILL}"</html>',
    POLYFILL: 'import{n as e}from"./rolldown-runtime-abc-GHI.js";POLY',
    RUNTIME: "RUNTIME",
}


class Env:
    def __init__(self, pages=None):
        self.pages = dict(PAGES if pages is None else pages)
        self.fetched: list[str] = []
        self.reads = 0
        self.fail_reads = False
        self.now = 1000.0

    async def fetch(self, url: str) -> str:
        self.fetched.append(url)
        value = self.pages[url]
        if isinstance(value, Exception):
            raise value
        return value

    def store(self) -> KeyStore:
        return KeyStore(self.fetch, lambda: "https://mangafire.to", clock=lambda: self.now)


@pytest.fixture
def env(monkeypatch):
    e = Env()

    def fake_read_keys(script, modules, *, base_url, **_):
        e.reads += 1
        assert script.endswith("POLY")
        assert modules == {"./rolldown-runtime-abc-GHI.js": "RUNTIME"}
        if e.fail_reads:
            raise KeyReadError("no keys")
        return f"p{e.reads}", bytes([e.reads]) * 32, bytes([e.reads + 100]) * 32

    monkeypatch.setattr(keys_module, "read_keys", fake_read_keys)
    return e


async def test_extracts_keys_through_home_polyfill_runtime_chain(env):
    keys = await env.store().current()

    assert keys == SiteKeys("p1", bytes([1]) * 32, bytes([101]) * 32)
    assert env.fetched == ["https://mangafire.to/", POLYFILL, RUNTIME]


async def test_keys_are_cached(env):
    store = env.store()
    first = await store.current()
    assert await store.current() is first
    assert env.reads == 1


async def test_retiring_the_keys_in_use_reads_again(env):
    store = env.store()
    old = await store.current()
    await store.retire(old)
    assert (await store.current()).prefix == "p2"


async def test_retiring_keys_that_were_already_replaced_does_nothing(env):
    """Several requests can be refused by one retired key; only the first pays."""
    store = env.store()
    old = await store.current()
    await store.retire(old)
    fresh = await store.current()
    await store.retire(old)
    assert await store.current() is fresh
    assert env.reads == 2


async def test_a_home_page_with_no_polyfill_is_a_layout_change(env):
    env.pages["https://mangafire.to/"] = "<html></html>"
    with pytest.raises(KeyReadError, match="polyfill"):
        await env.store().current()


async def test_a_failed_read_backs_off_for_a_minute(env):
    env.fail_reads = True
    store = env.store()
    with pytest.raises(KeyReadError, match="no keys"):
        await store.current()
    with pytest.raises(KeyReadError, match="try again later"):
        await store.current()
    assert env.reads == 1

    env.fail_reads = False
    env.now += keys_module.READ_RETRY_SECONDS
    assert (await store.current()).prefix == "p2"


async def test_a_404_while_reading_is_a_key_read_error_with_backoff(env):
    request = httpx.Request("GET", POLYFILL)
    env.pages[POLYFILL] = httpx.HTTPStatusError(
        "404", request=request, response=httpx.Response(404, request=request)
    )
    store = env.store()
    with pytest.raises(KeyReadError, match="fetching the site's key scripts failed"):
        await store.current()
    with pytest.raises(KeyReadError, match="try again later"):
        await store.current()


async def test_concurrent_current_reads_once(env):
    store = env.store()
    results = await asyncio.gather(*(store.current() for _ in range(5)))
    assert env.reads == 1
    assert all(r is results[0] for r in results)
