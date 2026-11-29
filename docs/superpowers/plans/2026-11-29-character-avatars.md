# Character Avatars (backend and web) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A profile can pick a character avatar from a committed AniList-derived catalogue, served and cached by the server.

**Architecture:** A pure builder in `app/avatars/build.py` turns AniList responses plus the previous catalogue into the committed `characters.json`; a hand-run script does the network part. `app/avatars/__init__.py` loads the file once and answers validity and image URLs. `routes_avatars.py` serves the picker list and the images through the existing `app.reader.covers` cache. The web editor groups the picker by series.

**Tech Stack:** Python 3.12, FastAPI, httpx, pytest; React 19, TypeScript, Tailwind 4 tokens, `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-28-character-avatars-design.md`

## Global Constraints

- A character key is `char-<anilistCharacterId>`; `profile.avatar` stays `String(20)`, no migration.
- The twelve original keys `avatar-01`..`avatar-12` stay valid and stay the default.
- No character image is committed; the repository holds only references.
- No client receives an AniList URL; images come from `/api/avatars/{key}/image`.
- Top 20 manga by `POPULARITY_DESC`, `isAdult: false`, after the deny list; then extra ids in file order; 8 characters each, `sort: [ROLE, FAVOURITES_DESC]`.
- `backend/scripts/avatar_extra_ids.txt` ships empty (comment header only); `backend/scripts/avatar_deny_ids.txt` likewise.
- Retired characters are hidden from the picker and still valid and served.
- Backend tests: `POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests -q` from `backend/`; lint `.venv/bin/python -m ruff check app/ tests/ scripts/`.
- Frontend: no hex/px/rem literals; classes verified by `grep` over `frontend/dist/` after `npm run build`.
- Commits: microcommits, explicit file sets, no assistant attribution.

## Review Focus

1. A profile whose key was retired by a regeneration: it must still render its character, not `avatar-01`. (Task 1 merge test, Task 3 route test.)
2. The catalogue file missing or malformed in an image: the API must still boot and the originals still work. (Task 2 test.)
3. AniList's CDN down or answering an HTML 200: the image route answers 404 and stores nothing, the client draws `avatar-01`. (Task 3 test; Task 5 `onError`.)
4. `GET /api/avatars` failing in the editor: the originals stay selectable and a profile can be saved. (Task 6, verified in the browser.)
5. A character in two popular series (crossovers, spin-offs): it appears once, under the first series, and its key stays stable. (Task 1 test.)

---

### Task 1: Catalogue builder (pure)

**Files:**
- Create: `backend/app/avatars/__init__.py` (empty for now; Task 2 fills it), `backend/app/avatars/build.py`
- Test: `backend/tests/test_avatar_build.py`

**Interfaces:**
- Produces:
  - `read_ids(text: str) -> list[int]` — one id per line, blank lines and `#` comments ignored, order kept, duplicates dropped.
  - `series_from_media(media: dict) -> dict` — one AniList `Media` node (fields `id`, `title { romaji english }`, `characters { edges { role node { id name { full } image { large } } } }`) to `{"anilist_id", "title", "characters": [{"key", "anilist_id", "name", "image_url"}]}`. Title is `english` or else `romaji`. Characters without a name or an image are skipped.
  - `merge(previous: dict | None, fresh: list[dict], generated_at: str) -> dict` — returns `{"generated_at", "source": "AniList", "series": [...]}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_read_ids_skips_comments_blank_and_duplicates():
    assert read_ids("# extra\n\n30013\n 105778 \n30013\n") == [30013, 105778]

def test_series_from_media_prefers_english_and_skips_imageless():
    media = {"id": 1, "title": {"romaji": "Wan Pīsu", "english": "One Piece"},
             "characters": {"edges": [
                 {"role": "MAIN", "node": {"id": 40, "name": {"full": "Luffy Monkey"}, "image": {"large": "https://x/40.png"}}},
                 {"role": "MAIN", "node": {"id": 41, "name": {"full": "No Image"}, "image": {"large": None}}}]}}
    assert series_from_media(media) == {"anilist_id": 1, "title": "One Piece", "characters": [
        {"key": "char-40", "anilist_id": 40, "name": "Luffy Monkey", "image_url": "https://x/40.png"}]}

def test_merge_keeps_a_shared_character_under_the_first_series(): ...
    # two fresh series both containing char 40: it appears only in the first

def test_merge_retires_a_character_the_fresh_run_lost():
    # previous has series 1 with char-40 and char-41; fresh has series 1 with char-40 only
    # -> char-41 kept under series 1 with "retired": True, name and image_url from previous

def test_merge_keeps_a_whole_series_that_left_as_retired():
    # previous has series 2; fresh lacks it -> series 2 appended after the fresh series,
    # every character retired

def test_merge_unretires_a_character_that_came_back():
    # previous char-41 retired; fresh has it -> no "retired" key on it

def test_merge_output_is_stable():
    # merge(merge(None, fresh, d), fresh, d) == merge(None, fresh, d)
```

