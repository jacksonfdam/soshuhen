"""The Comix client: what it signs, what it decrypts, and what it does with a refusal."""

import json
import zlib
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from app.sources.base import ChapterUnavailable
from app.sources.comix.jskey import KeyReadError
from app.sources.comix.sign import SiteKey, sign
from app.sources.comix.source import (
    API,
    MAX_CHAPTER_PAGES,
    ChallengeRequired,
    ComixSource,
)
from app.sources.net import CatalogueRow, SiteClient, _buckets

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def fresh_rate_bucket():
    """The bucket belongs to whichever client reached the host first in this
    process, and the registry builds a real one on reload."""
    _buckets.pop("comix.li", None)
    yield
    _buckets.pop("comix.li", None)

FIXTURES = Path(__file__).parent / "fixtures"
MASK = bytes((i * 5 + 1) % 256 for i in range(1024))
KEY = SiteKey.of("tst", bytes(64) + MASK, build="b1", host="comix.li")


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def encrypt(payload: dict, start: int = 7) -> bytes:
    compressor = zlib.compressobj(wbits=-15)
    deflated = compressor.compress(json.dumps(payload).encode()) + compressor.flush()
    body = bytes(b ^ MASK[(start + i) % 1024] for i, b in enumerate(deflated))
    return start.to_bytes(2, "big") + body


class FakeKeys:
    def __init__(self):
        self.retired = 0
        self.builds: list[str | None] = []
        self.fail = False

    async def current(self) -> SiteKey:
        if self.fail:
            raise KeyReadError("no holder")
        return KEY

    async def retire(self) -> None:
        self.retired += 1

    async def note_build(self, build_id: str | None) -> None:
        self.builds.append(build_id)


class NoPacer:
    """Chapter pacing has its own tests; here it would only add real sleeps."""

    async def wait(self) -> None:
        return None


def _source(handler, *, waf_pass: str = "", sleeps: list[float] | None = None):
    row = CatalogueRow(
        key="comix-test",
        base_url="https://comix.li",
        rate_limit={"permits": 1000, "period_seconds": 0.01},
    )
    client = SiteClient(row, transport=httpx.MockTransport(handler), flaresolverr_url="")
    keys = FakeKeys()

    async def sleep(seconds: float) -> None:
        if sleeps is not None:
            sleeps.append(seconds)

    return ComixSource(client=client, waf_pass=waf_pass, keys=keys, sleep=sleep, pacer=NoPacer()), keys


def _plain(payload: dict, **headers) -> httpx.Response:
    return httpx.Response(200, json=payload, headers=headers)


async def test_request_carries_signature_and_ajax_headers():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return _plain(fixture("comix_search.json"))

    source, _ = _source(handler)
    await source.search(["solo"])

    request = seen[0]
    params = parse_qsl(urlsplit(str(request.url)).query, keep_blank_values=True)
    assert params[-1][0] == "_"
    signed = [(k, v) for k, v in params if k != "_"]
    assert params[-1][1] == sign(KEY, request.url.path, signed)
    assert request.url.path == f"{API}/manga"
    assert dict(signed)["keyword"] == "solo"
    assert request.headers["accept"] == "application/json"
    assert request.headers["x-requested-with"] == "XMLHttpRequest"
    assert request.headers["x-rt"] == "0"


async def test_encrypted_answer_is_decrypted():
    source, _ = _source(
        lambda r: httpx.Response(200, content=encrypt(fixture("comix_chapters.json")),
                                 headers={"x-enc": "3"})
    )
    assert await source.list_chapters("https://comix.li/title/gem97-strong-spirits")


@pytest.mark.parametrize("marker", [{}, {"x-enc": "2"}])
async def test_other_answers_are_parsed_without_decrypting(marker):
    source, _ = _source(lambda r: _plain(fixture("comix_search.json"), **marker))
    assert await source.search(["solo"])


async def test_search_returns_scored_candidates_from_fixture():
    source, _ = _source(lambda r: _plain(fixture("comix_search.json")))
    candidates = await source.search(["Solo Resurrection"])
    assert candidates[0].title == "Solo Resurrection"
    assert candidates[0].source_site == "comix"


async def test_list_chapters_follows_pages_until_last_page():
    seen: list[dict] = []

    def handler(request):
        params = dict(parse_qsl(urlsplit(str(request.url)).query))
        seen.append(params)
        page = int(params["page"])
        return _plain(
            {
                "result": {
                    "items": [
                        {"number": page, "volume": 0, "name": "", "url": f"/title/a-b/{page}-chapter-{page}"}
                    ],
                    "meta": {"page": page, "lastPage": 3},
                }
            }
        )

    source, _ = _source(handler)
    chapters = await source.list_chapters("https://comix.li/title/abc12-x")
    assert [int(c.number) for c in chapters] == [1, 2, 3]
    assert [p["page"] for p in seen] == ["1", "2", "3"]
    assert seen[0]["limit"] == "100" and seen[0]["order[number]"] == "desc"


