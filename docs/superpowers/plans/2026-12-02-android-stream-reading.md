# Android Stream Reading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** At home, a comic chapter the server has not downloaded opens in the app's reader through the server, as the web reader already does.

**Architecture:** One new readable rule for comics (`comicReadable`) that adds "not downloaded, at home" to today's `readableFrom`. The reader's `load` opens such a chapter as a `PageSource.Server` from its manifest, and maps the manifest's refusals (409, 410, 502) to plain messages. The series screen's comic list and Continue card use the new rule. The novel's web chapters keep `readableFrom`.

**Tech Stack:** Kotlin Multiplatform, Compose Multiplatform, Ktor MockEngine, kotlinx.coroutines test.

**Spec:** `docs/superpowers/specs/2026-12-02-android-stream-reading-design.md`

## Global Constraints

- Comics only. The prose reader and a novel's web chapter list keep today's rule.
- Reading never marks the series.
- No server changes; the app calls only the Soshuhen server.
- Copy, exact:
  - `NOT_DOWNLOADED` = `Not downloaded on the server yet. Read it at home, or tap Download.`
  - `SOURCE_GONE` = `The source no longer has this chapter.` (410)
  - `NO_SOURCE` = `This series has no confirmed source yet. Confirm one in the web interface.` (409)
  - `SOURCE_UNREACHABLE` = `The source could not be reached. Try again in a moment.` (502, or no answer)
- Any other failure keeps `SERVER_FAILED`.
- Commits: English, one focused change each, explicit `git add`, no assistant attribution.

## Review Focus

1. **A chapter the device holds** must still open from the device at home, never from the server. Test in Task 2.
2. **Away from home** a not-downloaded chapter makes no request at all. Test in Task 2.
3. **The novel's web chapters** at home and not downloaded stay unreadable. Test in Task 1.
4. **Previous/next across a not-downloaded chapter** at home lands on it rather than skipping it. Test in Task 2.
5. **A 404 from the manifest** (chapter deleted on the server since the list loaded) shows `SERVER_FAILED`, not a crash. Test in Task 2.

---

### Task 1: The comic readable rule

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/core/ChapterRows.kt`
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/core/ChapterRowsTest.kt`

**Interfaces:**
- Produces:
  - `fun comicReadable(row: ChapterRow, home: Boolean): Boolean`: `readableFrom(row, home) || (home && row.availability == Availability.NotDownloaded)`.
  - `fun unreadableReason(row: ChapterRow, home: Boolean, comic: Boolean = false): String?`: the readable check uses `comicReadable` when `comic`, else `readableFrom`; the rest is unchanged.
  - `NOT_DOWNLOADED` gets its new wording.

- [ ] **Step 1: Write the failing tests:**
  - `aNotDownloadedComicReadsAtHome`: `comicReadable(row(NotDownloaded), home = true)` is true, and `unreadableReason(row(NotDownloaded), home = true, comic = true)` is null.
  - `aNotDownloadedComicAwaySaysHowToGetIt`: `unreadableReason(row(NotDownloaded), home = false, comic = true) == NOT_DOWNLOADED`.
  - `novelChaptersKeepTheOldRule`: `unreadableReason(row(NotDownloaded), home = true) == NOT_DOWNLOADED` (no `comic`). This is Review Focus 3.
  - Update `notDownloadedSaysSoEverywhere` only through the constant (it compares with `NOT_DOWNLOADED`).
- [ ] **Step 2: Run them and see them fail**
  Run (from `mobile/`): `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew -q :shared:jvmTest --tests 'app.soshuhen.core.ChapterRowsTest'`
  Expected: compilation failure.
- [ ] **Step 3: Implement** as specified. Rewrite the KDoc on `readableFrom` and the comment on `NOT_DOWNLOADED`: they currently say the server must never be made to fetch from the source.
- [ ] **Step 4: Run and see them pass** (same command). Expected: PASS.
- [ ] **Step 5: Commit** `feat(mobile): a comic chapter not downloaded is readable at home`