Write the elided bodies with the literal data each comment names.

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && .venv/bin/python -m pytest tests/test_avatar_build.py -q`
Expected: FAIL, `ModuleNotFoundError: No module named 'app.avatars.build'`.

- [ ] **Step 3: Implement the three functions in `app/avatars/build.py`**

No database, no network: values in, values out. A non-retired character carries no `retired` key at all (so a regeneration diff is quiet). A character key already placed under an earlier fresh series is skipped in later ones; a retired character whose key is now present anywhere in the fresh set is dropped from its old series.

- [ ] **Step 4: Run to verify they pass**

Run: `cd backend && .venv/bin/python -m pytest tests/test_avatar_build.py -q`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/avatars/__init__.py backend/app/avatars/build.py backend/tests/test_avatar_build.py
git commit -m "feat(avatars): build the character catalogue from AniList responses"
```

### Task 2: Catalogue loader and avatar validation

**Files:**
- Modify: `backend/app/avatars/__init__.py`, `backend/app/profiles.py:19`, `backend/app/api/routes_profiles.py:23-26`
- Create: `backend/app/avatars/characters.json` (placeholder `{"generated_at": null, "source": "AniList", "series": []}`; Task 4 replaces it)
- Test: `backend/tests/test_avatar_catalogue.py`, extend `backend/tests/test_profiles_api.py`

**Interfaces:**
- Consumes: the JSON shape Task 1's `merge` returns.
- Produces (in `app.avatars`):
  - `CATALOGUE_PATH: Path` = `Path(__file__).resolve().parent / "characters.json"`
  - `class Catalogue` with `image_url(key: str) -> str | None` (retired included), `knows(key: str) -> bool` (retired included), `picker() -> list[dict]` → `[{"anilist_id", "title", "characters": [{"key", "name"}]}]`, retired left out and empty series left out.
  - `load(path: Path) -> Catalogue` — a missing or unparseable file logs an error and returns an empty catalogue.
  - `catalogue() -> Catalogue` — loads `CATALOGUE_PATH` once (`functools.cache`).
- Produces (in `app.profiles`): `valid_avatar(key: str) -> bool` — original key or `catalogue().knows(key)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_load_missing_file_is_empty(tmp_path, caplog):
    c = load(tmp_path / "none.json")
    assert c.picker() == [] and c.knows("char-1") is False
    assert "avatar catalogue" in caplog.text

def test_load_malformed_file_is_empty(tmp_path): ...   # write "{not json" -> picker() == []

def test_retired_is_known_and_served_but_not_offered(tmp_path):
    # file: series 1 with char-40 (active) and char-41 (retired: true)
    c = load(path)
    assert c.knows("char-41") and c.image_url("char-41") == "https://x/41.png"
    assert c.picker() == [{"anilist_id": 1, "title": "One Piece",
                           "characters": [{"key": "char-40", "name": "Luffy Monkey"}]}]

def test_series_with_only_retired_characters_is_not_offered(tmp_path): ...
```

