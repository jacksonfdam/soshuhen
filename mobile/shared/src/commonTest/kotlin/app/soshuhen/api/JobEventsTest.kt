package app.soshuhen.api

import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.client.plugins.HttpTimeoutCapability
import io.ktor.client.plugins.HttpTimeoutConfig
import io.ktor.client.request.HttpRequestData
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.headersOf
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class JobEventsTest {
    @Test
    fun parsesDoneRetryAndFailed() {
        val lines = """
            event: job.done
            data: {"job_id":1,"series_id":7,"job_type":"download_batch"}

            event: job.retry
            data: {"job_id":2,"series_id":7,"job_type":"download_batch","message":"timeout"}

            event: job.failed
            data: {"job_id":3,"series_id":7,"job_type":"download_batch"}

        """.trimIndent().lines()
        assertEquals(
            listOf(
                JobEvent("job.done", 7, "download_batch", null),
                JobEvent("job.retry", 7, "download_batch", "timeout"),
                JobEvent("job.failed", 7, "download_batch", null),
            ),
            parseSse(lines),
        )
    }

    // The greeting is kept: it says the stream is connected, and whatever ended
    // before it has to be read off a reload, not waited for.
    @Test
    fun keepsHello() {
        val events = parseSse(listOf("event: hello", """data: {"ok":true}""", ""))
        assertEquals(listOf(JobEvent("hello", null, null, null)), events)
    }

    @Test
    fun dropsPingAndBrokenData() {
        val lines = """
            event: ping
            data: {}

            event: job.done
            data: not json

        """.trimIndent().lines()
        assertEquals(emptyList(), parseSse(lines))
    }

    @Test
    fun nullSeriesStaysNull() {
        val events = parseSse(listOf("event: job.done", """data: {"series_id":null,"job_type":"komga_scan"}""", ""))
        assertNull(events.single().seriesId)
    }

    @Test
    fun streamRequestHasNoTimeout() = runTest {
        val requests = mutableListOf<HttpRequestData>()
        val engine = MockEngine { request ->
            requests += request
            respond(
                "event: job.done\ndata: {\"series_id\":7,\"job_type\":\"download_chapter\"}\n\n",
                HttpStatusCode.OK,
                headersOf(HttpHeaders.ContentType, "text/event-stream"),
            )
        }
        val api = SoshuhenApi("http://10.0.0.5:8080", soshuhenHttpClient(engine))
        assertEquals(listOf(JobEvent("job.done", 7, "download_chapter", null)), api.jobEvents().toList())
        val request = requests.single()
        assertEquals("/api/events", request.url.encodedPath)
        assertTrue(request.headers[HttpHeaders.Accept]!!.contains("text/event-stream"))
        assertEquals(
            HttpTimeoutConfig.INFINITE_TIMEOUT_MS,
            request.getCapabilityOrNull(HttpTimeoutCapability)?.requestTimeoutMillis,
        )
        // OkHttp's own 10 s read timeout would cut the stream between the
        // server's pings, which come every 20 s at the latest.
        assertEquals(45_000L, request.getCapabilityOrNull(HttpTimeoutCapability)?.socketTimeoutMillis)
    }
}
