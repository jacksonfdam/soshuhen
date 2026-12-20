"""Chapter-list requests are spaced out, as the extension does, unless a person
has cleared the site's check and pasted the cookie."""

import httpx
import pytest

from app.sources.comix.pacing import RequestPacer
from app.sources.comix.source import ComixSource
from app.sources.net import CatalogueRow, SiteClient, _buckets
from tests.test_comix_source import FakeKeys, _plain

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def fresh_rate_bucket():
    """The bucket belongs to whichever client reached the host first in this
    process, and the registry builds a real one on reload."""
    _buckets.pop("comix.li", None)
    yield
    _buckets.pop("comix.li", None)


async def test_back_to_back_waits_are_spaced_by_the_drawn_gap():
    now = [100.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    pacer = RequestPacer(2.5, 5.0, clock=lambda: now[0], sleep=sleep, rand=lambda lo, hi: hi)
    await pacer.wait()
    await pacer.wait()
    await pacer.wait()
    assert slept == [5.0, 5.0]  # the first goes straight through


async def test_an_idle_pacer_does_not_wait():
    now = [0.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    pacer = RequestPacer(2.5, 5.0, clock=lambda: now[0], sleep=sleep, rand=lambda lo, hi: lo)
    await pacer.wait()
    now[0] = 1000.0
    await pacer.wait()
    assert slept == []


class CountingPacer:
    def __init__(self):
        self.waits = 0

    async def wait(self) -> None:
        self.waits += 1


def _source(pacer, *, waf_pass=""):
    def handler(request):
        page = int(request.url.params["page"])
        item = {"number": page, "volume": 0, "name": "", "url": f"/title/a-b/{page}-chapter-{page}"}
        return _plain({"result": {"items": [item], "meta": {"page": page, "lastPage": 3}}})

    row = CatalogueRow(
        key="comix-test",
        base_url="https://comix.li",
        rate_limit={"permits": 1000, "period_seconds": 0.01},
    )
    client = SiteClient(row, transport=httpx.MockTransport(handler), flaresolverr_url="")
    return ComixSource(client=client, keys=FakeKeys(), waf_pass=waf_pass, pacer=pacer)


async def test_each_chapter_page_waits_its_turn_without_a_site_cookie():
    pacer = CountingPacer()
    await _source(pacer).list_chapters("https://comix.li/title/abc12-x")
    assert pacer.waits == 3


async def test_a_site_cookie_lifts_the_pacing():
    pacer = CountingPacer()
    await _source(pacer, waf_pass="abc").list_chapters("https://comix.li/title/abc12-x")
    assert pacer.waits == 0
