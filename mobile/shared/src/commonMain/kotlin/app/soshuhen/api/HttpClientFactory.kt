package app.soshuhen.api

import io.ktor.client.HttpClient
import io.ktor.client.engine.HttpClientEngine
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.api.createClientPlugin
import io.ktor.client.plugins.timeout
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.serialization.kotlinx.json.json
import kotlinx.serialization.json.Json

val SoshuhenJson = Json {
    ignoreUnknownKeys = true
    // A null where the model has a default (downloaded, progress) takes the
    // default instead of failing the whole library.
    coerceInputValues = true
    explicitNulls = false
}

fun soshuhenHttpClient(engine: HttpClientEngine? = null): HttpClient {
    val configure: io.ktor.client.HttpClientConfig<*>.() -> Unit = {
        install(ContentNegotiation) { json(SoshuhenJson) }
        install(HttpTimeout) {
            // The server is on the same LAN: a connection that has not opened
            // in three seconds is not going to.
            connectTimeoutMillis = 3_000
            requestTimeoutMillis = 15_000
        }
        expectSuccess = false
        // The API never redirects. Something else on the LAN answering a scan
        // probe (a router, a captive portal) would, and following it would
        // send the phone to a host off the home network.
        followRedirects = false
    }
    return if (engine != null) HttpClient(engine, configure) else HttpClient(configure)
}

/**
 * How long a request that makes the server go to the source may take. The
 * server reads one page at a time per source, and a site behind FlareSolverr
 * takes up to 60 s to answer: a page queued behind two others outlasts the
 * 15 s every other call gets, and would show as failed while only waiting.
 */
const val SOURCE_WAIT_MILLIS = 75_000L

private val WaitForTheSource = createClientPlugin("WaitForTheSource") {
    onRequest { request, _ -> request.timeout { requestTimeoutMillis = SOURCE_WAIT_MILLIS } }
}

/** The same client and engine, for requests that may wait on the source. */
fun HttpClient.waitingForTheSource(): HttpClient = config { install(WaitForTheSource) }
