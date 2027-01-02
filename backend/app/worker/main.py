"""Worker entrypoint: the job loop plus the cron that feeds it."""

import asyncio
import contextlib
import logging
import os
import signal
from datetime import UTC, datetime
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import text

from app import profiles, rhythm, settings_store
from app.catalogue.loader import load_catalogue
from app.config import get_settings
from app.cron import CRON_JOBS
from app.db import get_sessionmaker
from app.downloader.paths import ARCHIVE_SUFFIXES
from app.enums import JobType, Lane, types_for

# Importing the handler modules is what registers them.
from app.handlers import (  # noqa: F401
    anime_list_sync,
    chapter_discover,
    delete_chapters,
    download_batch,
    download_chapter,
    import_files,
    jnc_library_sync,
    komga_read_progress,
    komga_scan,
    library_audit,
    list_sync,
    list_write,
    match_search,
    media_enrich,
    notes_write,
    offload,
    progress_push,
    progress_write,
    status_write,
    suggest_build,
    volume_download,
)
from app.providers import syncing_providers
from app.providers.tokens import keyed_providers
from app.queue import repo
from app.sources import reload as reload_sources
from app.sources.net import close_all as close_site_clients
from app.worker.runner import reclaim_loop, work_loop
from app.worker.sources_watch import watch_sources

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("worker")


async def enqueue_list_sync() -> None:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        # Asked of the providers, not listed here: the local list answers from
        # this database and has nothing to pull, and scheduling it would fail
        # the same job every hour forever. A profile with no account on a
        # provider is skipped for the same reason.
        connected = {
            (row.profile_id, row.provider)
            for row in (
                await session.execute(text("select profile_id, provider from provider_token"))
            ).all()
        }
        for profile in await profiles.all_profiles(session):
            keyed = keyed_providers(profile)
            for provider in syncing_providers():
                if (profile.id, str(provider)) not in connected and str(provider) not in keyed:
                    continue
                await repo.enqueue(
                    session,
                    JobType.LIST_SYNC,
                    {"provider": str(provider), "profile_id": profile.id},
                    dedupe_key=f"list_sync:{profile.id}:{provider}",
                )
        await session.commit()
    log.info("cron: queued list sync")


async def enqueue_anime_list_sync() -> None:
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        for provider in syncing_providers():
            await repo.enqueue(
                session,
                JobType.ANIME_LIST_SYNC,
                {"provider": str(provider)},
                dedupe_key=f"anime_list_sync:{provider}",
            )
        await session.commit()
    log.info("cron: queued anime list sync")


async def enqueue_chapter_discover() -> None:
    """One discovery job per mapped series. Dedupe keeps the queue from piling up."""
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        result = await session.execute(
            text(
                """
                select distinct s.id
                  from series s
                  join source_mapping m on m.series_id = s.id and m.active
                """
            )
        )
        series_ids = [row[0] for row in result.all()]
        skipped = 0
        # Only the schedule consults the rhythm. A discovery someone asks for,
        # from the series page or a confirmed mapping, always reaches the source.
        if await settings_store.get_bool(session, settings_store.DISCOVER_BY_RHYTHM):
            days = await rhythm.release_days(session)
            today = datetime.now(UTC).date()
            due = [i for i in series_ids if rhythm.is_due(days.get(i, []), today)]
            skipped = len(series_ids) - len(due)
            series_ids = due
        for series_id in series_ids:
            await repo.enqueue(
                session,
                JobType.CHAPTER_DISCOVER,
                {"series_id": series_id},
                series_id=series_id,
                dedupe_key=f"chapter_discover:{series_id}",
            )
        await session.commit()
    log.info(
        "cron: queued chapter discovery for %d series, %d not due by their rhythm",
        len(series_ids),
        skipped,
    )


async def enqueue_progress_push() -> None:
    """One job per indexed series. What you read in Komga goes back to the lists."""
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        result = await session.execute(
            text(
                """
                select distinct s.id
                  from series s
                  join list_entry e on e.series_id = s.id
                  left join provider_token t
                    on t.provider = e.provider and t.profile_id = e.profile_id
                 where s.komga_series_id is not null
                   and e.profile_id = manager_profile_id()
                   and (t.provider is not null
                        or e.provider = any(cast(:keyed as text[])))
                """
            ),
            {"keyed": keyed_providers(await profiles.manager(session))},
        )
        series_ids = [row[0] for row in result.all()]
        for series_id in series_ids:
            await repo.enqueue(
                session,
                JobType.PROGRESS_PUSH,
                {"series_id": series_id},
                series_id=series_id,
                dedupe_key=f"progress_push:{series_id}",
            )
        await session.commit()
    log.info("cron: queued progress push for %d series", len(series_ids))


async def enqueue_jnc_library_sync() -> None:
    async with get_sessionmaker()() as session:
        await repo.enqueue(session, JobType.JNC_LIBRARY_SYNC, {}, dedupe_key="jnc_library_sync")
        await session.commit()
    log.info("cron: queued J-Novel Club library sync")


