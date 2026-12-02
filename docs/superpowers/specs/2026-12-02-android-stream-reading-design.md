# Android: reading a chapter the server has not downloaded

Date: 2026-12-02
Status: draft, awaiting approval

## Intent

Part B of the sofa problem (part A: `2026-12-02-android-download-requests-design.md`). A new chapter
is out, and the user wants to read it on the tablet now, not after a download finishes. The web
reader can already do this: the server fetches the pages from the source as they are read, and
once every page has been read it saves the chapter to the library. The app gets the same ability,
at home.

It reverses the remaining part of the Android client design's non-goal: "It does not stream
chapters the server has not downloaded." The tablet still only ever talks to the Soshuhen server;
the server does all the fetching.

## Goals

- At home, tapping a comic chapter that is not downloaded on the server opens it in the reader,
  page by page through the server, exactly as a chapter the server holds as a file does today.
- When the server refuses, the reader says why in plain words instead of a generic failure.

## Non-goals

- **Reading does not mark the series** (decided with the user). The server still saves a chapter
  whose every page was read, for its own library; it reaches the tablet only if the series is
  marked or the user taps Download.
- Novels (the prose reader) are unchanged. The prose reader's server paths are separate and are not
  part of this.
- Nothing changes away from home: a chapter not on the device cannot be read there.
- No server changes.

## Anti-goals

- The app fetching anything from anywhere but the Soshuhen server.
- A reader that hangs on a blank page with no way out when the server or the source fails.

## Decisions taken with the user

| Question | Decision |
|---|---|
| Approach | The reader streams through the server, as the web reader does. Not "queue a priority download and open it when done", not building the archive on the device. |
| Does reading mark the series? | No. Reading only reads. |

## Constraints found in the codebase

- `GET /api/reader/chapters/{id}` (the manifest) answers for any chapter. For one with no archive
  it lists the pages from the source and returns `origin: "stream"` and the page count.
  `GET .../pages/{index}` then fetches each page from the source, caches it in `reader-cache`, marks
  the chapter `streaming` (only from `known` or `failed`), and once every page is cached queues
  `download_chapter` with `from_cache`, which writes the archive without asking the source again
  (`backend/app/api/reader_service.py`).
- The manifest's errors (`routes_reader.service_errors`): 409 when the series has no confirmed
  source; 410 when the source has no such chapter or listed no pages; 502 when the source could not
  be reached; 404 when the chapter does not exist.
- The app's reader already reads from the server (`PageSource.Server`) for a chapter the server
  holds as a file. `ReaderViewModel.load` refuses everything else with `NOT_DOWNLOADED`, on purpose,
  so that opening a chapter would never make the server fetch from the source. That guard is what
  this work lifts.
- `readableFrom(row, home)` (`core/ChapterRows.kt`) decides both which rows the series screen dims
  and which chapters the reader's previous/next can reach. It is also used for a novel's web
  chapters, which must stay as they are.
- The paged reader already loads two pages either side, and a page that fails to load already shows
  "Try again" (`reader/PagedView.kt`, `reader/PageImage.kt`).

## The design

**Which chapters stream.** A comic chapter that is `NotDownloaded`, at home, with an id. That
covers the server states `known`, `failed`, `skipped`, `streaming`, `queued`, `downloading` and
`offloaded`. The reader asks for the manifest and opens a `PageSource.Server` with its page count,
as it does for a server file today. The device copy still wins when there is one.

**The readable rule.** The comic paths (the series screen's chapter list, its Continue card, and the
reader's previous/next) treat a streamable chapter as readable at home. The novel's web chapter
list keeps today's rule. **(Builder's call how: a second function next to `readableFrom` is
expected, not a flag every caller has to pass.)**

**Edge cases.**

| Case | What happens |
|---|---|
| Already `queued` or `downloading` | Reads through the server. The server fetches those pages twice (once for the reader, once for the download); its state is left to the download lane, as the server already does. Accepted: the user is waiting. |
| `offloaded` (the server deleted its copy for a device) and not on this device | Reads through the server. The server does not mark it `streaming`, so reading it does not put it back in the library; Download (part A) does that. |
| `skipped`, or the source has no such chapter (410) | The reader shows "The source no longer has this chapter." |
| No confirmed source (409) | "This series has no confirmed source yet. Confirm one in the web interface." |
| Source unreachable (502) or the server unreachable | "The source could not be reached. Try again in a moment." with the reader's existing way back. |
| Wi-Fi lost mid-chapter | Unchanged: the source is decided once per open, pages already loaded stay, a page that fails shows "Try again", and the position is kept by the outbox as today. |
| Away from home | Unchanged: `NOT_DOWNLOADED`. Its wording changes to say how to get it: "Not downloaded on the server yet. Read it at home, or tap Download." |

**Progress.** Unchanged. A streamed chapter's position and completion go through the same
endpoints as a server-file chapter, so the lists move forward the same way.

**Copy.** All strings above are final. The series screen's dimmed-row reason for a not-downloaded
chapter at home disappears, because the row is now readable.

## Approaches considered

- **Stream through the server (chosen).** Almost all of it exists. The work is lifting one guard
  and mapping the server's refusals to plain messages.
- **"Read now" queues a priority download and opens the chapter when it lands.** This is part A
  with a spinner: the user waits for the whole chapter instead of its first page.
- **The app fetches the pages from the server and builds the archive on the device.** It
  duplicates what the server already does, and it puts the chapter on the tablet, which the user
  decided reading should not do.

## Left to the builder

- How the second readable rule is named and shared between the series screen and the reader.
- How `ApiException` carries the status to the reader (it already has `status`).
- Tests: the rule in `ChapterRowsTest`, the reader's open/refuse paths in `ReaderViewModelTest`
  with a `MockEngine` answering 409, 410 and 502.
