package app.soshuhen.detail

import app.soshuhen.api.JobEvent
import app.soshuhen.core.Availability
import app.soshuhen.core.ChapterRow

/** The jobs that fetch from a source. Only these move a row towards the device. */
val DOWNLOAD_JOBS = setOf("download_batch", "download_chapter", "volume_download")

// What POST /api/series/{id}/download picks up: it skips the rest silently.
private val CHAPTER_REQUESTABLE = setOf("known", "failed", "skipped", "streaming", "offloaded")

// What POST /api/volumes/{id}/download accepts; anything else is a 409.
private val VOLUME_REQUESTABLE = setOf("known", "failed", "offloaded")

private val IN_FLIGHT = setOf("queued", "downloading")

// Where a download the server gave up on leaves a row. No handler sets `failed`
// on a chapter, but an older row can still carry it.
private val GAVE_UP = setOf("known", "failed", "skipped")

private const val RETRY = "job.retry"

fun concerns(event: JobEvent, seriesId: Long): Boolean =
    event.seriesId == seriesId && event.jobType in DOWNLOAD_JOBS

fun canRequest(row: ChapterRow): Boolean =
    row.availability == Availability.NotDownloaded && row.state in CHAPTER_REQUESTABLE

fun canRequest(row: VolumeRow): Boolean =
    row.id != null && row.availability == Availability.NotDownloaded && row.state in VOLUME_REQUESTABLE

enum class DownloadNote { Queued, Downloading, WillRetry, CouldNotDownload }

/**
 * What this screen asked the server for, and the last download event it heard
 * for the series. Nothing here is stored: closing the screen forgets it.
 */
data class Requested(
    val chapters: Set<Long> = emptySet(),
    val volumes: Set<Long> = emptySet(),
    val lastEvent: String? = null,
    val message: String? = null,
)

/**
 * A job that saved some of its batch still ends `job.done`, so a row this screen
 * asked for that is back where it started has to be read as a failure.
 */
fun noteFor(state: String?, asked: Boolean, requested: Requested): DownloadNote? = when {
    state == "queued" -> DownloadNote.Queued
    state == "downloading" -> DownloadNote.Downloading
    !asked || state !in GAVE_UP -> null
    requested.lastEvent == RETRY -> DownloadNote.WillRetry
    requested.lastEvent == "job.done" || requested.lastEvent == "job.failed" -> DownloadNote.CouldNotDownload
    else -> null
}

/** A retry leaves nothing in flight for minutes, but the server has not given up. */
fun keepListening(states: List<String?>, requested: Requested): Boolean =
    states.any { it in IN_FLIGHT } || requested.lastEvent == RETRY

fun missingOnDevice(rows: List<ChapterRow>, volumes: List<VolumeRow>): Boolean =
    rows.any { it.availability == Availability.OnServer } || volumes.any { it.availability == Availability.OnServer }
