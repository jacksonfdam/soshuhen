"""Download a batch of chapters through the Python source path.

Under the old binary path this batched because the tool re-read a manga's
entire chapter index on every invocation, so one job per chapter meant paying
that cost seven hundred times over. A ported source costs one request per
chapter, so that reason is gone. A batch still exists to size the queue lease
and to amortise the series metadata read (build_comicinfo, the mapping lookup)
across however many chapters land in the same job, not to save index reads
that no longer happen.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app import settings_store
from app.config import get_settings
from app.downloader.cbz import write_cbz
from app.downloader.fetcher import PageFetchError, fetch_chapter
from app.downloader.limits import source_semaphore
from app.downloader.paths import chapter_path, existing_chapter_file
from app.enums import JobType
from app.handlers.base import JobContext, PermanentError, register
from app.handlers.batching import queue_from_reader
from app.handlers.download_chapter import build_comicinfo, load_catalogue_row
from app.handlers.prose_download import cover_for, write_prose_chapter
from app.queue import repo
from app.reader.archive import inside
from app.sources import source_for_url
from app.sources.base import ChapterUnavailable, ProseSource, SignInRequired
from app.sources.net import get_client

# How often a lease is renewed while one chapter's pages are still arriving.
# The lease is fifteen minutes; twenty pages is short enough that no plausible
# rate limit outruns it, and long enough that the renewal is not a write per
# page.
LEASE_RENEWAL_PAGES = 20


async def load_batch(session: AsyncSession, chapter_ids: list[int]) -> list[dict[str, Any]]:
    result = await session.execute(
        text(
            """
            select c.id, c.number, c.title, c.state, c.file_path,
                   c.source_url as chapter_url,
                   s.id as series_id, s.slug, s.canonical_title, s.meta, s.kind,
                   m.source_site, m.source_url
              from chapter c
              join series s on s.id = c.series_id
              left join source_mapping m on m.series_id = s.id and m.active
             where c.id = any(cast(:ids as bigint[]))
             order by c.number
            """
        ),
        {"ids": chapter_ids},
    )
    rows = [dict(row._mapping) for row in result.all()]
    if not rows:
        raise PermanentError("none of the chapters in this batch exist any more")
    if rows[0]["source_url"] is None:
        raise PermanentError(f"series {rows[0]['series_id']} has no confirmed source mapping")
    return rows


def held_file(library_root: Path, row: dict[str, Any]) -> Path | None:
    """The archive a chapter already has, wherever its row or its name says it is.

    The row is asked first because a file Komga reported or a person imported
    need not follow the naming rule. Writing the new archive beside such a file
    instead of over it would leave the library holding both.
    """
    if row["file_path"] is not None:
        path = Path(row["file_path"])
        if path.is_file() and inside(path, library_root):
            return path
    return existing_chapter_file(
        library_root, row["slug"], Decimal(str(row["number"])), row["title"]
    )


async def record_replaced(session: AsyncSession, job_id: int, chapter_id: int) -> None:
    """Note on the job itself that a forced chapter is done.

    An ordinary batch finds its finished chapters on disk when it is retried. A
    forced one ignores the disk, so without this a dropped connection near the
    end sent it back to the first chapter, and three of those spent every
    attempt on the same few chapters.
    """
    await session.execute(
        text(
            """
            update job
               set payload = jsonb_set(
                       payload, '{replaced}',
                       coalesce(payload -> 'replaced', '[]'::jsonb)
                           || to_jsonb(cast(:chapter_id as bigint)))
             where id = :job_id
            """
        ),
        {"job_id": job_id, "chapter_id": chapter_id},
    )


async def set_aside(
    session: AsyncSession, row: dict[str, Any], state: str, held: Path | None
) -> None:
    """Record a chapter this batch could not fetch.

    One being replaced keeps its old file, so it stays `downloaded`: saying
    `known` or `skipped` would hide an archive that is still on disk.
    """
    if held is not None:
        await mark_downloaded(session, row["id"], held)
        return
    await session.execute(
        text("update chapter set state = :state where id = :id"),
        {"id": row["id"], "state": state},
    )


async def mark_downloaded(session: AsyncSession, chapter_id: int, path: Path) -> None:
    await session.execute(
        text("update chapter set state = 'downloaded', file_path = :path where id = :id"),
        {"id": chapter_id, "path": str(path)},
    )


@register(JobType.DOWNLOAD_BATCH)
async def handle(ctx: JobContext) -> None:
    chapter_ids = [int(value) for value in ctx.payload["chapter_ids"]]
    force = bool(ctx.payload.get("force"))
    replaced = {int(value) for value in ctx.payload.get("replaced", [])}
    rows = await load_batch(ctx.session, chapter_ids)

    library_root = Path(get_settings().library_path)
    first = rows[0]
    slug = first["slug"]
    kind = first["kind"] or "comic"

    wanted: dict[Decimal, dict[str, Any]] = {}
    replacing: dict[Decimal, Path] = {}
    already = 0
    for row in rows:
        number = Decimal(str(row["number"]))
        # Someone is reading it, and the reader's cache becomes this chapter's
        # archive. Fetching it here as well would ask the source twice, so it is
        # handed to the job that builds it from the cache instead.
        if row["state"] == "streaming":
            await queue_from_reader(ctx.session, row["series_id"], [row["id"]])
            continue
        if row["id"] in replaced:
            already += 1
            continue
        if force:
            held = held_file(library_root, row)
            if held is not None:
                replacing[number] = held
            wanted[number] = row
            continue
        destination = existing_chapter_file(library_root, slug, number, row["title"])
        if destination is not None:
            await mark_downloaded(ctx.session, row["id"], destination)
            already += 1
            continue
        wanted[number] = row

    if not wanted:
        await ctx.log(f"all {already} chapters already in the library", pct=100)
        if replaced:
            # The attempt that wrote these files ended before asking for a scan.
            await ctx.enqueue(
                JobType.KOMGA_SCAN,
                {"series_id": first["series_id"]},
                series_id=first["series_id"],
                dedupe_key=f"komga_scan:{first['series_id']}",
            )
        return

    await ctx.log(f"downloading {len(wanted)} chapters from {first['source_site']}")

    limit = await settings_store.get_int(ctx.session, settings_store.PER_SOURCE_CONCURRENCY)
    semaphore = await source_semaphore(first["source_site"], limit)
    catalogue_row = await load_catalogue_row(ctx.session, first["source_site"])
    client = get_client(catalogue_row)

    await ctx.session.execute(
        text("update chapter set state = 'downloading' where id = any(cast(:ids as bigint[]))"),
        # A chapter being replaced is still readable, so it stays `downloaded`.
        {"ids": [row["id"] for number, row in wanted.items() if number not in replacing]},
    )
    await ctx.session.commit()

    # Every chapter in a confirmed mapping's batch shares one site, so the
    # source is resolved once from whichever chapter happens to be first
    # rather than once per chapter.
    source = source_for_url(next(iter(wanted.values()))["chapter_url"])
    if kind == "prose" and not isinstance(source, ProseSource):
        raise PermanentError(
            f"series {first['series_id']} is prose but its mapping points at "
            f"{source.site}, a comic source - choose a new mapping in Review"
        )
    if kind != "prose" and isinstance(source, ProseSource):
        raise PermanentError(
            f"series {first['series_id']} is a comic but its mapping points at "
            f"{source.site}, a prose source - choose a new mapping in Review"
        )
    cover = await cover_for(ctx, first["series_id"]) if kind == "prose" else None

    total = len(wanted)
    placed = 0
    unavailable: list[Decimal] = []
    failed: list[Decimal] = []
    first_failure: Exception | None = None

    async with semaphore:
        for index, number in enumerate(sorted(wanted), start=1):
            row = wanted[number]
            held = replacing.get(number)

            if row["chapter_url"] is None:
                await set_aside(ctx.session, row, "skipped", held)
                unavailable.append(number)
                await ctx.log(f"chapter {number} has no source url of its own", level="warning")
                await ctx.session.commit()
                continue

            # The page count arrives with the pages now, because listing moved
            # into fetch_chapter so it can re-list a stale address.
            counted = 0

            async def keep_lease(done: int, total_pages: int, number=number) -> None:
                nonlocal counted
                counted = total_pages
                # A chapter can outlast the lease on its own: two hundred pages
                # against a site that declared one request every ten seconds is
                # longer than the fifteen minutes this job was granted, and an
                # expired lease hands the same batch to a second worker, which
                # downloads every chapter again. Renewing per chapter is not
                # enough for that case; this renews inside one.
                if done % LEASE_RENEWAL_PAGES == 0:
                    await repo.renew_lease(ctx.session, ctx.job.id)
                    await ctx.session.commit()

            destination = chapter_path(library_root, slug, number, row["title"], kind=kind)
            # Over the old file rather than beside it, whatever it is called:
            # the same path keeps the Komga book, and its read progress.
            if held is not None and held.suffix == destination.suffix:
                destination = held
            try:
                if kind == "prose":
                    await write_prose_chapter(ctx, row, source, client, cover, destination)
                    page_bytes: list[bytes] = []
                else:
                    # Listing and fetching together, so a page that 404s can ask for
                    # the list again: the at-home address rotates, and this is what
                    # cost eighteen chapters of one series - a single stale page
                    # failed the whole batch (#169).
                    page_bytes = await fetch_chapter(
                        source, row["chapter_url"], client, on_page=keep_lease
                    )
            except SignInRequired as exc:
                # The source needs a sign-in it no longer has. Nothing is wrong
                # with these chapters: put back what this batch had not reached,
                # keep what it already saved, and say what to do. The next
                # download after a sign-in picks them up.
                await ctx.session.execute(
                    text(
                        "update chapter set state = 'known'"
                        " where id = any(cast(:ids as bigint[])) and state = 'downloading'"
                    ),
                    {"ids": [r["id"] for r in wanted.values()]},
                )
                if placed:
                    await ctx.enqueue(
                        JobType.KOMGA_SCAN,
                        {"series_id": first["series_id"]},
                        series_id=first["series_id"],
                        dedupe_key=f"komga_scan:{first['series_id']}",
                    )
                await ctx.session.commit()
                raise PermanentError(str(exc)) from exc
            except ChapterUnavailable as exc:
                # Decision (#95): one chapter the source refuses skips that
                # chapter, not the whole batch - per-chapter listing means a
                # single 404 no longer has to speak for every chapter in the
                # range the way the binary's one-shot answer did.
                await set_aside(ctx.session, row, "skipped", held)
                unavailable.append(number)
                await ctx.log(f"chapter {number} unavailable: {exc}", level="warning")
                await ctx.session.commit()
                continue
            except (httpx.HTTPStatusError, PageFetchError) as exc:
                # The same decision, for a chapter that cannot be fetched rather
                # than one the source refuses. That case used to leave the loop
                # and fail the job, so every chapter behind the broken one went
                # unattempted on every attempt: series 54 lost sixteen chapters
                # for twelve hours to one page that kept 404ing (#242).
                #
                # Back to `known`, not `skipped`. `skipped` is the source saying
                # no; this is worth asking for again, and `known` is the state a
                # later batch picks up. Narrow on purpose - a bug in our own code
                # still fails the job rather than being recorded as a broken
                # chapter and forgotten.
                await set_aside(ctx.session, row, "known", held)
                failed.append(number)
                if first_failure is None:
                    first_failure = exc
                await ctx.log(f"chapter {number} could not be fetched: {exc}", level="warning")
                await ctx.session.commit()
                continue

            if kind != "prose":
                info = await build_comicinfo(ctx.session, row)
                await write_cbz(page_bytes, destination, info)
            await mark_downloaded(ctx.session, row["id"], destination)
            if force:
                await record_replaced(ctx.session, ctx.job.id, row["id"])
            if held is not None and held != destination:
                # Only when the format changed, a CBZ now an EPUB. Left behind,
                # it is the file the next lookup by name would find. Committed
                # first, so the row never names a file that is already gone.
                await ctx.session.commit()
                held.unlink(missing_ok=True)
            placed += 1

            # One log line per chapter rather than a filesystem poll (decision
            # #95): the page list already says how many pages a chapter has, so
            # there is nothing left on disk that carries information this loop
            # does not already hold. Renewing the lease here, once a chapter, is
            # enough - even a slow chapter finishes in well under the 15 minute
            # lease this job was granted.
            detail = "saved as EPUB" if kind == "prose" else f"{len(page_bytes)}/{counted} pages"
            await ctx.log(
                f"chapter {number}: {detail} ({index}/{total} chapters)",
                pct=100.0 * index / total,
            )
            await ctx.session.commit()
            await repo.renew_lease(ctx.session, ctx.job.id)

    if unavailable and len(unavailable) == total:
        raise PermanentError(f"all {total} chapters in this batch are unavailable at the source")

    # A batch that placed nothing has to reach the queue as a failure so the
    # retry ladder still applies to it. One that saved even a single chapter is
    # done: the chapters it could not fetch are back to `known`, and the next
    # batch picks them up rather than this job repeating the ones that worked.
    if placed == 0 and first_failure is not None:
        raise first_failure

    summary = f"saved {placed} chapters"
    if unavailable:
        summary += f", {len(unavailable)} unavailable"
    if failed:
        summary += f", {len(failed)} could not be fetched"
    await ctx.log(summary, pct=100)

    await ctx.enqueue(
        JobType.KOMGA_SCAN,
        {"series_id": first["series_id"]},
        series_id=first["series_id"],
        dedupe_key=f"komga_scan:{first['series_id']}",
    )
