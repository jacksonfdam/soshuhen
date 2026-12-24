"""Postgres-backed job queue.

Leasing uses SELECT ... FOR UPDATE SKIP LOCKED so that several workers can pull
from the same table without blocking each other. A lease carries an expiry: a
worker that dies leaves its job to be reclaimed instead of losing it.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import JobType

NOTIFY_CHANNEL = "jobs"
BACKOFF_BASE_SECONDS = 60
BACKOFF_FACTOR = 5

# Job types whose work is a read of what earlier jobs wrote. For these, a
# duplicate arriving while one is leased is not redundant: the running one may
# already have read past the new write. Two download batches for series 347
# finished two seconds apart; the second's komga_scan was dropped against the
# first's, which reconciled before chapter 3 reached Komga and left it with no
# komga_book_id. Every other type keeps dropping the duplicate - an hourly sync
# landing on a running one gains nothing from a second.
RERUN_WHEN_BUSY = frozenset({JobType.KOMGA_SCAN})

# Enough for the holder to finish between our insert and our update a couple of
# times over; each round trip waits on the holder's row lock, so this is not a
# spin.
ENQUEUE_ROUNDS = 3


@dataclass(frozen=True)
class LeasedJob:
    id: int
    type: JobType
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    series_id: int | None


def backoff_delay(attempts: int) -> timedelta:
    """1 min, 5 min, 25 min. `attempts` is the count after the failed try."""
    exponent = max(attempts - 1, 0)
    return timedelta(seconds=BACKOFF_BASE_SECONDS * (BACKOFF_FACTOR**exponent))


async def enqueue(
    session: AsyncSession,
    job_type: JobType,
    payload: dict[str, Any] | None = None,
    *,
    priority: int = 100,
    dedupe_key: str | None = None,
    series_id: int | None = None,
    run_after: datetime | None = None,
    max_attempts: int = 3,
) -> int | None:
    """Insert a job. Returns None when an identical job is already waiting.

    Deduplication is enforced by a partial unique index over (type, dedupe_key)
    restricted to pending and leased rows, so a finished job never blocks a
    later identical one.

    For a type in `RERUN_WHEN_BUSY`, a duplicate of a leased job is not dropped
    but recorded on that job, and `complete` queues it once more. Narrowing the
    index to pending rows would have done the same with no new column, but it
    lets two workers run one key at once and makes `fail` and `reclaim_expired`
    collide with the index when they put a leased job back.
    """
    for _ in range(ENQUEUE_ROUNDS):
        job_id = await _insert(
            session, job_type, payload, priority, dedupe_key, series_id, run_after, max_attempts
        )
        if job_id is None and dedupe_key is not None:
            # Dropping the duplicate must not drop its urgency: a manual request
            # deduped against a cron twin waiting at 100 used to be answered ok
            # while the twin sat behind every job created a moment before it.
            await _promote_waiting_twin(session, job_type, dedupe_key, priority)
        if job_id is not None or dedupe_key is None or job_type not in RERUN_WHEN_BUSY:
            return job_id
        if await _request_rerun(session, job_type, dedupe_key):
            return None
        if await _waiting_twin(session, job_type, dedupe_key):
            return None
        # The leased twin finished between the insert and the update, so the
        # index is free again and the next insert should land.
    return None


async def _insert(
    session: AsyncSession,
    job_type: JobType,
    payload: dict[str, Any] | None,
    priority: int,
    dedupe_key: str | None,
    series_id: int | None,
    run_after: datetime | None,
    max_attempts: int,
) -> int | None:
    result = await session.execute(
        text(
            """
            insert into job (type, payload, state, priority, attempts, max_attempts,
                             run_after, dedupe_key, series_id, created_at)
            values (:type, cast(:payload as jsonb), 'pending', :priority, 0, :max_attempts,
                    coalesce(:run_after, now()), :dedupe_key, :series_id, now())
            on conflict do nothing
            returning id
            """
        ),
        {
            "type": str(job_type),
            "payload": json.dumps(payload or {}),
            "priority": priority,
            "max_attempts": max_attempts,
            "run_after": run_after,
            "dedupe_key": dedupe_key,
            "series_id": series_id,
        },
    )
    row = result.first()
    return row[0] if row else None


async def _promote_waiting_twin(
    session: AsyncSession, job_type: JobType, dedupe_key: str, priority: int
) -> None:
    """Raise a pending twin to this priority. Never lowers one."""
    await session.execute(
        text(
            """
            update job set priority = :priority
             where type = :type and dedupe_key = :dedupe_key
               and state = 'pending' and priority > :priority
            """
        ),
        {"type": str(job_type), "dedupe_key": dedupe_key, "priority": priority},
    )


async def _request_rerun(session: AsyncSession, job_type: JobType, dedupe_key: str) -> bool:
    """Flag a leased twin to run once more. False when no twin is leased."""
    result = await session.execute(
        text(
            """
            update job set rerun_requested = true
             where type = :type and dedupe_key = :dedupe_key and state = 'leased'
            returning id
            """
        ),
        {"type": str(job_type), "dedupe_key": dedupe_key},
    )
    return result.first() is not None


async def _waiting_twin(session: AsyncSession, job_type: JobType, dedupe_key: str) -> bool:
    result = await session.execute(
        text(
            """
            select 1 from job
             where type = :type and dedupe_key = :dedupe_key and state = 'pending'
            """
        ),
        {"type": str(job_type), "dedupe_key": dedupe_key},
    )
    return result.first() is not None


async def lease(
    session: AsyncSession, *, types: Sequence[str], lease_seconds: int = 900
) -> LeasedJob | None:
    """Claim the highest-priority runnable job in this lane, or None.

    `types` is required rather than defaulting to every type. A caller that
    forgot it would silently restore the single queue this argument exists to
    split, and that failure reads as a performance problem rather than as a
    missing argument.
    """
    result = await session.execute(
        text(
            """
            with claimed as (
                select id from job
                 where state = 'pending' and run_after <= now()
                   and type = any(cast(:types as text[]))
                 order by priority, created_at
                 for update skip locked
                 limit 1
            )
            update job
               set state = 'leased',
                   lease_until = now() + make_interval(secs => :lease_seconds),
                   started_at = coalesce(started_at, now()),
                   attempts = attempts + 1
              from claimed
             where job.id = claimed.id
            returning job.id, job.type, job.payload, job.attempts, job.max_attempts, job.series_id
            """
        ),
        {"lease_seconds": lease_seconds, "types": list(types)},
    )
    row = result.first()
    if row is None:
        return None
    return LeasedJob(
        id=row.id,
        type=JobType(row.type),
        payload=row.payload or {},
        attempts=row.attempts,
        max_attempts=row.max_attempts,
        series_id=row.series_id,
    )


async def renew_lease(session: AsyncSession, job_id: int, *, lease_seconds: int = 900) -> None:
    """Push a long-running job's expiry forward so it is not reclaimed mid-flight."""
    await session.execute(
        text(
            """
            update job
               set lease_until = now() + make_interval(secs => :lease_seconds)
             where id = :job_id and state = 'leased'
            """
        ),
        {"job_id": job_id, "lease_seconds": lease_seconds},
    )


