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

/**
 * How long an API call waits for its connection to open. Three seconds looked
 * like plenty on a LAN, but on a 2.4 GHz tablet in power save one lost SYN is
 * retried after about three seconds: every sync stopped on its first request
 * with "Lost the server while copying" before it had copied anything.
 */
const val API_CONNECT_MILLIS = 10_000L

/**
 * How long the home check waits for the saved address. Away from home it does
 * not exist and nothing refuses the connection, so this is how long every
 * screen waits to learn it is not at home; a miss falls back to the scan.
 */
const val PROBE_CONNECT_MILLIS = 3_000L

fun soshuhenHttpClient(engine: HttpClientEngine? = null): HttpClient {
    val configure: io.ktor.client.HttpClientConfig<*>.() -> Unit = {
        install(ContentNegotiation) { json(SoshuhenJson) }
        install(HttpTimeout) {
            connectTimeoutMillis = API_CONNECT_MILLIS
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

private val QuickToConnect = createClientPlugin("QuickToConnect") {
    onRequest { request, _ -> request.timeout { connectTimeoutMillis = PROBE_CONNECT_MILLIS } }
}

/** The same client and engine, for the home check that must give up quickly. */
fun HttpClient.quickToConnect(): HttpClient = config { install(QuickToConnect) }

/** The same client and engine, for requests that may wait on the source. */
fun HttpClient.waitingForTheSource(): HttpClient = config { install(WaitForTheSource) }
