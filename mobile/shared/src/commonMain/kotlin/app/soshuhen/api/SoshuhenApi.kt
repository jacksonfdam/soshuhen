package app.soshuhen.api

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.plugins.HttpTimeoutConfig
import io.ktor.client.plugins.defaultRequest
import io.ktor.client.plugins.timeout
import io.ktor.client.request.get
import io.ktor.client.request.header
import io.ktor.client.request.prepareGet
import io.ktor.client.request.put
import io.ktor.client.request.post
import io.ktor.client.request.setBody
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsChannel
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlin.time.Instant

@Serializable
private data class PositionBody(
    @SerialName("chapter_id") val chapterId: Long,
    val page: Int,
    @SerialName("read_at") val readAt: String,
)

@Serializable
private data class CompleteBody(@SerialName("read_at") val readAt: String)

// No `custom`: the server's PrefsIn takes exactly these three.
@Serializable
private data class PrefsBody(val mode: String, val scale: String, val background: String)

class ApiException(val status: Int) : Exception("server answered $status")

@Serializable
private data class DownloadBody(
    @SerialName("from_chapter") val from: Double?,
    @SerialName("to_chapter") val to: Double?,
)

@Serializable
private data class AutoDownloadBody(val enabled: Boolean)

@Serializable
private data class QueuedCount(val queued: Int)

@Serializable
private data class QueuedFlag(val queued: Boolean)

@Serializable
private data class UnlockBody(val pin: String)

@Serializable
private data class UnlockAnswer(val ok: Boolean)

/** The header the server reads to know whose request this is. */
internal const val PROFILE_HEADER = "X-Soshuhen-Profile"

/**
 * The Soshuhen server, and nothing else: every URL here is built on [baseUrl].
 *
 * [profileKey] is whose requests these are. 0 is the managing profile and sends
 * no header, which is how the server reads a request that names nobody.
 */
class SoshuhenApi(val baseUrl: String, private val base: HttpClient, val profileKey: Long = 0) {

    // Set once on the client rather than at each call: a request that forgot
    // the header would act for the manager, and write to the manager's lists.
    private val client: HttpClient get() = httpClient

    // Internal so the event stream, in its own file, sends the profile header too.
    internal val httpClient: HttpClient =
        if (profileKey == 0L) base else base.config { defaultRequest { header(PROFILE_HEADER, profileKey.toString()) } }

    /** The same server, as another profile. A queued event is sent as whoever recorded it. */
    fun forProfile(key: Long): SoshuhenApi = if (key == profileKey) this else SoshuhenApi(baseUrl, base, key)

    suspend fun profilesJson(): String = checked(client.get("$baseUrl/api/profiles")).bodyAsText()

    suspend fun profiles(): List<Profile> = SoshuhenJson.decodeFromString(profilesJson())

    /** Whether [pin] opens the profile. The server checks it; nothing here stores it. */
    suspend fun unlock(profileId: Long, pin: String): Boolean =
        checked(
            client.post("$baseUrl/api/profiles/$profileId/unlock") {
                contentType(ContentType.Application.Json)
                setBody(UnlockBody(pin))
            },
        ).body<UnlockAnswer>().ok

    suspend fun identity(): Identity = checked(client.get("$baseUrl/api/identity")).body()

    // The raw bodies exist so a snapshot stores exactly what the server said;
    // the typed calls decode the same text.
    suspend fun seriesJson(): String = checked(client.get("$baseUrl/api/series")).bodyAsText()

    suspend fun series(): List<Series> = SoshuhenJson.decodeFromString(seriesJson())

    suspend fun seriesDetailJson(id: Long): String =
        checked(client.get("$baseUrl/api/series/$id")).bodyAsText()

    suspend fun seriesDetail(id: Long): SeriesDetail = SoshuhenJson.decodeFromString(seriesDetailJson(id))

    /**
     * Ask the server to download the chapters between [from] and [to], both
     * inclusive; null on either side is no bound. Returns how many were queued.
     * The server does the fetching: the app only ever asks.
     */
    suspend fun requestDownload(seriesId: Long, from: Double? = null, to: Double? = null): Int =
        checked(
            client.post("$baseUrl/api/series/$seriesId/download") {
                contentType(ContentType.Application.Json)
                setBody(DownloadBody(from, to))
            },
        ).body<QueuedCount>().queued

    /** One novel volume. The server answers 409 for a volume already queued or downloaded. */
    suspend fun requestVolumeDownload(volumeId: Long): Boolean =
        checked(client.post("$baseUrl/api/volumes/$volumeId/download")).body<QueuedFlag>().queued

    /** Turning it on also queues everything missing; returns how many. */
    suspend fun setAutoDownload(seriesId: Long, enabled: Boolean): Int =
        checked(
            client.post("$baseUrl/api/series/$seriesId/auto-download") {
                contentType(ContentType.Application.Json)
                setBody(AutoDownloadBody(enabled))
            },
        ).body<QueuedCount>().queued