async def complete(session: AsyncSession, job_id: int) -> None:
    """Mark a job done, and queue its successor if one was asked for mid-run.

    The successor is a new row rather than this one put back, so the log keeps
    the two runs apart and this one's history reads as the run it was.
    """
    # Locked and read before the update, not read back from it: a subquery in
    # RETURNING sees the statement's snapshot, so a flag set by an enqueue this
    # update waited on would read as false and the rerun would be lost.
    result = await session.execute(
        text("select rerun_requested from job where id = :job_id for update"),
        {"job_id": job_id},
    )
    rerun = result.scalar_one_or_none()
    await session.execute(
        text(
            """
            update job
               set state = 'done', finished_at = now(), lease_until = null, last_error = null,
                   rerun_requested = false
             where id = :job_id
            """
        ),
        {"job_id": job_id},
    )
    if not rerun:
        return
    await session.execute(
        text(
            """
            insert into job (type, payload, state, priority, attempts, max_attempts,
                             run_after, dedupe_key, series_id, created_at)
            select type, payload, 'pending', priority, 0, max_attempts,
                   now(), dedupe_key, series_id, now()
              from job where id = :job_id
            on conflict do nothing
            """
        ),
        {"job_id": job_id},
    )


async def fail(session: AsyncSession, job_id: int, error: str, *, permanent: bool = False) -> bool:
    """Record a failure. Returns True when the job is retired for good.

    A permanent failure skips the retry ladder: a chapter that does not exist on
    the source will not start existing on the third attempt.
    """
    result = await session.execute(
        text("select attempts, max_attempts from job where id = :job_id"),
        {"job_id": job_id},
    )
    row = result.first()
    if row is None:
        return True

    retire = permanent or row.attempts >= row.max_attempts
    if retire:
        await session.execute(
            text(
                """
                update job
                   set state = 'failed', finished_at = now(), lease_until = null,
                       last_error = :error, permanent = :permanent
                 where id = :job_id
                """
            ),
            {"job_id": job_id, "error": error[:4000], "permanent": permanent},
        )
        return True

    await session.execute(
        text(
            """
            update job
               set state = 'pending', lease_until = null, last_error = :error,
                   run_after = now() + make_interval(secs => :delay)
             where id = :job_id
            """
        ),
        {
            "job_id": job_id,
            "error": error[:4000],
            "delay": int(backoff_delay(row.attempts).total_seconds()),
        },
    )
    return False


