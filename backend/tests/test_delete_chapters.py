"""Deleting a series' downloads resets the chapters, never the reading."""

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.main import app
from app.config import get_settings
from app.db import get_sessionmaker
from app.enums import JobType, Lane, lane_of
from app.handlers import chapter_discover
from app.handlers.base import JobContext, PermanentError
from app.handlers.delete_chapters import handle
from app.komga.client import KomgaBook
from app.queue import repo


@pytest.fixture(autouse=True)
async def clean(tmp_path, monkeypatch):
    monkeypatch.setenv("LIBRARY_PATH", str(tmp_path / "manga"))
    monkeypatch.setenv("READER_CACHE_PATH", str(tmp_path / "cache"))
    (tmp_path / "manga").mkdir()
    get_settings.cache_clear()
    async with get_sessionmaker()() as session:
        await session.execute(text("truncate series, job restart identity cascade"))
        await session.commit()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


async def _exec(statement: str, **params):
    async with get_sessionmaker()() as session:
        result = await session.execute(text(statement), params)
        await session.commit()
        return result


async def _series() -> int:
    return (
        await _exec(
            "insert into series (canonical_title, slug, needs_review, meta, komga_series_id)"
            " values ('A', 'a', false, '{}'::jsonb, 'K1') returning id"
        )
    ).scalar_one()


async def _chapter(series_id, number, state="downloaded", *, path=None, source="https://src/c"):
    return (
        await _exec(
            "insert into chapter (series_id, number, state, file_path, source_url, komga_book_id)"
            " values (:s, :n, :st, cast(:f as text), cast(:u as text), :b) returning id",
            s=series_id, n=number, st=state, f=str(path) if path else None, u=source,
            b=f"B{number}",
        )
    ).scalar_one()


def _file(name: str) -> Path:
    path = Path(get_settings().library_path) / "a" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"archive")
    return path


async def _run(series_id: int) -> None:
    async with get_sessionmaker()() as session:
        await repo.enqueue(session, JobType.DELETE_CHAPTERS, {"series_id": series_id})
        await session.commit()
        job = await repo.lease(session, types=[str(JobType.DELETE_CHAPTERS)])
        await session.commit()
        await handle(JobContext(session=session, job=job))
        await session.commit()


async def _row(chapter_id):
    return (
        await _exec("select state, file_path from chapter where id = :id", id=chapter_id)
    ).one()


def test_it_runs_where_the_library_is_writable():
    assert lane_of(JobType.DELETE_CHAPTERS) is Lane.DOWNLOAD


async def test_files_and_states_go_and_reading_stays():
    series_id = await _series()
    path = _file("whatever it was called.cbz")
    # An older copy under the name the next download looks for.
    twin = _file("a - Ch.0001.cbz")
    chapter = await _chapter(series_id, 1, path=path)
    skipped = await _chapter(series_id, 2, "skipped")
    await _exec(
        "insert into reading_position (profile_id, series_id, chapter_id, page)"
        " values (manager_profile_id(), :s, :c, 7)", s=series_id, c=chapter,
    )
    await _exec(
        "insert into chapter_bookmark (profile_id, chapter_id)"
        " values (manager_profile_id(), :c)", c=chapter,
    )
    await _exec(
        "insert into list_entry (profile_id, series_id, provider, provider_media_id, status,"
        " user_progress_chapter, synonyms, raw)"
        " values (manager_profile_id(), :s, 'local', '1', 'reading', 12, '[]', '{}')",
        s=series_id,
    )
    await _exec("insert into chapter_page_list (chapter_id, pages) values (:c, '[]')", c=chapter)

    await _run(series_id)

    assert not path.exists() and not twin.exists()
    assert tuple(await _row(chapter)) == ("known", None)
    assert (await _row(skipped)).state == "known"
    assert (await _exec("select page from reading_position")).scalar_one() == 7
    assert (await _exec("select count(*) from chapter_bookmark")).scalar_one() == 1
    assert (await _exec("select user_progress_chapter from list_entry")).scalar_one() == 12
    assert (await _exec("select count(*) from chapter_page_list")).scalar_one() == 0
    assert (
        await _exec("select count(*) from job where type = 'komga_scan'")
    ).scalar_one() == 1


async def test_imported_and_downloading_chapters_are_kept():
    series_id = await _series()
    imported_file, busy_file = _file("mine.cbz"), _file("busy.cbz")
    imported = await _chapter(series_id, 1, path=imported_file, source=None)
    busy = await _chapter(series_id, 2, path=busy_file)
    async with get_sessionmaker()() as session:
        await repo.enqueue(session, JobType.DOWNLOAD_BATCH, {"chapter_ids": [busy]})
        await session.commit()

    await _run(series_id)

    assert imported_file.exists() and busy_file.exists()
    assert (await _row(imported)).state == "downloaded"
    assert (await _row(busy)).state == "downloaded"


async def test_a_file_outside_the_library_is_not_deleted(tmp_path):
    series_id = await _series()
    _file("other.cbz")
    outside = tmp_path / "outside.cbz"
    outside.write_bytes(b"x")
    await _chapter(series_id, 1, path=outside)
    await _run(series_id)
    assert outside.exists()


async def test_an_unmounted_library_resets_nothing():
    series_id = await _series()
    chapter = await _chapter(series_id, 1, path="/manga/a/x.cbz")
    with pytest.raises(PermanentError):
        await _run(series_id)
    assert (await _row(chapter)).state == "downloaded"


@pytest.mark.parametrize("deleted", [True, False])
async def test_a_book_komga_still_lists_does_not_undo_it(monkeypatch, deleted):
    series_id = await _series()
    chapter = await _chapter(series_id, 1, path=_file("a - Ch.0001.cbz"))
    await _run(series_id)

    class Komga:
        has_credentials = True

        async def books_of_series(self, _):
            return [KomgaBook(id="B1", series_id="K1", name="x", path="/manga/a/a - Ch.0001.cbz",
                              completed=False, page=0, deleted=deleted)]

    monkeypatch.setattr(chapter_discover, "from_settings", lambda: Komga())
    async with get_sessionmaker()() as session:
        await chapter_discover.reconcile_with_komga(session, series_id, "a")
        await session.commit()
    assert (await _row(chapter)).state == "known"


async def test_the_route_queues_once_and_refuses_during_a_download(client):
    series_id = await _series()
    url = f"/api/series/{series_id}/downloads"
    assert (await client.delete(url)).status_code == 200
    await client.delete(url)
    jobs = (await _exec("select type, priority from job")).all()
    assert [tuple(job) for job in jobs] == [("delete_chapters", 0)]

    async with get_sessionmaker()() as session:
        await repo.enqueue(session, JobType.DOWNLOAD_BATCH, {"chapter_ids": [1]},
                           series_id=series_id)
        await session.commit()
    assert (await client.delete(url)).status_code == 409
    assert (await client.delete("/api/series/999/downloads")).status_code == 404