async def test_list_chapters_stops_at_the_guard():
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        page = int(dict(parse_qsl(urlsplit(str(request.url)).query))["page"])
        item = {"number": page, "volume": 0, "name": "", "url": f"/title/a-b/{page}-chapter-{page}"}
        return _plain({"result": {"items": [item], "meta": {"page": page, "lastPage": 1_000_000}}})

    source, _ = _source(handler)
    await source.list_chapters("https://comix.li/title/abc12-x")
    assert calls == MAX_CHAPTER_PAGES


async def test_an_empty_page_ends_the_listing_even_when_more_are_promised():
    """A site that says lastPage is huge but serves nothing would otherwise keep
    the job's lease until it expired and a second worker started the same work."""
    calls = 0

    def handler(request):
        nonlocal calls
        calls += 1
        return _plain({"result": {"items": [], "meta": {"page": calls, "lastPage": 1_000_000}}})

    source, _ = _source(handler)
    assert await source.list_chapters("https://comix.li/title/abc12-x") == []
    assert calls == 1


async def test_the_page_guard_fits_inside_the_job_lease():
    # Each paced page costs up to the pacer's longest gap; the queue leases a job
    # for 900 s and chapter_discover does not renew it.
    assert MAX_CHAPTER_PAGES * 5.0 < 900


async def test_page_fetch_reads_the_home_page_from_a_mirror_when_the_first_is_down():
    seen: list[str] = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "comix.li":
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, text="<html></html>")

    source, _ = _source(handler)
    assert await source._fetch_text("https://comix.li/") == "<html></html>"
    assert seen == ["comix.li", "comix.ws"]


async def test_list_chapters_accepts_comix_to_url():
    seen: list[str] = []

    def handler(request):
        seen.append(request.url.path)
        return _plain(fixture("comix_chapters.json"))

    source, _ = _source(handler)
    await source.list_chapters("https://comix.to/title/gem97-strong-spirits")
    assert seen[0] == f"{API}/manga/gem97/chapters"


async def test_list_pages_returns_urls_without_referer_header():
    source, _ = _source(
        lambda r: httpx.Response(200, content=encrypt(fixture("comix_pages.json")),
                                 headers={"x-enc": "3"})
    )
    pages = await source.list_pages("https://comix.li/title/a-b/8273948-chapter-38")
    assert pages and all(p.headers == {} for p in pages)


async def test_empty_page_list_raises_chapter_unavailable():
    source, _ = _source(lambda r: _plain({"result": {"pages": {"items": []}}}))
    with pytest.raises(ChapterUnavailable):
        await source.list_pages("https://comix.li/title/a-b/9-chapter-1")


async def test_missing_chapter_raises_chapter_unavailable():
    source, _ = _source(lambda r: httpx.Response(404, json={"error": "not_found"}))
    with pytest.raises(ChapterUnavailable):
        await source.list_pages("https://comix.li/title/a-b/9-chapter-1")


@pytest.mark.parametrize("code", ["key_retired", "invalid_token"])
async def test_key_refusal_retires_key_and_retries_once(code):
    answers = iter([httpx.Response(403, json={"code": code}), _plain(fixture("comix_search.json"))])
    source, keys = _source(lambda r: next(answers))
    assert await source.search(["solo"])
    assert keys.retired == 1


async def test_second_key_refusal_is_raised():
    source, keys = _source(lambda r: httpx.Response(403, json={"code": "key_retired"}))
    with pytest.raises(httpx.HTTPStatusError):
        await source.search(["solo"])
    assert keys.retired == 1


async def test_captcha_required_raises_challenge_required_naming_waf_pass():
    source, _ = _source(lambda r: httpx.Response(403, json={"error": "captcha_required"}))
    with pytest.raises(ChallengeRequired, match="waf_pass"):
        await source.search(["solo"])


async def test_502_on_every_mirror_is_retried_once_after_a_wait():
    sleeps: list[float] = []
    # One 502 per mirror: a single one is answered by the next mirror instead.
    answers = iter([*[httpx.Response(502)] * 3, _plain(fixture("comix_search.json"))])
    source, _ = _source(lambda r: next(answers), sleeps=sleeps)
    assert await source.search(["solo"])
    assert sleeps == [5.0]


async def test_build_id_header_is_passed_to_the_key_store():
    source, keys = _source(lambda r: _plain(fixture("comix_search.json"), **{"x-build-id": "zz9"}))
    await source.search(["solo"])
    assert keys.builds == ["zz9"]


async def test_falls_back_to_next_mirror_on_connect_error():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if request.url.host == "comix.li":
            raise httpx.ConnectError("down", request=request)
        return _plain(fixture("comix_search.json"))

    source, _ = _source(handler)
    assert await source.search(["solo"])
    assert [r.url.host for r in seen] == ["comix.li", "comix.ws"]
    assert seen[0].url.params["_"] == seen[1].url.params["_"]


async def test_waf_pass_is_set_as_cookie():
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return _plain(fixture("comix_search.json"))

    source, _ = _source(handler, waf_pass="abc")
    await source.search(["solo"])
    assert "waf_pass=abc" in seen[0].headers["cookie"]


async def test_key_read_failure_propagates_named():
    source, keys = _source(lambda r: _plain({}))
    keys.fail = True
    with pytest.raises(KeyReadError):
        await source.search(["solo"])