async def already_queued(session: AsyncSession, job_id: int) -> bool:
    """Whether an equivalent job is already waiting to run.

    `ix_job_dedupe` is unique over (type, dedupe_key) for pending and leased
    rows, so putting this one back would violate it - which is how retry used
    to answer "Internal Server Error". Two failed jobs sharing a key is
    ordinary: the ladder gives up on one, the cron enqueues the work again, and
    two rows now describe the same job.
    """
    result = await session.execute(
        text(
            """
            select 1
              from job failed
              join job queued
                on queued.type = failed.type
               and queued.dedupe_key = failed.dedupe_key
               and queued.state in ('pending', 'leased')
             where failed.id = :job_id and failed.dedupe_key is not null
             limit 1
            """
        ),
        {"job_id": job_id},
    )
    return result.first() is not None


async def retry(session: AsyncSession, job_id: int) -> bool:
    """Manual retry from the interface: clear the ladder and run now.

    Returns whether anything was requeued. A permanently failed job is refused:
    retrying a progress write to a series no writable list holds, or a chapter
    the source carries in no language we asked for, fails again a second later.
    Saying so lets the caller explain the refusal instead of appearing to do
    nothing.

    A job whose work is already queued is refused too, and for a different
    reason - see `already_queued`. That one is not a refusal the reader needs
    to act on, so the caller tells the two apart before reporting.
    """
    result = await session.execute(
        text(
            """
            update job
               set state = 'pending', attempts = 0, lease_until = null, last_error = null,
                   run_after = now(), finished_at = null, priority = 0
             where id = :job_id and state in ('failed', 'done') and not permanent
               and not exists (
                   select 1 from job queued
                    where queued.state in ('pending', 'leased')
                      and queued.type = job.type
                      and queued.dedupe_key is not null
                      and queued.dedupe_key = job.dedupe_key
               )
            returning id
            """
        ),
        {"job_id": job_id},
    )
    return result.first() is not None


async def reclaim_orphaned_chapters(session: AsyncSession) -> int:
    """Put back chapters that claim to be in flight with no job behind them.

    `download_batch` marks its chapters `downloading` and commits before
    fetching anything, so the screen can show what is under way. If the job
    then disappears without reaching its completion path - the worker recreated
    mid-batch, the retry ladder exhausted, the row removed - nothing puts the
    state back.

    It never heals on its own: auto-download and the download screen both queue
    chapters in state `known`, so one stuck in `downloading` is invisible to
    them. It is never retried and never downloads, while the interface keeps
    saying "Downloading", which reads as slow rather than dead.

    `queued` is the same kind of claim and gets the same treatment.

    The two job shapes name the chapter differently - `chapter_id` for one,
    `chapter_ids` for a batch - so both are matched, and matched exactly. A
    substring search over the payload would have let a job for chapter 11 shield
    chapter 1 from being reclaimed, which is the kind of near-miss that leaves a
    single chapter stuck and no pattern to notice it by.
    """
    result = await session.execute(
        text(
            """
            update chapter
               set state = 'known'
             where state in ('downloading', 'queued')
               and not exists (
                   select 1 from job
                    where job.state in ('pending', 'leased')
                      and (
                          (job.payload ->> 'chapter_id')::bigint = chapter.id
                          or job.payload -> 'chapter_ids' @> to_jsonb(chapter.id)
                      )
               )
            returning id
            """
        )
    )
    return len(result.fetchall())


async def retry_failed(session: AsyncSession) -> int:
    """Retry every failure that retrying could help. Returns how many.

    The permanent ones are skipped for the reason a single retry skips them:
    nothing about a second attempt goes differently, and putting them back only
    fills the failed list again a second later.

    Two more have to be skipped, and both are the dedupe index rather than a
    policy. `ix_job_dedupe` is unique on (type, dedupe_key) while a job is
    pending or leased, so a batch cannot requeue several failures sharing one
    key, and cannot requeue a failure whose twin is already waiting. The live
    queue held both shapes at once — five progress_write failures for one
    series — and requeueing them together raised rather than returned.

    So: one row per key, and only where nothing is already holding it. A key
    left behind is not lost, because the row that was requeued does the same
    work, and a key already waiting is work that is going to happen anyway.
    """
    result = await session.execute(
        text(
            """
            with candidates as (
                select distinct on (type, coalesce(dedupe_key, id::text))
                       id, type, dedupe_key
                  from job
                 where state = 'failed' and not permanent
                 order by type, coalesce(dedupe_key, id::text), id
            )
            update job
               set state = 'pending', attempts = 0, lease_until = null, last_error = null,
                   run_after = now(), finished_at = null, priority = 0
             where id in (
                 select c.id
                   from candidates c
                  where c.dedupe_key is null
                     or not exists (
                         select 1 from job other
                          where other.type = c.type
                            and other.dedupe_key = c.dedupe_key
                            and other.state in ('pending', 'leased')
                     )
             )
            returning id
            """
        )
    )
    return len(result.fetchall())


