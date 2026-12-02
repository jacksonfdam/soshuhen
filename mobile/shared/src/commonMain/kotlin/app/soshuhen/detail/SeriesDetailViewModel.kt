package app.soshuhen.detail

import app.soshuhen.core.ChapterRow
import app.soshuhen.core.chapterRows
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.soshuhen.api.Resume
import app.soshuhen.api.Series
import app.soshuhen.api.SeriesDetail
import app.soshuhen.api.SeriesMetadata
import app.soshuhen.api.SoshuhenApi
import app.soshuhen.api.SoshuhenJson
import app.soshuhen.core.DeviceChapter
import app.soshuhen.core.DeviceLibrary
import app.soshuhen.core.DeviceVolume
import app.soshuhen.core.volumesRead
import app.soshuhen.core.FolderUnavailable
import app.soshuhen.core.LocalStore
import app.soshuhen.ui.FAILED_FIRST
import app.soshuhen.core.Sync
import app.soshuhen.core.SyncFlow
import app.soshuhen.core.Availability
import app.soshuhen.ui.LoadState
import app.soshuhen.ui.OFFLINE
import app.soshuhen.ui.keep
import app.soshuhen.ui.UNREACHABLE
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlin.math.floor
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.filterNotNull
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import app.soshuhen.api.jobEvents
import app.soshuhen.api.ApiException
import app.soshuhen.api.JobEvent
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlin.time.Duration.Companion.seconds
import app.soshuhen.core.ImportReport
import app.soshuhen.core.SyncProgress

data class DetailUi(
    val series: Series,
    val rows: List<ChapterRow>,
    val continueWith: ChapterRow?,
    // The server's resume page when Continue is that chapter; null leaves the
    // reader to find the chapter's own saved place.
    val continuePage: Int?,
    val marked: Boolean,
    val deviceChapters: Int,
    val readOnDevice: Int,
    // Read straight through from the server for the header and progress card.
    val metadata: SeriesMetadata = SeriesMetadata(),
    val minutesPerChapter: Int? = null,
    // A novel's volumes and web chapters by edition; null for a comic.
    val prose: ProseRows? = null,
    val continueVolume: VolumeRow? = null,
)

/** What the server said, before the device's own state is laid over it. */
private class Remote(val detail: SeriesDetail, val resume: Resume?, val volumeProgress: Int?)

const val VOLUME_UNNAMED = "The server does not name its volumes yet. Update Soshuhen on the server to read them here."

/**
 * Downloads asked for from this screen: what was asked, the copy running for
 * them (null when none), and [busy] while a request is on its way.
 */
data class DownloadUi(
    val requested: Requested = Requested(),
    val copying: SyncProgress? = null,
    val busy: Boolean = false,
)

private const val ASK_FAILED = "Couldn't ask the server to download"

// The server returns rows a crashed batch left downloading within a minute,
// and says nothing when it does: one look after that settles the row.
private val STUCK_CHECK = 90.seconds

// What turning auto-download on queues on the server; nothing else is waited for.
private val AUTO_QUEUES = setOf("known", "streaming")

/** A delete that would lose the only copy, waiting for the user to say so. */
sealed interface OnlyCopy {
    data class Chapter(val id: Long) : OnlyCopy
    data class Volume(val id: Long) : OnlyCopy
    data object Read : OnlyCopy
}

/** The unmark question: how many files are on the device, and how many of them the server no longer holds. */
data class UnmarkPrompt(val count: Int, val onlyCopies: Int)

const val FOLDER_GONE = "The chapters folder is not available. Pick it again in Settings."

