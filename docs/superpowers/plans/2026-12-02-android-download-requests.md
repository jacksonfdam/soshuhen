# Android Download Requests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From a series' screen in the Android app, ask the Soshuhen server to download chapters or volumes, toggle auto-download, and copy what the server finishes to the device right away.

**Architecture:** The app calls three existing server endpoints, listens to the server's existing `/api/events` stream while a download it asked for is in flight, reloads the series on each download job event, and runs `ImportRunner` for that one series when the reload shows downloaded chapters missing from the device. The decisions (which rows can be asked for, what a row says, when to stop listening, when to copy) are pure functions with their own tests. One backend line makes volume download events carry their series.

**Tech Stack:** Kotlin Multiplatform, Compose Multiplatform, Ktor client 3.6.0 (MockEngine in tests), kotlinx.coroutines test; FastAPI + pytest for the one backend change.

**Spec:** `docs/superpowers/specs/2026-12-02-android-download-requests-design.md`

## Global Constraints

- The app calls only the Soshuhen server (`SoshuhenApi.baseUrl`). Nothing else.
- No range fields in the app: "this chapter" (`from_chapter == to_chapter == number`) and "everything missing" (both null) only.
- Requesting a download, or turning auto-download on, on an unmarked series marks it first (`DeviceLibrary.mark`). A failed request leaves it marked.
- The automatic copy calls `ImportRunner.run(only = setOf(seriesId), onStep = …)` directly, never `Sync`/`SyncFlow` (that flow ends with the offload question).
- No polling: the screen learns about progress only from `/api/events` (`job.done`, `job.retry`, `job.failed`).
- Download job types: `download_batch`, `download_chapter`, `volume_download`.
- Requestable server states: chapters `known`, `skipped`, `streaming`, `offloaded`; volumes `known`, `failed`, `offloaded` (what `routes_volumes.py` accepts). In flight: `queued`, `downloading`.
- Row copy, exact: `Download`, `Download new chapters`, `Auto-download new chapters`, `Queued`, `Downloading`, `Will retry`, `Couldn't download`.
- Server actions are disabled away from home, with the screen's existing not-at-home reason.
- Colours and sizes only from `ui/theme/Tokens.kt`. Comments say why, not what.
- Commits: English, one focused change each, explicit `git add` per file set, no assistant attribution.

## Review Focus

1. **Event stream cut mid-wait** (Wi-Fi drops, server restarts): rows must not stay on "Downloading" forever. Reconnect once, then a single reload, then stop. Test in Task 5.
2. **A batch that saved some chapters but not the one asked for** ends as `job.done`: that row must say "Couldn't download", not silently revert to "Download". Test in Task 4 (`noteFor`).
3. **Leaving the screen while waiting**: listening and copying must stop with the view model (`viewModelScope`), with no crash and nothing left running. Test in Task 5.
4. **`queued: 0` answers** (already queued or nothing missing): no error notice; the reload shows the truth. Test in Task 5.
5. **The 15 s request timeout on the shared client** would cut the event stream every 15 s. The stream request must disable it. Test in Task 3.

---

### Task 1: Volume download jobs carry their series

**Files:**
- Modify: `backend/app/api/routes_volumes.py` (the `download` route)
- Test: `backend/tests/test_offload_api.py`

**Interfaces:**
- Produces: a `volume_download` job row with `series_id` set, so `job.done` / `job.retry` / `job.failed` for it carry `series_id`.

- [ ] **Step 1: Write the failing test** `test_volume_download_job_names_its_series` in `test_offload_api.py`: create a prose series and an `offloaded` volume (existing `_series("prose")`, `_volume(...)` helpers), `POST /api/volumes/{id}/download`, then `select series_id from job where type = 'volume_download'` equals `series_id`.
- [ ] **Step 2: Run it and see it fail**
  Run (from `backend/`): `POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_offload_api.py::test_volume_download_job_names_its_series -q`
  Expected: FAIL, `series_id` is `None`.
