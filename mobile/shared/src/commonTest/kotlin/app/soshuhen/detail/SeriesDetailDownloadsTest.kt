package app.soshuhen.detail

import app.soshuhen.api.SoshuhenApi
import app.soshuhen.api.soshuhenHttpClient
import app.soshuhen.core.DeviceLibrary
import app.soshuhen.core.FakeChapterFolder
import app.soshuhen.core.ImportReport
import app.soshuhen.core.LocalStore
import app.soshuhen.core.SyncProgress
import app.soshuhen.core.testDatabase
import app.soshuhen.db.SoshuhenDatabase
import app.soshuhen.ui.LoadState
import androidx.lifecycle.viewModelScope
import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.MockEngineConfig
import io.ktor.client.engine.mock.respond
import io.ktor.client.engine.mock.respondError
import io.ktor.client.engine.mock.toByteArray
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.headersOf
import io.ktor.utils.io.ByteChannel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlin.test.AfterTest
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertIs
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

private fun detail(state12: String, file12: String? = null) = """{
  "series": {"id": 1, "title": "Frieren", "slug": "frieren", "kind": "comic", "status": "reading", "progress": 1},
  "metadata": {}, "volumes": [], "entries": [],
  "chapters": [
    {"id": 11, "number": 1.0, "state": "known", "file_path": null},
    {"id": 12, "number": 2.0, "state": "$state12", "file_path": ${file12?.let { "\"$it\"" } ?: "null"}}
  ]
}"""

private const val DONE_12 = "event: job.done\ndata: {\"series_id\":1,\"job_type\":\"download_batch\"}\n\n"
private const val DONE_OTHER = "event: job.done\ndata: {\"series_id\":2,\"job_type\":\"download_batch\"}\n\n"

@OptIn(ExperimentalCoroutinesApi::class)
class SeriesDetailDownloadsTest {
    private val dispatcher = StandardTestDispatcher()
    private lateinit var db: SoshuhenDatabase
    private lateinit var store: LocalStore
    private val home = MutableStateFlow(true)

    @BeforeTest fun setUp() {
        Dispatchers.setMain(dispatcher)
        db = testDatabase(dispatcher)
        store = LocalStore(db)
    }

    @AfterTest fun tearDown() {
        Dispatchers.resetMain()
        db.close()
    }

    /** A fake server: [details] answered in turn (the last repeats), [events] decides each stream. */
    private inner class Server(
        val details: List<String>,
        val events: () -> String?,
        val download: HttpStatusCode = HttpStatusCode.OK,
        val downloadBody: String = """{"ok":true,"queued":1}""",
    ) {
        var detailHits = 0
        var eventHits = 0
        var markedAtPost: Boolean? = null
        var downloadBodySent: String? = null

        val api: SoshuhenApi by lazy {
            val json = headersOf(HttpHeaders.ContentType, "application/json")
            val engine = MockEngine(
                MockEngineConfig().apply {
                    dispatcher = this@SeriesDetailDownloadsTest.dispatcher
                    addHandler { request ->
                        val path = request.url.encodedPath
                        when {
                            path.endsWith("/resume") -> respondError(HttpStatusCode.NotFound)
                            path == "/api/events" -> {
                                eventHits++
                                when (val body = events()) {
                                    null -> respond(ByteChannel(), HttpStatusCode.OK, headersOf(HttpHeaders.ContentType, "text/event-stream"))
                                    "500" -> respondError(HttpStatusCode.InternalServerError)
                                    else -> respond(body, HttpStatusCode.OK, headersOf(HttpHeaders.ContentType, "text/event-stream"))
                                }
                            }
                            path == "/api/series/1/download" -> {
                                markedAtPost = store.isMarked(1).first()
                                downloadBodySent = request.body.toByteArray().decodeToString()
                                if (download == HttpStatusCode.OK) respond(downloadBody, download, json) else respondError(download)
                            }
                            path == "/api/series/1" -> respond(details[minOf(detailHits++, details.size - 1)], HttpStatusCode.OK, json)
                            else -> respondError(HttpStatusCode.NotFound)
                        }
                    }
                },
            )
            SoshuhenApi("http://10.0.0.5:8080", soshuhenHttpClient(engine))
        }
    }

