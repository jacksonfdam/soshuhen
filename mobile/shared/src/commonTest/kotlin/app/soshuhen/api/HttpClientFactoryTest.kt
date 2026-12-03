package app.soshuhen.api

import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.client.plugins.HttpTimeoutCapability
import io.ktor.client.request.HttpRequestData
import io.ktor.client.request.get
import io.ktor.http.HttpStatusCode
import kotlinx.coroutines.test.runTest
import kotlin.test.Test
import kotlin.test.assertEquals

class HttpClientFactoryTest {
    @Test fun readerPagesWaitForTheSource() = runTest {
        val requests = mutableListOf<HttpRequestData>()
        val base = soshuhenHttpClient(MockEngine { request -> requests += request; respond("", HttpStatusCode.OK) })
        base.waitingForTheSource().get("http://10.0.0.5:8080/api/reader/chapters/12/pages/0")
        assertEquals(SOURCE_WAIT_MILLIS, requests.single().getCapabilityOrNull(HttpTimeoutCapability)?.requestTimeoutMillis)
        // The base client is untouched: every other call keeps its short timeout.
        base.get("http://10.0.0.5:8080/api/series")
        assertEquals(15_000L, requests.last().getCapabilityOrNull(HttpTimeoutCapability)?.requestTimeoutMillis)
    }

    @Test fun apiCallsWaitLongerToConnectThanTheHomeProbe() = runTest {
        val requests = mutableListOf<HttpRequestData>()
        val base = soshuhenHttpClient(MockEngine { request -> requests += request; respond("", HttpStatusCode.OK) })
        base.get("http://10.0.0.5:8080/api/series")
        assertEquals(API_CONNECT_MILLIS, requests.last().getCapabilityOrNull(HttpTimeoutCapability)?.connectTimeoutMillis)
        base.quickToConnect().get("http://10.0.0.5:8080/api/identity")
        assertEquals(PROBE_CONNECT_MILLIS, requests.last().getCapabilityOrNull(HttpTimeoutCapability)?.connectTimeoutMillis)
        // The quick client changes only how long it waits to connect.
        assertEquals(15_000L, requests.last().getCapabilityOrNull(HttpTimeoutCapability)?.requestTimeoutMillis)
    }

}
