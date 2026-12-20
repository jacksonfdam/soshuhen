"""Adding a series to the library straight from a source search result.

A series normally arrives by a list sync. This is the one way in for a title no
remote list holds, so each test pins a step that would otherwise leave a series
the pipeline cannot move: no list entry, no mapping, or no chapter discovery.
"""

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.main import app
from app.db import get_sessionmaker

pytestmark = pytest.mark.asyncio

URL = "https://mangadex.org/title/a96676e5-8ae2-425e-b549-7f15dd34a6d8"


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(autouse=True)
async def clean():
    async with get_sessionmaker()() as db:
        await db.execute(
            text(
                "truncate job, job_event, series, list_entry, source_mapping, setting"
                " restart identity cascade"
            )
        )
        await db.commit()
    yield


async def _one(sql: str, **params):
    async with get_sessionmaker()() as db:
        return (await db.execute(text(sql), params)).all()


async def test_it_creates_a_series_that_the_pipeline_can_move(client):
    response = await client.post(
        "/api/series/from-source",
        json={"source_url": URL, "title": "MIME", "cover_url": "https://x.test/c.jpg"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["created"] is True
    sid = body["series_id"]

    [(title, slug, review, cover)] = await _one(
        "select canonical_title, slug, needs_review, meta->>'cover_url' from series where id = :i",
        i=sid,
    )
    assert (title, slug, review, cover) == ("MIME", "mime", False, "https://x.test/c.jpg")

    assert await _one(
        "select 1 from list_entry where series_id = :i and provider = 'local'", i=sid
    )
    assert await _one(
        "select 1 from source_mapping where series_id = :i and active and source_url = :u",
        i=sid,
        u=URL,
    )
    assert await _one(
        "select 1 from job where type = 'chapter_discover' and series_id = :i", i=sid
    )


async def test_adding_the_same_result_twice_returns_the_same_series(client):
    first = (await client.post("/api/series/from-source", json={"source_url": URL, "title": "MIME"})).json()
    second = (await client.post("/api/series/from-source", json={"source_url": URL, "title": "MIME"})).json()

    assert second["series_id"] == first["series_id"]
    assert second["created"] is False
    assert (await _one("select count(*) from series"))[0][0] == 1


async def test_two_titles_that_slug_alike_get_two_folders(client):
    other = "https://mangadex.org/title/b96676e5-8ae2-425e-b549-7f15dd34a6d8"
    a = (await client.post("/api/series/from-source", json={"source_url": URL, "title": "MIME"})).json()
    b = (await client.post("/api/series/from-source", json={"source_url": other, "title": "Mime"})).json()

    slugs = {row[0] for row in await _one("select slug from series")}
    assert a["series_id"] != b["series_id"]
    assert len(slugs) == 2


async def test_an_address_no_source_owns_is_refused_and_creates_nothing(client):
    response = await client.post(
        "/api/series/from-source", json={"source_url": "https://nowhere.invalid/x", "title": "X"}
    )

    assert response.status_code == 400
    assert (await _one("select count(*) from series"))[0][0] == 0


async def test_a_blank_title_is_refused(client):
    response = await client.post("/api/series/from-source", json={"source_url": URL, "title": "  "})

    assert response.status_code == 422