In `test_profiles_api.py` (monkeypatch `app.avatars.catalogue` to return a catalogue knowing `char-40`):

```python
async def test_create_profile_accepts_a_catalogue_character(client): ...  # 201, avatar == "char-40"
async def test_create_profile_rejects_an_unknown_character(client): ...   # "char-999" -> 422
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_avatar_catalogue.py tests/test_profiles_api.py -q`
Expected: FAIL, `ImportError: cannot import name 'load' from 'app.avatars'`.

- [ ] **Step 3: Implement the loader, `valid_avatar`, and switch `_avatar` in `routes_profiles.py` to it**

`AVATAR_KEYS` stays exported for the originals. `_avatar` must call `app.avatars.catalogue()` through the module at call time (not a name bound at import), so the test's monkeypatch reaches it.

- [ ] **Step 4: Run to verify they pass, plus the existing profile suites**

Run: `cd backend && POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_avatar_catalogue.py tests/test_profiles_api.py tests/test_profiles_review_fixes.py -q`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/avatars/__init__.py backend/app/avatars/characters.json backend/app/profiles.py backend/app/api/routes_profiles.py backend/tests/test_avatar_catalogue.py backend/tests/test_profiles_api.py
git commit -m "feat(avatars): accept catalogue characters as profile avatars"
```

### Task 3: Avatar routes

**Files:**
- Create: `backend/app/api/routes_avatars.py`
- Modify: `backend/app/api/main.py` (import and `include_router`)
- Test: `backend/tests/test_avatars_api.py`

**Interfaces:**
- Consumes: `app.avatars.catalogue()`, `app.profiles.AVATAR_KEYS`, `app.reader.covers.{cached, fetch, store, key, TRANSPORT}`, `app.api.routes_reader.MEDIA_TYPES`.
- Produces:
  - `GET /api/avatars` → `{"original": list[str], "series": Catalogue.picker()}`.
  - `GET /api/avatars/{key}/image` → image bytes from `reader_cache_path / "avatars"`, headers `ETag: "<covers.key(url)>"` and `Cache-Control: public, max-age=86400`, `304` on a matching `If-None-Match`; `404` for a key with no `image_url` or when `covers.fetch` returns `None`.

- [ ] **Step 1: Write the failing tests**

Copy the `client`, `clean` (only the `READER_CACHE_PATH` part; no tables) and `cdn` fixtures from `tests/test_series_cover_api.py`; monkeypatch `app.avatars.catalogue` to a catalogue with active `char-40` (`https://cdn.test/40.jpg`) and retired `char-41` (`https://cdn.test/41.jpg`).

```python
async def test_list_has_originals_and_active_characters_only(client):
    body = (await client.get("/api/avatars")).json()
    assert body["original"][0] == "avatar-01" and len(body["original"]) == 12
    assert [c["key"] for s in body["series"] for c in s["characters"]] == ["char-40"]
    assert "image_url" not in str(body)

async def test_image_is_fetched_once_then_served_from_cache(client, cdn): ...
    # two GETs of /api/avatars/char-40/image -> both 200 image/jpeg, cdn["calls"] == 1

async def test_retired_character_is_still_served(client, cdn): ...  # char-41 -> 200

async def test_unknown_key_is_404_without_reaching_the_cdn(client, cdn): ...
    # char-999 and avatar-01 -> 404, cdn["calls"] == 0

async def test_cdn_failure_is_404_and_stores_nothing(client, cdn): ...
    # replies [500, JPEG]: first 404, second 200

async def test_cdn_html_page_is_not_kept(client, cdn): ...
    # replies [b"<html>", JPEG]: first 404, second 200

async def test_matching_etag_is_304(client, cdn): ...
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_avatars_api.py -q`
Expected: FAIL, 404 on `/api/avatars`.

- [ ] **Step 3: Implement `routes_avatars.py` and register it**

