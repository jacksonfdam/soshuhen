# Android Character Avatars Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Android app draws a profile's character avatar (`char-<id>`) from the server, falling back to the bundled first avatar.

**Architecture:** A pure `avatarSource(key, baseUrl)` decides between a bundled drawable and the server's `/api/avatars/{key}/image`. `ui/Avatar.kt` renders the remote case through Coil's `AsyncImage`, which goes through the app's singleton `ImageLoader` (the app's own Ktor client and the `covers` disk cache with `KeepCovers`), so a character seen once at home still shows away from home. The server address reaches `Avatar` through a `CompositionLocal` provided in `App.kt` from `graph.session.api`.

**Tech Stack:** Kotlin Multiplatform, Compose Multiplatform, Coil 3 (`coil3.compose.AsyncImage`), `kotlin.test`.

**Spec:** `docs/superpowers/specs/2026-11-28-character-avatars-design.md` (section "Android (after #291 merges)").

## Global Constraints

- A character key matches `^char-\d+$`; the URL is `"$baseUrl/api/avatars/$key/image"`, the same route the web uses. Clients never reach AniList.
- The twelve original keys draw their bundled PNG exactly as today; any other key, or a character with no server address, draws `avatar_01`.
- The placeholder and the error image of a remote avatar are the bundled `avatar_01`.
- No new HTTP stack: images go through the singleton `ImageLoader` set in `App.kt`.
- Tests: `cd mobile && ./gradlew :shared:jvmTest :androidApp:assembleDebug` (what CI runs).
- Commits: microcommits, explicit file sets, no assistant attribution.

## Review Focus

1. Away from home with a character seen before at home: the disk cache serves it; with nothing cached, `avatar_01` shows, never an empty circle. (Task 2, device check.)
2. A server address that ends with `/`: the URL must not carry `//api`. (Task 1 test.)
3. A malformed key such as `char-../x` or `char-`: bundled fallback, no request. (Task 1 test.)
4. The profile picker before any profile is open (route `Picker`): the server address is already known there, so characters render on the picker too. (Task 2, `CompositionLocal` provided above the route switch.)
5. A retired character (no longer offered by the server's picker) still resolves, because the image route still serves it. (Covered by the backend; Task 1 makes no catalogue lookup.)

## Rulings carried in from the spec

- The spec mentions an Android picker reading `GET /api/avatars`. The app has no profile editor (avatars are chosen on the web), so there is nothing to read the list for. No `avatars()` API call is added. Cost if wrong: a later editor adds one call.

---

### Task 1: Avatar source

**Files:**
- Create: `mobile/shared/src/commonMain/kotlin/app/soshuhen/ui/AvatarSource.kt`
- Test: `mobile/shared/src/commonTest/kotlin/app/soshuhen/ui/AvatarSourceTest.kt`

**Interfaces:**
- Produces:
  - `sealed interface AvatarSource { data class Bundled(val key: String) : AvatarSource; data class Remote(val url: String) : AvatarSource }`
  - `fun avatarSource(key: String, baseUrl: String?): AvatarSource` — original key `avatar-01`..`avatar-12` → `Bundled(key)`; `^char-\d+$` with a non-null, non-blank `baseUrl` → `Remote("${baseUrl.trimEnd('/')}/api/avatars/$key/image")`; anything else → `Bundled("avatar-01")`.
  - `val ORIGINAL_AVATARS: List<String>` — the twelve keys, moved here from `Avatar.kt`'s map keys so both files share them.

- [ ] **Step 1: Write the failing tests**

```kotlin
class AvatarSourceTest {
    @Test fun originalKeyIsBundled() =
        assertEquals(AvatarSource.Bundled("avatar-07"), avatarSource("avatar-07", "http://nas:8080"))

    @Test fun characterComesFromTheServer() =
        assertEquals(AvatarSource.Remote("http://nas:8080/api/avatars/char-40/image"), avatarSource("char-40", "http://nas:8080"))

    @Test fun trailingSlashOnTheAddressIsDropped() =
        assertEquals(AvatarSource.Remote("http://nas:8080/api/avatars/char-40/image"), avatarSource("char-40", "http://nas:8080/"))

    @Test fun characterWithoutAServerFallsBack() =
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-40", null))

    @Test fun malformedKeysFallBack() {
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-../x", "http://nas:8080"))
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("char-", "http://nas:8080"))
        assertEquals(AvatarSource.Bundled("avatar-01"), avatarSource("avatar-99", "http://nas:8080"))
    }
}
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd mobile && ./gradlew :shared:jvmTest --tests 'app.soshuhen.ui.AvatarSourceTest'`
Expected: compilation failure, `Unresolved reference: avatarSource`.

- [ ] **Step 3: Implement `AvatarSource.kt`**

- [ ] **Step 4: Run to verify they pass**

Run: same command. Expected: 5 tests passed.

- [ ] **Step 5: Commit**

```bash
git add mobile/shared/src/commonMain/kotlin/app/soshuhen/ui/AvatarSource.kt mobile/shared/src/commonTest/kotlin/app/soshuhen/ui/AvatarSourceTest.kt
git commit -m "feat(mobile): decide where a profile's avatar comes from"
```

### Task 2: Draw remote avatars

**Files:**
- Modify: `mobile/shared/src/commonMain/kotlin/app/soshuhen/ui/Avatar.kt`, `mobile/shared/src/commonMain/kotlin/app/soshuhen/App.kt`

**Interfaces:**
- Consumes: `avatarSource`, `AvatarSource`, `ORIGINAL_AVATARS` (Task 1).
- Produces: `val LocalServerUrl = staticCompositionLocalOf<String?> { null }` in `ui/Avatar.kt`; `Avatar(avatar, name, size, modifier)` keeps its signature, so `PinPad.kt`, `ProfilePickerScreen.kt` and `SettingsScreen.kt` need no change.

- [ ] **Step 1: `Avatar.kt`**

`Bundled` → today's `Image(painterResource(...))`. `Remote` → `AsyncImage(model = url, contentDescription = name, placeholder = painterResource(Res.drawable.avatar_01), error = painterResource(Res.drawable.avatar_01), contentScale = ContentScale.Crop, modifier = modifier.size(size).clip(CircleShape))`. Read the address with `LocalServerUrl.current`.

- [ ] **Step 2: `App.kt`**

Inside `SoshuhenTheme { ... }`, collect `graph.session.api` and wrap the `Scaffold` in `CompositionLocalProvider(LocalServerUrl provides api?.baseUrl)`. Above the route switch, so the profile picker and PIN pad get it too.

- [ ] **Step 3: Build and test**

Run: `cd mobile && ./gradlew :shared:jvmTest :androidApp:assembleDebug`
Expected: BUILD SUCCESSFUL.

- [ ] **Step 4: Device check (debug build on the emulator; never the user's phone)**

With the stack running and a profile wearing a character: the picker tile, the PIN pad and Settings → Profile show the character. Put the emulator in airplane mode and restart the app: the character still shows from the disk cache. Clear the app's cache, stay offline: `avatar_01` shows. If the emulator has no storage, record that this step was not done and say so in the PR.

- [ ] **Step 5: Commit**

```bash
git add mobile/shared/src/commonMain/kotlin/app/soshuhen/ui/Avatar.kt mobile/shared/src/commonMain/kotlin/app/soshuhen/App.kt
git commit -m "feat(mobile): draw character avatars from the server"
```