- [ ] **Step 3: Implement.** Select `state, series_id` from `volume` and pass `series_id=row.series_id` to `repo.enqueue`, as `routes_series.py` does for its jobs. Add a one-line comment on why: the app's series screen listens for its own series' events.
- [ ] **Step 4: Run the file and ruff**
  Run: `POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_offload_api.py -q && .venv/bin/python -m ruff check app/ tests/`
  Expected: all pass, ruff clean.
- [ ] **Step 5: Commit** `fix(api): tie a volume download job to its series`

---

### Task 2: API calls for download requests and auto-download

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/api/SoshuhenApi.kt`
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/api/SoshuhenApiTest.kt`

**Interfaces:**
- Produces:
  - `suspend fun requestDownload(seriesId: Long, from: Double? = null, to: Double? = null): Int`: `POST /api/series/{id}/download`, JSON `{"from_chapter": from, "to_chapter": to}`, returns `queued`.
  - `suspend fun requestVolumeDownload(volumeId: Long): Boolean`: `POST /api/volumes/{id}/download`, returns `queued`. A 409 throws `ApiException(409)` via the existing `checked`.
  - `suspend fun setAutoDownload(seriesId: Long, enabled: Boolean): Int`: `POST /api/series/{id}/auto-download`, JSON `{"enabled": …}`, returns `queued`.

- [ ] **Step 1: Write the failing tests** with a `MockEngine` that records the request (pattern already in `SoshuhenApiTest`):
  - `requestDownloadSendsTheChapterAsBothEnds`: `requestDownload(7, 12.0, 12.0)` makes a POST to `http://10.0.0.5:8080/api/series/7/download` with body `{"from_chapter":12.0,"to_chapter":12.0}`; the response `{"ok":true,"queued":1}` returns `1`.
  - `requestDownloadWithoutEndsAsksForEverything`: body has both fields null or absent (the server treats both as "no bound"); returns `queued`.
  - `requestVolumeDownloadReportsQueued`: `{"queued":true}` returns `true`; a 409 response throws `ApiException` with `status == 409`.
  - `setAutoDownloadSendsEnabled`: body `{"enabled":true}` to `/api/series/7/auto-download`, `{"ok":true,"auto_download":true,"queued":3}` returns `3`.
- [ ] **Step 2: Run and see them fail**
  Run (from `mobile/`): `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest --tests 'app.soshuhen.api.SoshuhenApiTest'`
  Expected: compilation failure (functions missing).
- [ ] **Step 3: Implement** the three functions with private `@Serializable` bodies (`DownloadBody`, `AutoDownloadBody`) and answers (`QueuedCount(val queued: Int)`, `QueuedFlag(val queued: Boolean)`), next to the existing `PositionBody`.
- [ ] **Step 4: Run the tests and see them pass** (same command). Expected: PASS.
- [ ] **Step 5: Commit** `feat(mobile): API calls to request downloads and set auto-download`

---

### Task 3: The server's job event stream

**Files:**
- Create: `mobile/shared/src/commonMain/kotlin/app/soshuhen/api/JobEvents.kt`
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/api/SoshuhenApi.kt`
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/api/JobEventsTest.kt`

**Interfaces:**
- Produces:
  - `data class JobEvent(val event: String, val seriesId: Long?, val jobType: String?, val message: String?)`
  - `fun parseSse(lines: List<String>): List<JobEvent>`: pure. Frames are separated by a blank line. `event:` names the event (default `job.progress`), `data:` lines join with `\n` and decode as JSON with `series_id`, `job_type` and `message` (unknown keys ignored, via `SoshuhenJson`). `hello` and `ping` frames, and frames whose data is not JSON, are dropped.
  - `fun SoshuhenApi.jobEvents(): Flow<JobEvent>`: a cold flow that GETs `/api/events` with `Accept: text/event-stream`, **request timeout disabled** (`timeout { requestTimeoutMillis = HttpTimeoutConfig.INFINITE_TIMEOUT_MS }`), reads the body line by line (`bodyAsChannel().readUTF8Line()`), and emits each completed frame through the same frame logic as `parseSse`. It completes when the body ends and throws when the connection fails. Line-by-line reading, not the Ktor SSE plugin, so the parser is testable without a live connection.