    suspend fun resume(seriesId: Long): Resume? {
        val response = client.get("$baseUrl/api/reader/series/$seriesId/resume")
        if (response.status == HttpStatusCode.NotFound) return null
        return checked(response).body()
    }

    // Never cover_url: that is the list provider's CDN, and the phone talks to
    // nothing outside the home network.
    fun coverUrl(seriesId: Long): String = "$baseUrl/api/series/$seriesId/cover"

    // read_at is UTC ISO-8601 so a replay from the train keeps when the reading happened.
    suspend fun putPosition(seriesId: Long, chapterId: Long, page: Int, readAt: Instant) {
        checked(
            client.put("$baseUrl/api/reader/series/$seriesId/position") {
                contentType(ContentType.Application.Json)
                setBody(PositionBody(chapterId, page, readAt.toString()))
            },
        )
    }

    suspend fun complete(chapterId: Long, readAt: Instant) {
        checked(
            client.post("$baseUrl/api/reader/chapters/$chapterId/complete") {
                contentType(ContentType.Application.Json)
                setBody(CompleteBody(readAt.toString()))
            },
        )
    }

    // Finishing a light novel volume; the server marks it read in Komga and
    // the lists follow from there.
    suspend fun completeVolume(volumeId: Long, readAt: Instant) {
        checked(
            client.post("$baseUrl/api/reader/volumes/$volumeId/complete") {
                contentType(ContentType.Application.Json)
                setBody(CompleteBody(readAt.toString()))
            },
        )
    }

    // Only queues: the server re-checks every file against its ETag before deleting it.
    suspend fun offload(request: OffloadRequest): OffloadResult =
        checked(
            client.post("$baseUrl/api/offload") {
                contentType(ContentType.Application.Json)
                setBody(request)
            },
        ).body()

    suspend fun prefs(seriesId: Long): ReaderPrefs =
        checked(client.get("$baseUrl/api/reader/series/$seriesId/prefs")).body()

    suspend fun putPrefs(seriesId: Long, prefs: ReaderPrefs) {
        checked(
            client.put("$baseUrl/api/reader/series/$seriesId/prefs") {
                contentType(ContentType.Application.Json)
                setBody(PrefsBody(prefs.mode, prefs.scale, prefs.background))
            },
        )
    }

    // For a chapter the server has not downloaded, the manifest is the server
    // listing its pages from the source.
    suspend fun manifest(chapterId: Long): Manifest =
        checked(
            client.get("$baseUrl/api/reader/chapters/$chapterId") {
                timeout { requestTimeoutMillis = SOURCE_WAIT_MILLIS }
            },
        ).body()

    fun pageUrl(chapterId: Long, index: Int): String = "$baseUrl/api/reader/chapters/$chapterId/pages/$index"

    // prepareGet(...).execute streams: a chapter is tens of megabytes and the
    // phone must not hold one in memory. That is why the channel is only valid
    // inside [read].
    // [ifRange] is the ETag the bytes before [from] came from: when the archive
    // has been rebuilt since, the server sends it whole instead of a tail that
    // belongs to another file, and [ArchiveDownload.restarted] says so.
    suspend fun <T> archive(
        chapterId: Long,
        from: Long,
        ifRange: String? = null,
        read: suspend (ArchiveDownload) -> T,
    ): T = download("$baseUrl/api/chapters/$chapterId/archive", from, ifRange, read)

    /** A light novel volume's EPUB, resumed exactly as a chapter's archive is. */
    suspend fun <T> volumeArchive(
        volumeId: Long,
        from: Long,
        ifRange: String? = null,
        read: suspend (ArchiveDownload) -> T,
    ): T = download("$baseUrl/api/volumes/$volumeId/archive", from, ifRange, read)

    private suspend fun <T> download(
        url: String,
        from: Long,
        ifRange: String?,
        read: suspend (ArchiveDownload) -> T,
    ): T =
        client.prepareGet(url) {
            if (from > 0) {
                header(HttpHeaders.Range, "bytes=$from-")
                ifRange?.let { header(HttpHeaders.IfRange, it) }
            }
            // The default 15 s request timeout covers the whole body and would
            // cut off any copy over weak Wi-Fi; a stalled socket is what to detect.
            timeout {
                requestTimeoutMillis = HttpTimeoutConfig.INFINITE_TIMEOUT_MS
                socketTimeoutMillis = 30_000
            }
        }.execute { response ->
            checked(response)
            val total = response.headers[HttpHeaders.ContentRange]?.substringAfter('/')?.toLongOrNull()
                ?: response.headers[HttpHeaders.ContentLength]?.toLongOrNull()
            read(
                ArchiveDownload(
                    body = response.bodyAsChannel(),
                    etag = response.headers[HttpHeaders.ETag],
                    total = total,
                    restarted = from > 0 && response.status == HttpStatusCode.OK,
                ),
            )
        }

    private fun checked(response: HttpResponse): HttpResponse {
        if (!response.status.isSuccess()) throw ApiException(response.status.value)
        return response
    }
}