class SeriesDetailViewModel(
    private val seriesId: Long,
    private val api: StateFlow<SoshuhenApi?>,
    private val atHome: StateFlow<Boolean>,
    private val local: LocalStore,
    private val library: DeviceLibrary,
    sync: Sync? = null,
    // Copies one series from the server, without the offload question a Sync
    // ends with: that question after every finished download would be noise.
    private val copy: (suspend (seriesId: Long, onStep: (SyncProgress) -> Unit) -> ImportReport)? = null,
) : ViewModel() {
    /** This series' own sync: copy what is missing, then ask about the server's copies. */
    val sync: SyncFlow? = sync?.let { s ->
        SyncFlow(
            run = { progress -> s.run(setOf(seriesId), progress) },
            offload = { report -> s.offload(report).also { refresh() } },
            scope = viewModelScope,
            canOffload = s.canOffload,
        )
    }

    private val remote = MutableStateFlow<LoadState<Remote>>(LoadState.Loading)

    // Marking and the device's files change under a loaded screen, so they are
    // laid over what the server said instead of being baked into it.
    val state: StateFlow<LoadState<DetailUi>> = combine(
        remote, local.isMarked(seriesId), local.deviceChapters(seriesId), local.deviceVolumes(seriesId),
    ) { loaded, marked, onDevice, volumes ->
        when (loaded) {
            LoadState.Loading -> LoadState.Loading
            is LoadState.Failed -> loaded
            is LoadState.Loaded -> LoadState.Loaded(ui(loaded.data, marked, onDevice, volumes), loaded.refreshFailed)
        }
    }.stateIn(viewModelScope, SharingStarted.Eagerly, LoadState.Loading)

    private val chosenEdition = MutableStateFlow<String?>(null)

    /** Which of a novel's editions the list shows: the user's pick, else the default for the series. */
    val edition: StateFlow<String> = combine(chosenEdition, state) { chosen, loaded ->
        chosen ?: (loaded as? LoadState.Loaded)?.data?.prose?.let(::defaultEdition) ?: LIGHT
    }.stateIn(viewModelScope, SharingStarted.Eagerly, LIGHT)

    fun setEdition(edition: String) { chosenEdition.value = edition }

    private val _unmarkPrompt = MutableStateFlow<UnmarkPrompt?>(null)

    /** What is on the device while the unmark question is open, null otherwise. */
    val unmarkPrompt: StateFlow<UnmarkPrompt?> = _unmarkPrompt

    private val _onlyCopy = MutableStateFlow<OnlyCopy?>(null)

    /** A delete of a file the server no longer holds, waiting to be confirmed. */
    val onlyCopy: StateFlow<OnlyCopy?> = _onlyCopy

    private val _notice = MutableStateFlow<String?>(null)
    val notice: StateFlow<String?> = _notice

    private var loading: Job? = null
    private var lastDetail: SeriesDetail? = null

    private val _downloads = MutableStateFlow(DownloadUi())
    val downloads: StateFlow<DownloadUi> = _downloads

    // The stream only reads and signals; the worker reloads and copies, one at a
    // time. A collector busy copying stops reading, and the server drops a
    // subscriber whose queue fills, without closing the stream.
    private var listening: Job? = null
    private var working: Job? = null
    private var signals = Channel<Unit>(Channel.CONFLATED)
    private var gaveUp = false
    private var stuckCheck: Job? = null
    private var stuckChecked = false

    internal val isListening: Boolean get() = listening?.isActive == true || working?.isActive == true

    private fun ui(remote: Remote, marked: Boolean, onDevice: List<DeviceChapter>, volumes: List<DeviceVolume>): DetailUi {
        val ids = onDevice.map { it.chapterId }.toSet()
        val series = remote.detail.series
        val next = continueChapter(remote.detail, remote.resume, ids)
        val prose = if (series.kind == "prose") {
            proseRows(remote.detail, ids, volumes.map { it.volumeId }.toSet(), remote.volumeProgress)
        } else {
            null
        }
        val volumesRead = volumesRead(remote.detail, remote.volumeProgress)
        return DetailUi(
            series, chapterRows(remote.detail, ids), next,
            remote.resume?.takeIf { it.chapterId == next?.id }?.page,
            marked,
            onDevice.size + volumes.size,
            onDevice.count { floor(it.number) <= series.progress } + volumes.count { floor(it.number) <= volumesRead },
            remote.detail.metadata, remote.detail.readingMinutesPerChapter,
            prose, prose?.let(::continueVolume),
        )
    }

    /** The switch. Turning it off with chapters on the device asks first. */
    fun setMarked(on: Boolean) {
        val series = (state.value as? LoadState.Loaded)?.data?.series ?: return
        viewModelScope.launch {
            if (on) {
                library.mark(series)
                return@launch
            }
            val ui = (state.value as? LoadState.Loaded)?.data
            val count = ui?.deviceChapters ?: 0
            if (count > 0) {
                _unmarkPrompt.value = UnmarkPrompt(count, ui?.let(::onlyCopiesOnDevice) ?: 0)
            } else {
                library.unmark(seriesId, deleteFiles = false)
            }
        }
    }

    fun unmark(deleteFiles: Boolean) {
        _unmarkPrompt.value = null
        attempt { library.unmark(seriesId, deleteFiles) }
    }

    fun dismissUnmark() { _unmarkPrompt.value = null }

    private fun loaded(): DetailUi? = (state.value as? LoadState.Loaded)?.data

    private fun chapterRowsOnDevice(ui: DetailUi): List<ChapterRow> =
        (ui.rows + ui.prose?.web?.flatMap { it.rows }.orEmpty()).filter { it.availability == Availability.OnDevice }

    private fun volumeRowsOnDevice(ui: DetailUi): List<VolumeRow> =
        ui.prose?.light.orEmpty().filter { it.availability == Availability.OnDevice }

    private fun onlyCopiesOnDevice(ui: DetailUi): Int =
        chapterRowsOnDevice(ui).distinctBy { it.id }.count { it.onlyCopy } + volumeRowsOnDevice(ui).count { it.onlyCopy }

    fun deleteChapter(chapterId: Long) {
        val ui = loaded()
        if (ui != null && chapterRowsOnDevice(ui).any { it.id == chapterId && it.onlyCopy }) {
            _onlyCopy.value = OnlyCopy.Chapter(chapterId)
            return
        }
        attempt { library.deleteChapter(chapterId) }
    }

    fun deleteVolume(volumeId: Long) {
        val ui = loaded()
        if (ui != null && volumeRowsOnDevice(ui).any { it.id == volumeId && it.onlyCopy }) {
            _onlyCopy.value = OnlyCopy.Volume(volumeId)
            return
        }
        attempt { library.deleteVolume(volumeId) }
    }

    fun deleteRead() {
        val detail = lastDetail ?: return
        val ui = loaded()
        if (ui != null && (chapterRowsOnDevice(ui).any { it.read && it.onlyCopy } || volumeRowsOnDevice(ui).any { it.read && it.onlyCopy })) {
            _onlyCopy.value = OnlyCopy.Read
            return
        }
        attempt { library.deleteRead(detail) }
    }

    fun confirmOnlyCopy() {
        val pending = _onlyCopy.value ?: return
        _onlyCopy.value = null
        when (pending) {
            is OnlyCopy.Chapter -> attempt { library.deleteChapter(pending.id) }
            is OnlyCopy.Volume -> attempt { library.deleteVolume(pending.id) }
            OnlyCopy.Read -> lastDetail?.let { detail -> attempt { library.deleteRead(detail) } }
        }
    }

    fun dismissOnlyCopy() { _onlyCopy.value = null }

    fun dismissNotice() { _notice.value = null }

    /** A volume the server listed without an id: nothing can fetch it, so say why instead of doing nothing. */
    fun cannotOpen(row: VolumeRow) {
        if (row.id == null) _notice.value = VOLUME_UNNAMED
    }

    private fun attempt(action: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                action()
            } catch (e: CancellationException) {
                throw e
            } catch (_: FolderUnavailable) {
                _notice.value = FOLDER_GONE
            }
        }
    }

    init {
        // Every address the session settles on, not only the first: when the
        // server turns up somewhere new, the screen follows it without a tap.
        viewModelScope.launch {
            api.filterNotNull().distinctUntilChanged().collect { load(it) }
        }
    }

    fun refresh() {
        api.value?.let { load(it) }
    }

    private fun load(client: SoshuhenApi) {
        // One request at a time, so a slow old answer cannot land on a new one.
        loading?.cancel()
        loading = viewModelScope.launch { reload(client) }
    }

    /** Waits for the reload, for callers that act on what it says; any `load` in flight is dropped. */
    private suspend fun reloadNow(client: SoshuhenApi): SeriesDetail? {
        loading?.cancel()
        return reload(client)
    }

    /** The detail the server gave, or null when it could not be reached. */
    private suspend fun reload(client: SoshuhenApi): SeriesDetail? {
        val previous = remote.value
        var fresh: SeriesDetail? = null
        remote.value = try {
            val json = client.seriesDetailJson(seriesId)
            val detail = SoshuhenJson.decodeFromString<SeriesDetail>(json)
            keep { local.saveDetail(seriesId, json) }
            lastDetail = detail
            fresh = detail
            LoadState.Loaded(Remote(detail, local.queuedPosition(seriesId) ?: serverResume(client), local.volumeProgress(seriesId)))
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            if (previous is LoadState.Loaded) previous.copy(refreshFailed = refreshFailure())
            else local.detailSnapshot(seriesId)?.let {
                lastDetail = it
                LoadState.Loaded(Remote(it, local.resume(seriesId), local.volumeProgress(seriesId)), refreshFailed = OFFLINE)
            }
                ?: LoadState.Failed(FAILED_FIRST)
        }
        return fresh
    }

    fun requestChapter(row: ChapterRow) {
        request(chapters = setOf(row.id)) { it.requestDownload(seriesId, row.number, row.number) }
    }

    fun requestVolume(row: VolumeRow) {
        val id = row.id ?: return
        request(volumes = setOf(id)) { askVolume(it, id) }
    }

    /** Everything the server is missing: the chapters in one request, each volume in its own. */
    fun requestMissing() {
        val ui = loaded() ?: return
        val chapters = ui.rows.filter(::canRequest).map { it.id }.toSet()
        val volumes = ui.prose?.light.orEmpty().filter(::canRequest).mapNotNull { it.id }.toSet()
        request(chapters = chapters, volumes = volumes) { client ->
            if (chapters.isNotEmpty()) client.requestDownload(seriesId)
            volumes.forEach { askVolume(client, it) }
        }
    }

    // A 409 is a volume someone else queued since this screen loaded: already
    // on its way, so not a reason to fail the rest of the request.
    private suspend fun askVolume(client: SoshuhenApi, volumeId: Long) {
        try {
            client.requestVolumeDownload(volumeId)
        } catch (e: ApiException) {
            if (e.status != 409) throw e
        }
    }

    /** On queues what is missing and so waits for it like a download; off only stops future ones. */
    fun setAutoDownload(on: Boolean) {
        if (on) {
            val ui = loaded() ?: return
            val queues = ui.rows.filter { canRequest(it) && it.state in AUTO_QUEUES }.map { it.id }.toSet()
            request(chapters = queues) { it.setAutoDownload(seriesId, true) }
            return
        }
        val client = api.value?.takeIf { atHome.value } ?: return
        viewModelScope.launch {
            try {
                client.setAutoDownload(seriesId, false)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _notice.value = "Couldn't change auto-download: ${e.message}"
            }
            reloadNow(client)
        }
    }

    private fun request(
        chapters: Set<Long> = emptySet(),
        volumes: Set<Long> = emptySet(),
        call: suspend (SoshuhenApi) -> Unit,
    ) {
        val client = api.value?.takeIf { atHome.value } ?: return
        val series = loaded()?.series ?: return
        if (_downloads.value.busy) return
        _downloads.update { it.copy(busy = true) }
        viewModelScope.launch {
            try {
                // Marked first: what the server fetches for a tablet request is
                // meant to reach the tablet, and only marked series are copied.
                if (!local.isMarked(seriesId).first()) library.mark(series)
                call(client)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _notice.value = "$ASK_FAILED: ${e.message}"
                return@launch
            } finally {
                _downloads.update { it.copy(busy = false) }
            }
            // A fresh request is judged by its own job, not by the last one's outcome.
            _downloads.update {
                it.copy(requested = it.requested.copy(
                    chapters = it.requested.chapters + chapters,
                    volumes = it.requested.volumes + volumes,
                    // Asked again: what this job does is its answer now.
                    failedChapters = it.requested.failedChapters - chapters,
                    failedVolumes = it.requested.failedVolumes - volumes,
                    lastEvent = null,
                    message = null,
                ))
            }
            watch(client)
        }
    }

    private fun states(detail: SeriesDetail): List<String?> =
        detail.chapters.map { it.state } + detail.volumes.map { it.state }

    /** Connects the stream if it is not, and has the worker look at the series now. */
    private fun watch(client: SoshuhenApi) {
        if (working?.isActive != true) {
            val wake = Channel<Unit>(Channel.CONFLATED)
            signals = wake
            gaveUp = false
            working = viewModelScope.launch {
                for (signal in wake) if (!step(client)) break
                listening?.cancel()
                stuckCheck?.cancel()
            }
            listening = viewModelScope.launch { stream(client, wake) }
        }
        signals.trySend(Unit)
    }

    private suspend fun stream(client: SoshuhenApi, wake: Channel<Unit>) {
        // One reconnect: a stream that drops twice is a server or Wi-Fi gone,
        // and the hourly background sync copies whatever lands meanwhile.
        repeat(2) {
            try {
                client.jobEvents().collect { event -> signal(event, wake) }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Ended or failed; try again, or give up below.
            }
        }
        gaveUp = true
        wake.trySend(Unit)
    }

    private fun signal(event: JobEvent, wake: Channel<Unit>) {
        when {
            // Connected, or connected again: whatever ended in the gap is only
            // visible on a reload.
            event.event == "hello" -> wake.trySend(Unit)
            concerns(event, seriesId) -> {
                stuckChecked = false
                _downloads.update { it.copy(requested = it.requested.copy(lastEvent = event.event, message = event.message)) }
                wake.trySend(Unit)
            }
        }
    }

    /** One look at the series: reload, copy what landed. False when there is nothing left to wait for. */
    private suspend fun step(client: SoshuhenApi): Boolean {
        // Read before the reload: a stream that gives up meanwhile has sent a
        // signal of its own, so its last look still happens.
        val last = gaveUp
        val detail = reloadNow(client)
        if (detail != null) {
            val (chapters, volumes) = rowsOf(detail)
            _downloads.update { it.copy(requested = remember(it.requested, chapters, volumes)) }
            copyIfMissing(detail)
        }
        // So a row is not left saying Downloading for a stream that is gone.
        if (last) return false
        if (detail == null) return true
        val requested = _downloads.value.requested
        if (!keepListening(states(detail), requested)) return false
        checkIfStuck(detail, requested)
        return true
    }

    private fun checkIfStuck(detail: SeriesDetail, requested: Requested) {
        val ended = requested.lastEvent == "job.done" || requested.lastEvent == "job.failed"
        val inFlight = setOf("queued", "downloading")
        val stuck = detail.chapters.any { it.id in requested.chapters && it.state in inFlight } ||
            detail.volumes.any { it.id in requested.volumes && it.state in inFlight }
        if (!ended || !stuck || stuckChecked) return
        stuckChecked = true
        val wake = signals
        stuckCheck = viewModelScope.launch {
            delay(STUCK_CHECK)
            wake.trySend(Unit)
        }
    }

    /** The rows as the screen lays them out, with what this device holds. */
    private suspend fun rowsOf(detail: SeriesDetail): Pair<List<ChapterRow>, List<VolumeRow>> {
        val chapterIds = local.deviceChapters(seriesId).first().map { it.chapterId }.toSet()
        val volumeIds = local.deviceVolumes(seriesId).first().map { it.volumeId }.toSet()
        val volumes = if (detail.series.kind == "prose") proseRows(detail, chapterIds, volumeIds, null).light else emptyList()
        return chapterRows(detail, chapterIds) to volumes
    }

    private suspend fun copyIfMissing(detail: SeriesDetail) {
        val run = copy ?: return
        if (_downloads.value.copying != null) return
        val (chapters, volumes) = rowsOf(detail)
        if (!missingOnDevice(chapters, volumes)) return
        _downloads.update { it.copy(copying = SyncProgress.Starting) }
        try {
            run(seriesId) { step -> _downloads.update { it.copy(copying = step) } }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // The importer records its own problems; the background sync tries again.
        } finally {
            _downloads.update { it.copy(copying = null) }
        }
    }

    // Only where to continue: a resume the server failed to give must not throw
    // away a detail that loaded, so the device's last known place stands in.
    private suspend fun serverResume(client: SoshuhenApi): Resume? = try {
        client.resume(seriesId).also { keep { local.saveResume(seriesId, it) } }
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        local.resume(seriesId)
    }

    // Away from home the server is not down, it is simply not there: the same
    // words as a cold start offline, not a second wording for one situation.
    private fun refreshFailure() = if (atHome.value) UNREACHABLE else OFFLINE
}