- [ ] **Step 1: Write the failing tests**
  - `parsesDoneRetryAndFailed`: three frames for `job.done`, `job.retry` (with `"message":"timeout"`) and `job.failed`, each with `"series_id":7,"job_type":"download_batch"`, yield three `JobEvent`s with those fields.
  - `dropsHelloPingAndBrokenData`: a `hello` frame, a `ping` frame and a frame with `data: not json` yield nothing.
  - `nullSeriesStaysNull`: `"series_id":null` gives `seriesId == null`.
  - `streamRequestHasNoTimeout`: a `MockEngine` that answers `/api/events` with a `text/event-stream` body of one `job.done` frame; `api.jobEvents().toList()` returns that one event, and the recorded request has `Accept: text/event-stream`. Also assert the request's `HttpTimeoutCapability` has `requestTimeoutMillis == HttpTimeoutConfig.INFINITE_TIMEOUT_MS`.
- [ ] **Step 2: Run and see them fail**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest --tests 'app.soshuhen.api.JobEventsTest'`
  Expected: compilation failure.
- [ ] **Step 3: Implement** `JobEvents.kt` and `jobEvents()` as specified. Comment the disabled timeout with its reason: the shared client's 15 s request timeout would cut a stream that is meant to stay open.
- [ ] **Step 4: Run and see them pass** (same command). Expected: PASS.
- [ ] **Step 5: Commit** `feat(mobile): read the server's job event stream`

---

### Task 4: Download rules

**Files:**
- Create: `mobile/shared/src/commonMain/kotlin/app/soshuhen/detail/DownloadRules.kt`
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/detail/ProseRows.kt` (add `val state: String? = null` to `VolumeRow`, filled from `SeriesVolume.state` where rows are built)
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/detail/DownloadRulesTest.kt`, plus one assertion in `ProseRowsTest.kt` that the state is carried

**Interfaces:**
- Consumes: `JobEvent` (Task 3), `ChapterRow` / `Availability` (`core/ChapterRows.kt`), `VolumeRow`.
- Produces:
  - `val DOWNLOAD_JOBS: Set<String>` = `download_batch`, `download_chapter`, `volume_download`
  - `fun concerns(event: JobEvent, seriesId: Long): Boolean`: a download job type and this series.
  - `fun canRequest(row: ChapterRow): Boolean`: `availability == NotDownloaded` and state in `known`, `skipped`, `streaming`, `offloaded`.
  - `fun canRequest(row: VolumeRow): Boolean`: `id != null`, `availability == NotDownloaded`, state in `known`, `failed`, `offloaded`.
  - `enum class DownloadNote { Queued, Downloading, WillRetry, CouldNotDownload }`
  - `data class Requested(val chapters: Set<Long> = emptySet(), val volumes: Set<Long> = emptySet(), val lastEvent: String? = null, val message: String? = null)`: what this screen asked for, and the last download event seen for this series.
  - `fun noteFor(state: String?, asked: Boolean, requested: Requested): DownloadNote?`:
    - `queued` gives `Queued`; `downloading` gives `Downloading` (whether asked here or not);
    - asked, and `requested.lastEvent == "job.retry"`, with state `known`, `failed` or `skipped`, gives `WillRetry`;
    - asked, and `lastEvent` is `job.done` or `job.failed`, with state `known`, `failed` or `skipped`, gives `CouldNotDownload`;
    - otherwise `null`.
  - `fun keepListening(states: List<String?>, requested: Requested): Boolean`: any state `queued`/`downloading`, or `requested.lastEvent == "job.retry"`.
  - `fun missingOnDevice(rows: List<ChapterRow>, volumes: List<VolumeRow>): Boolean`: any row with `availability == OnServer`.