---

### Task 2: The reader streams through the server

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/reader/ReaderViewModel.kt` (`load`, and the message constants next to `SERVER_FAILED`)
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/reader/ReaderViewModelTest.kt`

**Interfaces:**
- Consumes: Task 1's `comicReadable`.
- Produces: `SOURCE_GONE`, `NO_SOURCE` and `SOURCE_UNREACHABLE` constants next to `SERVER_FAILED`.

Behaviour: at home (`client != null`), a row that is `OnServer` **or** `NotDownloaded` asks for the manifest and opens `PageSource.Server(client, chapterId, manifest.pageCount)` at `manifest.position`. A device copy still comes first. A manifest failure with `ApiException`:
- 410 gives `SOURCE_GONE`;
- 409 gives `NO_SOURCE`;
- 502 gives `SOURCE_UNREACHABLE`;
- anything else, and any non-API exception, gives `SERVER_FAILED`.

Previous/next use `comicReadable`.

- [ ] **Step 1: Write the failing tests.** Extend `engine()` so `/api/reader/chapters/12` answers by a test-set variable (default `{"page_count": 4, "position": null}`).
  - Replace `atHomeANotDownloadedChapterIsUnavailable` with `atHomeANotDownloadedChapterStreamsThroughTheServer`: opens `PageSource.Server(api, 12, 4)` at page 0, and a GET for `/api/reader/chapters/12` was made.
  - `awayANotDownloadedChapterAsksNothing`: `home = false`; Unavailable with `NOT_DOWNLOADED`, and no request to `/api/reader/chapters/12` (Review Focus 2).
  - `aDeviceCopyStillWinsAtHome`: chapter 12 indexed on the device; opens `PageSource.Device`, with no manifest request (Review Focus 1).
  - `theServersRefusalsArePlainWords`: 410 gives `SOURCE_GONE`, 409 gives `NO_SOURCE`, 502 gives `SOURCE_UNREACHABLE`, and 404 gives `SERVER_FAILED` (Review Focus 5).
  - In `atHomeAnOnServerChapterStreamsFromTheServer`, `previous` becomes `12L`: the not-downloaded chapter between them is now reachable (Review Focus 4).
- [ ] **Step 2: Run them and see them fail**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew -q :shared:jvmTest --tests 'app.soshuhen.reader.ReaderViewModelTest'`
  Expected: the new tests fail; `previous` is 11.
- [ ] **Step 3: Implement.** Rewrite the comment above the `OnServer` branch: it currently says asking for any other manifest is to be avoided.
- [ ] **Step 4: Run the whole shared suite**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew -q :shared:jvmTest`
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(mobile): read a chapter the server has not downloaded, through the server`

---

### Task 3: The series screen, and the design it reverses

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/detail/SeriesDetailScreen.kt`: the comic chapter list's `readable = readableFrom(row, home)` (~line 211), and the Continue card's `unreadableReason(next, home)` (~line 388). Leave the novel web list (~line 660) alone.
- Modify: `docs/superpowers/specs/2026-10-20-android-client-design.md`: the "does not stream chapters the server has not downloaded" line.

- [ ] **Step 1:** The comic list uses `comicReadable(row, home)`. The Continue card passes `comic = ui.prose == null`, so a novel's web Continue keeps the old rule.
- [ ] **Step 2:** Mark the line in the Android client design as superseded on 2026-12-02 by `2026-12-02-android-stream-reading-design.md`, the same way its other superseded lines are.
- [ ] **Step 3: Build and test**
  Run: `JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew -q :shared:jvmTest :androidApp:assembleDebug`
  Expected: BUILD SUCCESSFUL.
- [ ] **Step 4: Commit** in two parts: `feat(mobile): not-downloaded chapters open from the series screen at home` (screen), then `docs: the Android app streams undownloaded chapters through the server` (design).
- [ ] **Step 5: Try it on the tablet** (needs the user): at home, open a chapter in state `known` and see its first page arrive.
