package app.soshuhen.core

import app.soshuhen.api.SeriesDetail
import kotlin.math.floor

// Shared by the series screen and the reader, which must agree on what can be
// read from where.

/** Where a chapter can be read from. */
enum class Availability { OnDevice, OnServer, NotDownloaded }

data class ChapterRow(
    val id: Long,
    val number: Double,
    val title: String?,
    val read: Boolean,
    val availability: Availability,
    // The server's own word for the chapter (downloaded, known, queued...), as the web's table shows it.
    val state: String? = null,
) {
    /**
     * The server holds no file for it, so a copy on this device is the only one.
     * Not only offloaded: a download again that failed or was cancelled leaves
     * the row known or failed, and the device copy is still all there is.
     */
    val onlyCopy: Boolean get() = state != null && state != "downloaded"

    /** The server deleted its copy for a device; with none here either, only the web can fetch it again. */
    val offloaded: Boolean get() = state == OFFLOADED
}

const val OFFLOADED = "offloaded"

/** The pill for a row whose file is on the device; null when it is not. */
fun deviceLabel(row: ChapterRow): String? = when {
    row.availability != Availability.OnDevice -> null
    row.onlyCopy -> "On device only"
    else -> "On device"
}

fun chapterRows(detail: SeriesDetail, onDevice: Set<Long> = emptySet()): List<ChapterRow> = detail.chapters
    .sortedByDescending { it.number }
    .map {
        ChapterRow(
            id = it.id,
            number = it.number,
            title = it.title,
            // Lists count whole chapters, as the server's complete route does:
            // 2.5 is read once chapter 2 is.
            read = floor(it.number) <= detail.series.progress,
            // A copy on the device is what reading will use, whatever the server says.
            availability = if (it.id in onDevice) {
                Availability.OnDevice
            } else if (it.state == "downloaded" && it.filePath != null) {
                Availability.OnServer
            } else {
                Availability.NotDownloaded
            },
            state = it.state,
        )
    }

/**
 * Whether [row] opens from a file: a copy on the device always, the server's
 * file only at home. The prose reader has nothing else; [comicReadable] adds
 * what the comic reader can stream.
 */
fun readableFrom(row: ChapterRow, home: Boolean): Boolean =
    row.availability == Availability.OnDevice || (home && row.availability == Availability.OnServer)

/**
 * The comic reader also opens a chapter the server has not downloaded, at
 * home: the server fetches its pages from the source as they are read, as the
 * web reader has it do.
 */
fun comicReadable(row: ChapterRow, home: Boolean): Boolean =
    readableFrom(row, home) || (home && row.availability == Availability.NotDownloaded)

// Here rather than in the reader so the series screen can say the same thing
// before the reader is ever opened.
const val NOT_ON_DEVICE = "Not on this device. It will be copied the next time you are home."

// Only a chapter the server holds as a file is ever copied, so the promise in
// NOT_ON_DEVICE would be false for one it never downloaded. Said for a novel,
// which cannot stream, at home as well as away.
const val NOT_DOWNLOADED = "Not downloaded on the server yet."

// A comic away from home: at home it would stream, so that is the way to it.
const val NOT_DOWNLOADED_AWAY = "Not downloaded on the server yet. Read it at home, or tap Download."

// Offloaded, then deleted from the phone too. Download on the series screen
// asks the server for it again; said at home and away alike, so it names the
// button rather than where to be.
const val REMOVED_FROM_SERVER = "Removed from server. Tap Download to get it back."

const val ONLY_COPY = "This is the only copy. It will have to be downloaded again from the source."

/** Why the reader would refuse [row] from where the phone is, or null when it would open it. */
fun unreadableReason(row: ChapterRow, home: Boolean, comic: Boolean = false): String? = when {
    if (comic) comicReadable(row, home) else readableFrom(row, home) -> null
    row.offloaded -> REMOVED_FROM_SERVER
    row.availability == Availability.NotDownloaded -> if (comic) NOT_DOWNLOADED_AWAY else NOT_DOWNLOADED
    else -> NOT_ON_DEVICE
}