- [ ] **Step 1: Write the failing tests**, one per rule above, including:
  - `doneButStillKnownIsCouldNotDownload`: `noteFor("known", asked = true, Requested(lastEvent = "job.done"))` gives `CouldNotDownload`. This is Review Focus 2.
  - `notAskedHereStaysQuiet`: the same with `asked = false` gives `null`.
  - `retryKeepsListeningWithNothingInFlight`: `keepListening(listOf("known"), Requested(lastEvent = "job.retry"))` gives `true`.
  - `downloadedRowsAreNotRequestable`, `onDeviceRowsAreNotRequestable`, `volumeWithoutIdIsNotRequestable`.
  - `concernsOnlyDownloadsOfThisSeries`: `komga_scan` for series 7 gives false; `download_batch` for series 8 gives false; `volume_download` for 7 gives true.
- [ ] **Step 2: Run and see them fail**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest --tests 'app.soshuhen.detail.DownloadRulesTest' --tests 'app.soshuhen.detail.ProseRowsTest'`
  Expected: compilation failure.
- [ ] **Step 3: Implement** `DownloadRules.kt` and the `VolumeRow.state` field.
- [ ] **Step 4: Run and see them pass** (same command). Expected: PASS.
- [ ] **Step 5: Commit** `feat(mobile): rules for asking the server to download`

---

### Task 5: The series view model asks, listens and copies

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/detail/SeriesDetailViewModel.kt`
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/MainShell.kt:312` (pass the copy function)
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/detail/SeriesDetailViewModelTest.kt`

**Interfaces:**
- Consumes: Tasks 2 to 4.
- Produces, on `SeriesDetailViewModel`:
  - New constructor parameter, last and defaulted: `copy: (suspend (seriesId: Long, onStep: (SyncProgress) -> Unit) -> ImportReport)? = null`. MainShell passes `{ id, step -> graph.importer.run(only = setOf(id), onStep = step) }`.
  - `data class DownloadUi(val requested: Requested = Requested(), val copying: SyncProgress? = null, val busy: Boolean = false)` and `val downloads: StateFlow<DownloadUi>`.
  - `fun requestChapter(row: ChapterRow)`, `fun requestVolume(row: VolumeRow)`, `fun requestMissing()`, `fun setAutoDownload(on: Boolean)`.

Behaviour (spec, "Asking" and "Waiting and copying"):
1. Each request does nothing when `!atHome.value` or `api.value == null`. Otherwise it marks the series if unmarked (`library.mark(series)`), calls the API, adds the ids to `requested` (for `requestMissing` and auto-download on, every row `canRequest` was true for), calls `refresh()` and starts listening if not already.
2. An API failure sets `_notice` to `Couldn't ask the server to download: <message>` and starts nothing. The series stays marked.
3. `setAutoDownload(false)` calls the API and refreshes; it neither marks nor listens.
4. Listening is one `viewModelScope` job collecting `api.jobEvents()`. Each event where `concerns(event, seriesId)` is true updates `requested.lastEvent`/`message`, then reloads the detail and waits for it. If `missingOnDevice` holds and no copy is running, it runs `copy(seriesId) { step -> copying = step }`, sets `copying = null`, and refreshes again. When `keepListening` is false after the reload, the job ends.
5. If the stream ends or throws: reconnect once. If that also ends or throws, refresh once and stop (Review Focus 1).