async def enqueue_library_audit() -> None:
    async with get_sessionmaker()() as session:
        await repo.enqueue(session, JobType.LIBRARY_AUDIT, {}, dedupe_key="library_audit")
        await session.commit()
    log.info("cron: queued library audit")


# Keyed by the ids in app.cron, which is also what the dashboard reports on.
# A job named there with nothing to run here would be reported as scheduled
# and never fire.
ENQUEUERS = {
    "list_sync": enqueue_list_sync,
    "chapter_discover": enqueue_chapter_discover,
    "progress_push": enqueue_progress_push,
    "anime_list_sync": enqueue_anime_list_sync,
    "jnc_library_sync": enqueue_jnc_library_sync,
    "library_audit": enqueue_library_audit,
}


async def load_registry() -> None:
    """The registry is loaded here rather than queried per job - see
    app/sources/registry.py - so a download or a search job never waits on
    Postgres just to find out which sites are enabled. After boot,
    app/worker/sources_watch.py rebuilds it whenever Settings changes it.

    The generated catalogue is read in first, so a deploy that ships a new one
    picks it up without a separate command. It is safe to do unattended: the
    load never touches source_pref, and the registry joins against it, so a
    site arriving in the catalogue is listed in Settings and searched by
    nothing until someone enables it there.
    """
    async with get_sessionmaker()() as session:
        try:
            await load_catalogue(session)
        except (OSError, ValueError) as exc:
            # A catalogue that will not parse is a bad deploy, not a reason for
            # the worker to refuse to start: whatever was loaded last time is
            # still in the table, and the jobs that depend on it still run.
            log.warning("catalogue not loaded, keeping the one in the database: %s", exc)
        await reload_sources(session)


class LibraryUnreachable(RuntimeError):
    """The library the database describes is not the one mounted here."""


async def verify_library_mount() -> None:
    """Refuse to start when the library is empty and the database says it is not.

    A `docker compose up` run from a git worktree resolves the relative default
    `./data/manga` against that worktree, which is a directory that has never
    existed - and Docker creates a missing bind source silently, as an empty
    one. Nothing complains. The worker then writes every archive into a phantom
    directory, marks each chapter downloaded, shows none of it in Komga, and,
    because `destination.exists()` is how a chapter is recognised as already
    held, fetches the same chapters again on every run against sources that
    rate-limit us. It presents as "downloads work but nothing reaches Komga",
    which is a long way from the cause.

    Both halves are required. A fresh install has an empty library and no
    downloaded chapters, and has to start normally; only the contradiction is
    worth stopping for.
    """
    library = Path(get_settings().library_path)
    async with get_sessionmaker()() as session:
        expected = (
            await session.execute(
                text("select count(*) from chapter where state = 'downloaded'")
            )
        ).scalar_one()

    if not expected:
        return

    found = (
        sum(1 for path in library.glob("**/*") if path.suffix in ARCHIVE_SUFFIXES)
        if library.is_dir()
        else 0
    )
    if found:
        return

    raise LibraryUnreachable(
        f"{library} holds no archives, but the database has {expected} chapters marked "
        "downloaded. The library mount is almost certainly wrong - check that "
        "LIBRARY_PATH_HOST is an absolute path, and that compose was not run from a "
        "git worktree, where the relative default resolves to a directory that does "
        "not exist."
    )


async def main() -> None:
    await verify_library_mount()
    await load_registry()

    lane_name = os.environ.get("LANE", Lane.FETCH.value)
    try:
        lane = Lane(lane_name)
    except ValueError:
        # A typo must not quietly lease everything, which is the behaviour the
        # lanes exist to remove.
        raise SystemExit(
            f"LANE must be one of {[member.value for member in Lane]}, not {lane_name!r}"
        ) from None

    types = types_for(lane)

    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        concurrency = await settings_store.concurrency_for(session, lane)
        expressions = {
            job.id: await settings_store.get(session, job.setting_key) for job in CRON_JOBS
        }

    # The crons all enqueue fetch-lane work, and a second scheduler would fire
    # every one of them twice against the user's real MyAnimeList and AniList
    # accounts. One lane owns them.
    scheduler = None
    if lane is Lane.FETCH:
        scheduler = AsyncIOScheduler(timezone="UTC")
        for job in CRON_JOBS:
            scheduler.add_job(
                ENQUEUERS[job.id], CronTrigger.from_crontab(expressions[job.id]), id=job.id
            )
        scheduler.start()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    log.info(
        "worker up: lane=%s concurrency=%d %s",
        lane,
        concurrency,
        " ".join(f"{name}='{expression}'" for name, expression in expressions.items())
        if scheduler is not None
        else "(no scheduler in this lane)",
    )
    await asyncio.gather(
        work_loop(concurrency, stop, types), reclaim_loop(stop, types), watch_sources(stop)
    )
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    # Same reason the API closes these on shutdown: the connections and
    # cookie jars each SiteClient holds have no other owner to release them.
    await close_site_clients()
    log.info("worker down")


if __name__ == "__main__":
    asyncio.run(main())