The image route needs no database session. Follow `routes_series.cover`'s shape for the cache, ETag and media type.

- [ ] **Step 4: Run to verify they pass**

Run: same command. Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/routes_avatars.py backend/app/api/main.py backend/tests/test_avatars_api.py
git commit -m "feat(api): serve the avatar catalogue and cached character images"
```

### Task 4: Generator script and the committed catalogue

**Files:**
- Create: `backend/scripts/build_avatar_catalogue.py`, `backend/scripts/avatar_extra_ids.txt`, `backend/scripts/avatar_deny_ids.txt`
- Replace: `backend/app/avatars/characters.json`
- Modify: `CREDITS.md`, `docs/features.md` (profiles section)

**Interfaces:**
- Consumes: `read_ids`, `series_from_media`, `merge` from Task 1; `CATALOGUE_PATH` from Task 2.

- [ ] **Step 1: Read AniList's documentation for `Page.media` (`type`, `sort`, `isAdult`, `pageInfo.hasNextPage`), `Media.characters` (`sort: [ROLE, FAVOURITES_DESC]`, `perPage`), and the rate-limit headers, and note the URL read in the script's docstring.**

- [ ] **Step 2: Write the script**

`python scripts/build_avatar_catalogue.py` from `backend/`: posts to `https://graphql.anilist.co` with a generic User-Agent (`soshuhen-avatar-catalogue`), pages `Page(page: n, perPage: 50) { media(type: MANGA, sort: POPULARITY_DESC, isAdult: false) { id } }` until 20 ids survive the deny list, appends extra ids not denied and not already present, then fetches each series with `characters(perPage: 8, sort: [ROLE, FAVOURITES_DESC])`, sleeping 2 s between requests. A 429 exits non-zero with the `Retry-After` value printed and writes nothing. Reads the current `characters.json` as `previous`, writes `merge(...)` with `json.dumps(..., indent=2, ensure_ascii=False) + "\n"`. Both id files start with a comment header saying what they hold and that the script must be re-run after editing.

- [ ] **Step 3: Run it**

Run: `cd backend && .venv/bin/python scripts/build_avatar_catalogue.py`
Expected: exits 0; `characters.json` has 20 series, each with 1 to 8 characters, no `retired` keys (first run).

Check: `.venv/bin/python -c "import json;d=json.load(open('app/avatars/characters.json'));print(len(d['series']), sum(len(s['characters']) for s in d['series']))"` → `20` and a total between 100 and 160.

- [ ] **Step 4: Rerun it and confirm the file does not change**

Run: the script again, then `git diff --stat backend/app/avatars/characters.json`
Expected: no change other than possibly `generated_at` (if the date rolled over). If the ranking shifted between runs, that is the merge at work; inspect that any dropped character now carries `"retired": true`.

- [ ] **Step 5: Docs**

`CREDITS.md`: an AniList entry saying the character list is taken from AniList's API and the images belong to their creators, fetched and cached per installation, never redistributed. `docs/features.md`: in the profiles section, a paragraph on character avatars, the deny list, extra ids, and regenerating.

- [ ] **Step 6: Lint, full backend suite, commit**

Run: `cd backend && .venv/bin/python -m ruff check app/ tests/ scripts/ && POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests -q`
Expected: ruff clean; suite passes.

```bash
git add backend/scripts/build_avatar_catalogue.py backend/scripts/avatar_extra_ids.txt backend/scripts/avatar_deny_ids.txt backend/app/avatars/characters.json CREDITS.md docs/features.md
git commit -m "feat(avatars): generate the catalogue from AniList's most popular manga"
```

### Task 5: Web data layer

**Files:**
- Modify: `frontend/src/lib/profiles.ts`, `frontend/src/lib/api.ts` (types and `api.avatars`), `frontend/src/ui/Avatar.tsx`
- Test: `frontend/src/lib/profiles.test.ts`

