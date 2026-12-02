package app.soshuhen.api

import io.ktor.client.plugins.HttpTimeoutConfig
import io.ktor.client.plugins.timeout
import io.ktor.client.request.header
import io.ktor.client.request.prepareGet
import io.ktor.client.statement.bodyAsChannel
import io.ktor.http.HttpHeaders
import io.ktor.utils.io.readUTF8Line
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** One job's outcome as the server announces it on `/api/events`. */
data class JobEvent(val event: String, val seriesId: Long?, val jobType: String?, val message: String?)

@Serializable
private data class JobEventData(
    @SerialName("series_id") val seriesId: Long? = null,
    @SerialName("job_type") val jobType: String? = null,
    val message: String? = null,
)

// The keepalive says nothing. The greeting is kept: it says the stream is
// connected, and anything that ended before then has to be read off a reload.
private val CONTROL = setOf("ping")

/** Collects one frame's lines until the blank line that ends it. */
private class Frame {
    private var event: String? = null
    private val data = StringBuilder()

    /** The finished event when [line] closes a frame, else null. */
    fun feed(line: String): JobEvent? {
        if (line.isEmpty()) return finish()
        when {
            line.startsWith("event:") -> event = line.removePrefix("event:").trim()
            line.startsWith("data:") -> {
                if (data.isNotEmpty()) data.append('\n')
                data.append(line.removePrefix("data:").trimStart())
            }
        }
        return null
    }

    private fun finish(): JobEvent? {
        val name = event ?: "job.progress"
        val body = data.toString()
        event = null
        data.clear()
        if (name in CONTROL || body.isEmpty()) return null
        val parsed = try {
            SoshuhenJson.decodeFromString<JobEventData>(body)
        } catch (_: Exception) {
            return null
        }
        return JobEvent(name, parsed.seriesId, parsed.jobType, parsed.message)
    }
}

fun parseSse(lines: List<String>): List<JobEvent> {
    val frame = Frame()
    return lines.mapNotNull(frame::feed)
}

/**
 * The server's job announcements, for as long as the connection holds.
 * Completes when the server closes the body; throws when the connection fails.
 */
fun SoshuhenApi.jobEvents(): Flow<JobEvent> = flow {
    httpClient.prepareGet("$baseUrl/api/events") {
        header(HttpHeaders.Accept, "text/event-stream")
        // The shared client's 15 s request timeout covers the whole body, and
        // this body is meant to stay open for as long as the screen waits.
        // OkHttp's own 10 s read timeout would cut it between the server's pings,
        // which come every 20 s at the latest: a stalled socket is what to detect.
        timeout {
            requestTimeoutMillis = HttpTimeoutConfig.INFINITE_TIMEOUT_MS
            socketTimeoutMillis = 45_000
        }
    }.execute { response ->
        if (response.status.value !in 200..299) throw ApiException(response.status.value)
        val channel = response.bodyAsChannel()
        val frame = Frame()
        while (true) {
            val line = channel.readUTF8Line() ?: break
            frame.feed(line)?.let { emit(it) }
        }
        // A body cut without its closing blank line still ends its last frame.
        frame.feed("")?.let { emit(it) }
    }
}
