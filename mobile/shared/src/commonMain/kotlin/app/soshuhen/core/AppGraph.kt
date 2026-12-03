package app.soshuhen.core

import app.soshuhen.api.quickToConnect
import app.soshuhen.server.ServerLocator
import app.soshuhen.server.ServerScanner
import app.soshuhen.server.identityProbe
import io.ktor.client.HttpClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.stateIn
import okio.Path
import kotlin.time.Clock

/**
 * Every long-lived object the screens share, built once by the platform.
 * A dozen objects do not need a dependency injection framework.
 */
class AppGraph(
    servers: ServerStore,
    val network: NetworkInfo,
    val client: HttpClient,
    scope: CoroutineScope,
    val local: LocalStore,
    val folder: ChapterFolder,
    // The platform's cache directory, which common code cannot name itself.
    val cacheDir: Path,
    archiveCheck: ArchiveCheck,
    // The same object as archiveCheck on Android, so the import check and the
    // reader share one extraction cache and one lock on it.
    val pages: PageExtractor,
    epubCheck: EpubCheck,
    // The same object as epubCheck on Android, beside pages for the same reason.
    val books: BookExtractor,
) {
    val store: ServerStore = InstanceGuard(servers, local)
    val probe = identityProbe(client.quickToConnect())
    val scanner = ServerScanner(probe)
    val library = DeviceLibrary(local, folder)
    val session = Session(store, ServerLocator(probe, scanner), network, client, scope)

    init {
        // The device's per-person data follows whichever profile the session is on.
        local.currentProfile = { session.profileKey.value }
    }
    val outbox = Outbox(local) { Clock.System.now() }
    val importer = ImportRunner(session, local, folder, outbox, archiveCheck, epubCheck) { Clock.System.now() }
    val sync = Sync(
        importRun = { scope, step -> importer.run(only = scope, onStep = step) },
        store = local,
        folder = folder,
        atHome = { session.atHome.value },
        // The server's copies are every profile's files; only the manager is asked.
        canOffload = { session.profileKey.value == 0L },
        offload = { request ->
            val api = session.api.value ?: throw IllegalStateException("no server configured")
            api.offload(request)
        },
    )

    // Read on every key press by the activity, which cannot wait for DataStore.
    val volumeKeys: StateFlow<Boolean> = store.volumeKeys.stateIn(scope, SharingStarted.Eagerly, true)
    val volumeInvert: StateFlow<Boolean> = store.volumeInvert.stateIn(scope, SharingStarted.Eagerly, false)

    init {
        // A device set up before the guard existed has a server but no record
        // of it; recorded now, so the first switch away is noticed.
        scope.launch { store.saved.first()?.let { local.belongTo(it.instanceId) } }
    }
}