**Interfaces:**
- Produces:
  - `api.ts`: `interface AvatarCharacter { key: string; name: string }`, `interface AvatarSeries { anilist_id: number; title: string; characters: AvatarCharacter[] }`, `interface AvatarCatalogue { original: string[]; series: AvatarSeries[] }`, `api.avatars: () => request<AvatarCatalogue>('/api/avatars')`.
  - `profiles.ts`: `avatarUrl(key: string): string` — original key → `/avatars/<key>.svg`; `/^char-\d+$/` → `/api/avatars/<key>/image`; anything else → `/avatars/avatar-01.svg`. `FALLBACK_AVATAR_URL = '/avatars/avatar-01.svg'`.
  - `Avatar.tsx`: on image `error`, swaps `src` to `FALLBACK_AVATAR_URL` once (no loop if that fails too).

- [ ] **Step 1: Write the failing tests**

```ts
test('avatarUrl serves a character through the server', () => {
  assert.equal(avatarUrl('char-40'), '/api/avatars/char-40/image')
})
test('avatarUrl falls back for a malformed character key', () => {
  assert.equal(avatarUrl('char-../x'), '/avatars/avatar-01.svg')
})
test('avatarUrl keeps original keys', () => {
  assert.equal(avatarUrl('avatar-07'), '/avatars/avatar-07.svg')
})
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd frontend && npm test`
Expected: the first test fails (`'/avatars/avatar-01.svg' !== '/api/avatars/char-40/image'`).

- [ ] **Step 3: Implement `avatarUrl`, the types, `api.avatars`, and the `onError` fallback**

- [ ] **Step 4: Run to verify they pass**

Run: `cd frontend && npm test && npm run build`
Expected: all pass; build clean.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/profiles.ts frontend/src/lib/profiles.test.ts frontend/src/lib/api.ts frontend/src/ui/Avatar.tsx
git commit -m "feat(web): resolve character avatars through the server"
```

### Task 6: Grouped avatar picker

**Files:**
- Create: `frontend/src/features/settings/AvatarPicker.tsx`
- Modify: `frontend/src/features/settings/ProfileEditor.tsx:66-86`, `frontend/tailwind.config.ts` (a picker max-height token if none fits)

**Interfaces:**
- Consumes: `api.avatars`, `AvatarCatalogue` (Task 5), `useAsyncData`, `AVATAR_KEYS`.
- Produces: `AvatarPicker({ value, onChange, name }: { value: string; onChange: (key: string) => void; name: string })`.

- [ ] **Step 1: Build `AvatarPicker`**

A `fieldset` with legend "Avatar". A scrolling region of fixed max height holds groups: "Original" first with `AVATAR_KEYS`, always rendered; then one group per series with its title as a heading and a grid of its characters (radio inputs, `sr-only`, the same ring styling as today, character name as the `Avatar` alt text and a `title` tooltip). While the catalogue loads, a single skeleton row under Original; if it fails, a one-line notice "Couldn't load the character avatars." with retry, and Original still works. A selected character that is not in the list (retired) shows as a "Current" group above Original, so editing a profile never silently drops it.

- [ ] **Step 2: Replace the fieldset in `ProfileEditor.tsx` with `<AvatarPicker value={draft.avatar} name={`${ids}-avatar`} onChange={(avatar) => setDraft({ ...draft, avatar })} />`**

- [ ] **Step 3: Build and verify classes**

Run: `cd frontend && npm run build && grep -o 'max-h-avatar-picker' dist/assets/*.css | head -1`
Expected: build clean; the grep prints the class (substitute whatever token name was added).

- [ ] **Step 4: Verify in the browser against the dev server (`npm run dev` with the API on `:8000`)**

Open Settings, edit a profile: Original group and at least one series group render; picking a character and saving shows it on the profile row; blocking `/api/avatars` in devtools leaves Original selectable and saving works; a character whose image request is blocked shows `avatar-01`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/features/settings/AvatarPicker.tsx frontend/src/features/settings/ProfileEditor.tsx frontend/tailwind.config.ts
git commit -m "feat(web): pick a character avatar grouped by series"
```
