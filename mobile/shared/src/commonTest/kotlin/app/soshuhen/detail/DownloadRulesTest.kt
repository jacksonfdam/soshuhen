package app.soshuhen.detail

import app.soshuhen.api.JobEvent
import app.soshuhen.core.Availability
import app.soshuhen.core.ChapterRow
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class DownloadRulesTest {
    private fun chapter(state: String?, availability: Availability = Availability.NotDownloaded) =
        ChapterRow(id = 1, number = 1.0, title = null, read = false, availability = availability, state = state)

    private fun volume(state: String?, id: Long? = 4, availability: Availability = Availability.NotDownloaded) =
        VolumeRow(id = id, number = 1.0, title = null, read = false, availability = availability, state = state)

    @Test fun missingChaptersAreRequestable() {
        for (state in listOf("known", "failed", "skipped", "streaming", "offloaded")) assertTrue(canRequest(chapter(state)), state)
        for (state in listOf("queued", "downloading", null)) assertFalse(canRequest(chapter(state)), state.toString())
    }

    @Test fun downloadedRowsAreNotRequestable() {
        assertFalse(canRequest(chapter("downloaded", Availability.OnServer)))
        assertFalse(canRequest(volume("downloaded", availability = Availability.OnServer)))
    }

    @Test fun onDeviceRowsAreNotRequestable() {
        assertFalse(canRequest(chapter("offloaded", Availability.OnDevice)))
        assertFalse(canRequest(volume("offloaded", availability = Availability.OnDevice)))
    }

    @Test fun missingVolumesAreRequestableByWhatTheServerAccepts() {
        for (state in listOf("known", "failed", "offloaded")) assertTrue(canRequest(volume(state)), state)
        for (state in listOf("queued", "downloading", "skipped")) assertFalse(canRequest(volume(state)), state)
    }

    @Test fun volumeWithoutIdIsNotRequestable() {
        assertFalse(canRequest(volume("known", id = null)))
    }

    @Test fun concernsOnlyDownloadsOfThisSeries() {
        assertFalse(concerns(JobEvent("job.done", 7, "komga_scan", null), 7))
        assertFalse(concerns(JobEvent("job.done", 8, "download_batch", null), 7))
        assertFalse(concerns(JobEvent("job.done", null, "download_batch", null), 7))
        assertTrue(concerns(JobEvent("job.done", 7, "volume_download", null), 7))
        assertTrue(concerns(JobEvent("job.retry", 7, "download_chapter", null), 7))
    }

    @Test fun inFlightStatesShowWhoeverAsked() {
        assertEquals(DownloadNote.Queued, noteFor("queued", asked = false, Requested()))
        assertEquals(DownloadNote.Downloading, noteFor("downloading", asked = false, Requested()))
    }

    @Test fun doneButStillKnownIsCouldNotDownload() {
        assertEquals(DownloadNote.CouldNotDownload, noteFor("known", asked = true, Requested(lastEvent = "job.done")))
        assertEquals(DownloadNote.CouldNotDownload, noteFor("skipped", asked = true, Requested(lastEvent = "job.failed")))
        assertEquals(DownloadNote.CouldNotDownload, noteFor("failed", asked = true, Requested(lastEvent = "job.done")))
    }

    @Test fun retryIsWillRetry() {
        assertEquals(DownloadNote.WillRetry, noteFor("known", asked = true, Requested(lastEvent = "job.retry")))
    }

    @Test fun notAskedHereStaysQuiet() {
        assertNull(noteFor("known", asked = false, Requested(lastEvent = "job.done")))
    }

    @Test fun askedButNoEventYetStaysQuiet() {
        assertNull(noteFor("known", asked = true, Requested()))
        assertNull(noteFor("downloaded", asked = true, Requested(lastEvent = "job.done")))
    }

    @Test fun keepsListeningWhileAnythingIsInFlight() {
        assertTrue(keepListening(listOf("known", "queued"), Requested()))
        assertTrue(keepListening(listOf("downloading"), Requested()))
        assertFalse(keepListening(listOf("known", "downloaded"), Requested(lastEvent = "job.done")))
    }

    @Test fun retryKeepsListeningWithNothingInFlight() {
        assertTrue(keepListening(listOf("known"), Requested(lastEvent = "job.retry")))
    }

    @Test fun onServerRowsAreMissingOnDevice() {
        assertTrue(missingOnDevice(listOf(chapter("downloaded", Availability.OnServer)), emptyList()))
        assertTrue(missingOnDevice(emptyList(), listOf(volume("downloaded", availability = Availability.OnServer))))
        assertFalse(missingOnDevice(listOf(chapter("downloaded", Availability.OnDevice)), listOf(volume("known"))))
    }
}