- [ ] **Step 1: Write the failing tests** with a `MockEngine` routing by path (as the existing tests do), `FakeChapterFolder`, and a recording fake `copy`:
  - `requestChapterMarksThenAsks`: unmarked series; `requestChapter(row)` makes `library.isMarked` true **before** the POST to `/download` (record order), and the body has `from_chapter == to_chapter == row.number`.
  - `doneEventReloadsAndCopiesOnce`: the events body is one `job.done` for the series; the second detail answer has the chapter `downloaded` with a `file_path`. `copy` is called exactly once with the series id, and `downloads.value.copying` is null afterwards.
  - `otherSeriesEventsAreIgnored`: a `job.done` for another series triggers no reload (count detail requests).
  - `streamDropsTwiceThenOneReloadAndStop`: the events endpoint answers 500 every time; exactly two event requests and one extra detail request; the listener is no longer active (Review Focus 1).
  - `queuedZeroIsNotAnError`: `{"ok":true,"queued":0}` leaves `notice` null (Review Focus 4).
  - `requestFailureLeavesSeriesMarkedWithNotice`: a 500 on `/download` sets the notice and the series stays marked.
  - `awayFromHomeDoesNothing`: `home.value = false`; no request is made.
  - `clearingTheViewModelStopsListening`: after `viewModelStore.clear()` (or `onCleared` through the existing test helper), no further event request is made (Review Focus 3).
- [ ] **Step 2: Run and see them fail**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest --tests 'app.soshuhen.detail.SeriesDetailViewModelTest'`
  Expected: compilation failure.
- [ ] **Step 3: Implement** as specified. `load()` today launches and returns; the listener needs to wait for the reload, so split out a `suspend fun reload(client)` that `load` launches and the listener awaits.
- [ ] **Step 4: Run the whole shared suite**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest`
  Expected: PASS, existing tests included.
- [ ] **Step 5: Commit** `feat(mobile): ask the server to download from a series and copy what arrives`

---

### Task 6: Series screen controls, and the design doc it reverses

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/detail/SeriesDetailScreen.kt` (`DeviceCard` at ~line 575, the chapter row pill at ~line 720, the volume row)
- Modify: `docs/superpowers/specs/2026-10-20-android-client-design.md` (non-goal line)
- Modify: `mobile/README.md` (first paragraph)

**Interfaces:**
- Consumes: Task 5's `downloads`, `requestChapter`, `requestVolume`, `requestMissing`, `setAutoDownload`; Task 4's `canRequest`, `noteFor`.

- [ ] **Step 1: DeviceCard.** Below "Keep on this device": a `WebToggle("Auto-download new chapters", series.autoDownload, model::setAutoDownload)`. Then `WebButton("Download new chapters", model::requestMissing, small = true, icon = WebIcon.Download)`, shown only when any row `canRequest`. While `downloads.copying != null`, show the same progress line the sync dialog uses for `SyncProgress`. Both controls get `enabled = home`, and the reason away from home, as the screen already does for other server actions. If `WebIcon.Download` does not exist, add it to the existing icon set; don't inline a new drawable.
- [ ] **Step 2: Rows.** A chapter row where `canRequest(row)` gets a small "Download" action calling `requestChapter(row)`. `noteFor(...)` maps to the existing `StatePill` with copy `Queued` / `Downloading` / `Will retry` / `Couldn't download`, using the tones `STATE_TONE` already gives `queued`, `downloading` and `failed`. "Couldn't download" keeps the "Download" action. Volumes get the same through `requestVolume`.
- [ ] **Step 3: Build and check**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew :shared:jvmTest :androidApp:assembleDebug`
  Expected: BUILD SUCCESSFUL.
- [ ] **Step 4: Docs.** In the Android client design, mark the "no download requests" non-goal as superseded on 2026-12-02 by `2026-12-02-android-download-requests-design.md`, the same way its prose line already is. In `mobile/README.md`, change "downloading stays the server's job" so it says the app can *ask* the server to download, and that the server still does all the fetching.
- [ ] **Step 5: Commit** in two parts: `feat(mobile): download controls on the series screen` (screen file), then `docs: the Android app can ask the server to download` (the two docs).
- [ ] **Step 6: Try it on the tablet** (needs the user): `./gradlew :androidApp:installDebug` with the tablet on USB, a series with a chapter in `known`, tap "Download", and see it go `Queued`, then `Downloading`, then "On device" with the screen left open. The tablet is the user's; ask before installing.