    private val copies = mutableListOf<Long>()
    private val copy: suspend (Long, (SyncProgress) -> Unit) -> ImportReport = { id, step ->
        copies += id
        step(SyncProgress.Starting)
        ImportReport(emptyMap(), emptyMap(), 0, null)
    }

    private fun vm(server: Server) =
        SeriesDetailViewModel(1, MutableStateFlow(server.api), home, store, DeviceLibrary(store, FakeChapterFolder()), copy = copy)

    private fun row(vm: SeriesDetailViewModel, id: Long) =
        assertIs<LoadState.Loaded<DetailUi>>(vm.state.value).data.rows.first { it.id == id }

    @Test fun requestChapterMarksThenAsks() = runTest(dispatcher) {
        val server = Server(listOf(detail("known"), detail("queued")), events = { null })
        val vm = vm(server)
        advanceUntilIdle()
        assertFalse(store.isMarked(1).first())
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertEquals(true, server.markedAtPost)
        val body = kotlinx.serialization.json.Json.parseToJsonElement(assertNotNull(server.downloadBodySent))
        assertEquals(kotlinx.serialization.json.Json.parseToJsonElement("""{"from_chapter":2.0,"to_chapter":2.0}"""), body)
        assertEquals(setOf(12L), vm.downloads.value.requested.chapters)
        vm.viewModelScope.cancel()
    }

    @Test fun doneEventReloadsAndCopiesOnce() = runTest(dispatcher) {
        val server = Server(
            listOf(detail("known"), detail("queued"), detail("downloaded", "/manga/frieren/c2.cbz")),
            events = { DONE_12 },
        )
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertEquals(listOf(1L), copies)
        assertNull(vm.downloads.value.copying)
        assertEquals("job.done", vm.downloads.value.requested.lastEvent)
        assertEquals(1, server.eventHits)
        assertFalse(vm.isListening)
    }

    @Test fun otherSeriesEventsAreIgnored() = runTest(dispatcher) {
        var served = false
        val server = Server(
            listOf(detail("known"), detail("queued")),
            events = { if (served) null else { served = true; DONE_OTHER } },
        )
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        // Load, the request's reload, and nothing for series 2's event.
        assertEquals(2, server.detailHits)
        assertTrue(copies.isEmpty())
        vm.viewModelScope.cancel()
    }

    @Test fun streamDropsTwiceThenOneReloadAndStop() = runTest(dispatcher) {
        val server = Server(listOf(detail("known"), detail("queued")), events = { "500" })
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertEquals(2, server.eventHits)
        // Load, the request's reload, and the one after giving up on the stream.
        assertEquals(3, server.detailHits)
        assertFalse(vm.isListening)
    }

    @Test fun queuedZeroIsNotAnError() = runTest(dispatcher) {
        val server = Server(listOf(detail("known")), events = { null }, downloadBody = """{"ok":true,"queued":0}""")
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertNull(vm.notice.value)
        // Nothing went in flight, so there is nothing to wait for.
        assertFalse(vm.isListening)
    }

    @Test fun requestFailureLeavesSeriesMarkedWithNotice() = runTest(dispatcher) {
        val server = Server(listOf(detail("known")), events = { null }, download = HttpStatusCode.InternalServerError)
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertTrue(assertNotNull(vm.notice.value).startsWith("Couldn't ask the server to download"))
        assertTrue(store.isMarked(1).first())
        assertEquals(0, server.eventHits)
    }

    @Test fun awayFromHomeDoesNothing() = runTest(dispatcher) {
        val server = Server(listOf(detail("known")), events = { null })
        val vm = vm(server)
        advanceUntilIdle()
        home.value = false
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertNull(server.markedAtPost)
        assertFalse(store.isMarked(1).first())
    }

    @Test fun clearingTheViewModelStopsListening() = runTest(dispatcher) {
        val server = Server(listOf(detail("known"), detail("queued")), events = { null })
        val vm = vm(server)
        advanceUntilIdle()
        vm.requestChapter(row(vm, 12))
        advanceUntilIdle()
        assertTrue(vm.isListening)
        vm.viewModelScope.cancel()
        advanceUntilIdle()
        assertFalse(vm.isListening)
        assertEquals(1, server.eventHits)
    }
}
