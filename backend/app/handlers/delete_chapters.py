"""Delete a series' downloaded chapters so they can be fetched again.

For a library that holds the wrong files: a source that served broken pages,
say. Only the files and the chapter states go. The chapter rows stay, because
reading positions and bookmarks hang off them, and list progress is never
touched.

Each file goes before its row changes. A worker that dies between the two
leaves a row still saying `downloaded`, which the retry picks up again; the
other order would leave a file behind that the next download finds and keeps.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.downloader.paths import existing_chapter_file
from app.enums import JobType
from app.handlers.base import JobContext, PermanentError, register
from app.reader import cache
from app.reader.archive import inside

# A chapter some download job still names. Deleting under one would race the
# archive it is about to write.
_IN_A_DOWNLOAD = """
    exists (
        select 1 from job
         where job.state in ('pending', 'leased')
           and ((job.payload ->> 'chapter_id')::bigint = c.id
                or job.payload -> 'chapter_ids' @> to_jsonb(c.id))
    )
"""


async def _chapters(session: AsyncSession, series_id: int) -> list[dict[str, Any]]:
    result = await session.execute(
        text(
            f"""
            select c.id, c.number, c.title, c.file_path, s.slug
              from chapter c
              join series s on s.id = c.series_id
             where c.series_id = :series_id and c.state = 'downloaded'
               -- An imported file has nowhere to be downloaded from again.
               and c.source_url is not null
               and not {_IN_A_DOWNLOAD}
             order by c.number
            """
        ),
        {"series_id": series_id},
    )
    return [dict(row._mapping) for row in result.all()]


def _files_of(root: Path, row: dict[str, Any]) -> list[Path]:
    """The file the row names, and any other the next download would accept."""
    found: list[Path] = []
    if row["file_path"] is not None:
        path = Path(row["file_path"])
        if path.is_file() and inside(path, root):
            found.append(path)
    for title in (row["title"], None):
        named = existing_chapter_file(root, row["slug"], Decimal(str(row["number"])), title)
        if named is not None and named not in found:
            found.append(named)
    return found


@register(JobType.DELETE_CHAPTERS)
async def handle(ctx: JobContext) -> None:
    series_id = int(ctx.payload["series_id"])
    settings = get_settings()
    root = Path(settings.library_path)
    rows = await _chapters(ctx.session, series_id)
    if rows and not (root.is_dir() and any(root.iterdir())):
        # An unmounted library is an empty folder. Every file would look gone
        # already, and the series would be reset with its files still there.
        raise PermanentError("the library folder is empty - is it mounted?")

    freed = 0
    for index, row in enumerate(rows, start=1):
        for path in _files_of(root, row):
            freed += path.stat().st_size
            path.unlink(missing_ok=True)
            try:
                path.parent.rmdir()
            except OSError:
                # Only an empty folder goes; volumes and imports may share it.
                pass
        # komga_book_id stays: it is how chapter_discover recognises the book
        # Komga still lists for a file that was deleted on purpose.
        await ctx.session.execute(
            text("update chapter set state = 'known', file_path = null where id = :id"),
            {"id": row["id"]},
        )
        # A page list stored while the chapter was streamed can name the source
        # the user is getting away from.
        await ctx.session.execute(
            text("delete from chapter_page_list where chapter_id = :id"), {"id": row["id"]}
        )
        cache.remove(settings.reader_cache_path, row["id"])
        await ctx.session.commit()
        if index % 20 == 0:
            await ctx.log(f"{index}/{len(rows)} chapters", pct=100.0 * index / len(rows))

    # A chapter the old source refused deserves a fresh attempt too.
    await ctx.session.execute(
        text(
            "update chapter set state = 'known'"
            " where series_id = :series_id and state in ('failed', 'skipped')"
            " and source_url is not null"
        ),
        {"series_id": series_id},
    )
    if rows:
        await ctx.enqueue(
            JobType.KOMGA_SCAN,
            {"series_id": series_id},
            series_id=series_id,
            dedupe_key=f"komga_scan:{series_id}",
        )
    await ctx.log(f"{len(rows)} chapters deleted, {freed} bytes freed", pct=100)