async def clear_failed_jobs(session: AsyncSession) -> int:
    """Delete every failed job. Returns how many went.

    This used to remove only the permanent ones, on the reasoning that an
    ordinary failure is work still owed and clearing it would throw that away
    quietly. The reasoning holds; what it missed is that nothing in practice
    ever set `permanent`, so the control it guarded could not appear at all and
    a queue of dead failures had no way out.

    So the scope is the whole list and the honesty moves to the point of use:
    the screen names how many will go and says the work is not retried, rather
    than a comment here deciding it for the reader. A failure that mattered is
    recoverable - the chapter is still missing, and discovery queues it again.
    """
    result = await session.execute(
        text("delete from job where state = 'failed' returning id")
    )
    return len(result.fetchall())


async def promote_series(session: AsyncSession, series_id: int) -> int:
    """Put a series' waiting work at the front. Returns how many jobs moved.

    Priority is what the lease already orders by, and 0 is what a manual retry
    uses to mean "run this next", so promoting borrows the same number rather
    than inventing a second scale. Only pending rows move: a job a worker holds
    is already running and has no queue position left to improve.
    """
    result = await session.execute(
        text(
            """
            update job set priority = 0
             where series_id = :series_id and state = 'pending'
            returning id
            """
        ),
        {"series_id": series_id},
    )
    return len(result.fetchall())


async def cancel_series(session: AsyncSession, series_id: int) -> int:
    """Drop a series' waiting work. Returns how many jobs went.

    Deliberately only `pending`. Nothing can stop a job a worker is running —
    there is no cancellation protocol, and deleting the row would strand the
    chapter it is part-way through writing while the worker carried on.
    """
    result = await session.execute(
        text(
            """
            delete from job
             where series_id = :series_id and state = 'pending'
            returning id
            """
        ),
        {"series_id": series_id},
    )
    return len(result.fetchall())


async def reclaim_expired(session: AsyncSession, *, types: Sequence[str]) -> int:
    """Return this lane's dead leases to the pending pool. Returns how many.

    Scoped to the lane so neither worker depends on the other being alive: a
    download worker stopped for an hour must not strand fetch work, and must not
    have a job it is still running handed back by a process that cannot see it.
    """
    result = await session.execute(
        text(
            """
            update job
               set state = 'pending', lease_until = null,
                   last_error = coalesce(last_error, 'lease expired, reclaimed')
             where state = 'leased' and lease_until < now()
               and type = any(cast(:types as text[]))
            returning id
            """
        ),
        {"types": list(types)},
    )
    return len(result.fetchall())


async def log_event(
    session: AsyncSession,
    job_id: int,
    message: str,
    *,
    pct: float | Decimal | None = None,
    level: str = "info",
    notify: bool = True,
) -> None:
    """Append a progress line and wake the SSE stream.

    The notification payload is deliberately small: listeners get the job id and
    enough context to update a row, not the event body.
    """
    # A job can be deleted under a worker still running it (clearing failed
    # jobs, or a series removed): a plain insert then hit the foreign key and
    # killed the handler over a log line. No row, no event.
    written = await session.execute(
        text(
            """
            insert into job_event (job_id, ts, level, message, pct)
            select id, now(), :level, :message, :pct from job where id = :job_id
            returning job_id
            """
        ),
        {"job_id": job_id, "level": level, "message": message[:4000], "pct": pct},
    )
    if written.first() is None:
        return
    if notify:
        await notify_job(session, job_id, event="job.progress", pct=pct, message=message)


async def notify_job(
    session: AsyncSession,
    job_id: int,
    *,
    event: str,
    pct: float | Decimal | None = None,
    message: str | None = None,
    series_id: int | None = None,
    job_type: JobType | None = None,
) -> None:
    # series_id alone cannot say what finished: a download and a progress write
    # for the same series carry the same id, so a listener waiting on one of
    # them would act on the other's outcome.
    payload = json.dumps(
        {
            "event": event,
            "job_id": job_id,
            "job_type": str(job_type) if job_type is not None else None,
            "pct": float(pct) if pct is not None else None,
            "message": (message or "")[:200],
            "series_id": series_id,
            "ts": datetime.now(UTC).isoformat(),
        }
    )
    await session.execute(
        text("select pg_notify(:channel, :payload)"),
        {"channel": NOTIFY_CHANNEL, "payload": payload},
    )


async def counts_by_state(session: AsyncSession) -> dict[str, int]:
    result = await session.execute(text("select state, count(*) from job group by state"))
    return {state: count for state, count in result.all()}
