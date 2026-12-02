# Android: asking the server to download

Date: 2026-12-02
Status: draft, awaiting approval

## Intent

The user is on the sofa with the tablet, with no computer at hand. A new chapter has come out. The
app shows it, but it cannot be read: the app only reads chapters the server has already downloaded,
and today a download can only be asked for from the web interface on the computer.

This work lets the tablet ask the server for a download. The server downloads it, and the app copies
it to the device as soon as it is ready, so the user can read it without getting up.

It reverses one non-goal of the Android client design
(`2026-10-20-android-client-design.md`, "No server administration: no mapping review, no download
requests"). The rest of that design stands. Mapping review and every other setting stay in the web
interface.

This is part A of two. Part B, reading a chapter in the app while the server fetches it (as the web
reader already does), gets its own design after A ships.

## Goals

- From a series' screen in the app, ask the server to download:
  - a single chapter (or a novel volume) that is not on the server;
  - every chapter still missing ("Download new chapters").
- Turn the series' "Auto-download new chapters" on and off from the app, the same switch the web has.
- When a download the user is waiting on finishes, copy it to the device right away, without waiting
  for the hourly background sync. The chapter's row then opens offline like any other.
- Show the chapter's server state while it moves: queued, downloading, and a plain "Couldn't
  download" when the server gave up on it.

## Non-goals

- **The app still never contacts a source site or a list provider.** It calls only the Soshuhen
  server. The server does all the downloading.
- No range fields (from/to). On a tablet, "this chapter" and "everything missing" cover what the
  user does from the sofa. The web keeps the range form.
- No reading while the download runs (that is part B).
- No mapping review, no source changes, no other server administration.
- No requests from outside the home network. The buttons only work when the app is at home.

## Anti-goals

- Anything leaving the device for anywhere other than the Soshuhen server.
- A request that silently does nothing. If the server refuses or the download fails, the row says so.
- Polling the server in a loop to find out whether a download has finished. The server already
  announces it.

## Decisions taken with the user

| Question | Decision |
|---|---|
| Which approach | A: ask, wait, copy right away. B (reading while it streams) comes after, in its own design. |
| Auto-download switch | In scope, on the series' screen. |
| Download on a series that is not marked "Keep on this device" | Asking for a download **marks the series**. Future chapters then arrive on the tablet too, and whatever the server already holds for it is copied as well. |

## Constraints found in the codebase

- `POST /api/series/{id}/download` with `{from_chapter, to_chapter}` (both optional) queues the
  chapters in that range whose state is `known`, `failed`, `skipped`, `streaming` or `offloaded`, at
  priority 0. It returns `{"ok": true, "queued": n}`. A single chapter is asked for with
  `from_chapter == to_chapter == number`. Both null means everything missing.
- `POST /api/series/{id}/auto-download` with `{enabled}` sets `series.auto_download`. Turning it on
  also queues everything in state `known` or `streaming`.
- `POST /api/volumes/{id}/download` asks for one novel volume. It answers 409 unless the volume is
  `offloaded`, `failed` or `known`.
- Queued chapters move to `queued`, then `downloading`, then `downloaded`. **No download handler
  sets `failed`.** A chapter that could not be fetched goes back to `known`
  (`handlers/download_batch.py`, `download_chapter.py`); one the source refuses goes to `skipped`; a
  source that needs a sign-in sends the rest of the batch back to `known`. A failed volume goes back
  to `known` (`handlers/volume_download.py`). A batch that saves even one chapter ends as `job.done`.
  So the job's outcome does not say whether *this* chapter arrived; only its state afterwards does.
- `GET /api/events` is a server-sent event stream proxied through Caddy on `:8080`
  (`backend/app/worker/runner.py`). A job that finishes sends `job.done`. One that fails sends
  `job.retry` (with `message`) when it will be tried again at 1, 5 or 25 minutes, and `job.failed`
  when it will not. All three carry `series_id` and `job_type`. The download jobs are
  `download_batch`, `download_chapter` and `volume_download`. The web interface listens on it
  (`frontend/src/lib/useEvents.ts`); the app does not yet.
- `POST /api/volumes/{id}/download` enqueues `volume_download` **without** `series_id`
  (`api/routes_volumes.py`), so its events arrive with `series_id: null`.
- The app copies only marked series. `ImportRunner.run(only = setOf(seriesId))` copies one series,
  and the "Sync with server" button on the series screen already uses it through `SyncFlow`.
- `SeriesDetailViewModel` knows whether the app is at home (`atHome`) and reloads the series with
  `refresh()`. `SeriesDetail.series.autoDownload` is already read: the screen shows an "Auto-download
  active" badge.
- One server change is needed, and it is small: `POST /api/volumes/{id}/download` passes the
  volume's `series_id` to `repo.enqueue`, so its events reach the series' screen. It also makes the
  job show against its series in the web's activity list. **(My call.)**

## The design

### On the series screen

The "On this device" card gains the controls the web keeps in its download aside:

```
On this device
[x] Keep on this device
[ ] Auto-download new chapters
[ Download new chapters ]          ← only when something is missing on the server
12 chapters on this device
[ Delete read chapters ]  [ Sync with server ]
```

Each chapter row that is not on the server (`Availability.NotDownloaded`, server state `known`,
`skipped`, `streaming` or `offloaded`) gets a "Download" action. A row already `queued` or
`downloading` shows that state instead. Novel volumes get the same, through the volume endpoint.

A row the user asked for on this screen that comes back to `known` or `skipped` once its job has
ended shows "Couldn't download", with the job's `message` when the event carried one, and keeps the
"Download" action as a retry. `skipped` means the source refused it, so the retry may be refused
again; the server accepts it anyway, as the web's range form does. **(My call.)** This is inferred
by the app for the chapters it asked for; nothing new is stored, so the label is gone after the
screen is closed.

When the app is not at home, the controls stay visible but disabled, with the same "not on the home
network" reason the screen already uses for other server actions.

### Asking

1. If the series is not marked, mark it first (`library.mark(series)`), then ask.
2. Call the endpoint. On a network error or a non-2xx answer, show it on the screen's notice. The
   series stays marked: the user asked for it on the tablet, and marking alone fetches nothing from
   a source. **(My call.)**
3. On success, reload the series (`refresh()`), so the rows show `queued`.
4. Remember, for this screen, that a download is in flight for this series.

`queued: 0` is not an error: it means everything asked for was already queued or downloaded. The
reload shows which.

### Waiting and copying

While the screen is open and a download is in flight, the app listens to `/api/events`:

- On `job.done`, `job.retry` or `job.failed` for this `series_id` with a download `job_type`,
  reload the series.
- If the reload shows new chapters in state `downloaded` that are not on the device, copy them by
  calling `ImportRunner.run(only = setOf(seriesId))` directly, with its `onStep` progress shown on
  the card. **Not through `Sync`/`SyncFlow`:** that flow ends by asking whether to free the server's
  copies, and asking that after every finished batch would be wrong. "Sync with server" keeps its
  current behaviour. **(My call.)**
- After `job.retry`, the requested rows show "Will retry" and the screen keeps listening; the
  server tries again within 1, 5 or 25 minutes. **(My call.)**
- Stop listening when nothing for this series is `queued` or `downloading` and the last event for it
  was not `job.retry`.

If the user leaves the screen or the app, nothing is lost. The server keeps downloading, the series
is marked, and the hourly background sync copies the chapters later and posts the existing "new
chapters imported" notification.

If the event stream drops (Wi-Fi gone, server restarted), reconnect once. If that fails, reload the
series a single time so the screen is not left showing a stale `downloading`, and leave the rest to
the background sync.

### Auto-download switch

The switch calls `POST /api/series/{id}/auto-download` and reloads. Turning it on queues everything
missing on the server, so it counts as a download in flight and the screen listens exactly as above.
Turning it on also marks the series, for the same reason as a download: what the server fetches is
meant to reach the tablet.

## Approaches considered

- **A. Ask, wait, copy right away (chosen).** Smallest change, uses only existing server endpoints,
  keeps the app's reader offline-only. The cost is waiting for the server's download, usually under a
  minute, longer behind a busy download queue.
- **B. Read while the server fetches.** The app reads pages through
  `/api/reader/chapters/{id}/pages/{index}` as the web reader does, and the server saves the chapter
  once every page has loaded. Reading starts at once, but the app's reader gains an online page
  source and a second non-goal of the original design is reversed. Planned next, in its own design.
- **C. Auto-download only.** Prevents the problem for series the user follows, but leaves no way to
  fetch one chapter of a series they do not want downloaded in full. Folded into A as the switch.

## Left to the builder

- Where the event-stream client lives (`api/` next to `SoshuhenApi`, most likely) and how it parses
  the SSE frames. Ktor's client SSE plugin or reading the body line by line are both acceptable.
- Exact wording and placement of the row actions, following the existing tokens and primitives.
- Tests: the decision logic (which rows can be asked for, when to stop listening, when to copy) goes
  in plain functions in `commonMain` with `commonTest` coverage, like `DetailRules.kt`.
