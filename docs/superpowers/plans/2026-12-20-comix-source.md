# Comix Source Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A native `comix` source that searches comix.li, lists chapters and lists page images, so a Comix mapping downloads like any other.

**Architecture:** `app/sources/comix/` beside `mangafire/`: pure signing, decryption and parsing modules; a `keys` module that runs the site's `secure-*.js` in QuickJS to obtain the 1088-byte key material and caches it; and `ComixSource` tying them to `SiteClient`. Registered per reload like MangaFire because it takes a `waf_pass` setting.

**Tech Stack:** Python 3.12, httpx, `quickjs` (new), pytest + `httpx.MockTransport`, Alembic, React settings page.

**Spec:** `docs/superpowers/specs/2026-12-20-comix-source-design.md`. Reference implementation: `keiyoushi/extensions-source`, `src/en/comix` (`Comix.kt`, `SiteKey.kt`, `SiteKeys.kt`, `SecureKey.kt`, `Dto.kt`), versionCode 70.

## Global Constraints

- Catalogue key and `Source.site` are `"comix"`, not `"comix.li"`: the domain has already moved once, and CLAUDE.md says a native row is keyed by the source's own site.
- `domains = ("comix.li", "comix.ws", "comix.st", "comix.to")`. Base URL `https://comix.li`; mirrors tried in that order.
- API root `/api/v1`. Signed request parameter is `_`; the signature is `"<kid>~" + urlsafe_b64(no padding)(digest[:12])`; the signed text is `"z|" + canonical`.
- Encrypted answer: response header `x-enc: 3`. First two bytes big-endian `start`, `rotation = start % 1024`, payload byte `i` is XOR-ed with `mask[(rotation + i) % 1024]`, then raw deflate (`zlib.decompress(data, -15)`).
- Key material is 1088 bytes: 8 big-endian 32-bit words (inner IV), 8 words (outer IV), then a 1024-byte mask.
- Refusals (JSON body): `error == "captcha_required"` raises `ChallengeRequired`; `code in {"key_retired", "invalid_token"}` drops the key and retries once; HTTP 502 waits 5 s and retries once. Each retry happens at most once per call.
- Key read failure backs off 60 s before another attempt. Key is re-read when `x-build-id` is newer (base 36) than the cached build.
- The site's script runs in QuickJS with a 20 s time limit and a memory limit, in a fresh context per read, with no host bindings beyond the shims.
- Comments say why, never what. No hex, px or rem literals in frontend components.
- Commits: English, microcommits, explicit `git add <files>`, no assistant attribution (user's global rule overrides the default trailer).

## Review Focus

- A response whose `x-enc` is absent or not `"3"` is parsed as plain JSON, not decrypted (test in Task 6).
- Mask rotation wraps: a payload longer than 1024 bytes with `start` near 1023 decrypts correctly (Task 1).
- Query parameters named `x[]` are numbered `x[0]`, `x[1]`, in order, and sort after plain parameters of the same base (Task 1).
- `secure.js` that never defines the holder, or loops forever, ends in a named error within the time limit, not a hung worker (Task 2).
- A chapter number like `10.5` or `0` stays an exact `Decimal` and survives the round trip (Task 5).
- A chapter URL stored from `comix.to` resolves the same title id (Task 6).
- A chapter list that reports `lastPage` of 1,000,000 stops at the guard instead of holding the lease (Task 6).
- A page list with zero items raises `ChapterUnavailable`, not an empty download (Task 6).

---

### Task 1: Signing and decryption (pure)

**Files:**
- Create: `backend/app/sources/comix/__init__.py` (empty), `backend/app/sources/comix/sign.py`, `backend/app/sources/comix/crypt.py`
- Test: `backend/tests/test_comix_sign.py`, `backend/tests/test_comix_crypt.py`

**Interfaces:**
- Produces:
  - `sign.SiteKey` frozen dataclass: `kid: str`, `inner: tuple[int, ...]` (8), `outer: tuple[int, ...]` (8), `mask: bytes` (1024), `build: str | None = None`, `host: str = ""`; classmethod `SiteKey.of(kid: str, material: bytes, *, build: str | None = None, host: str = "") -> SiteKey` (raises `ValueError` unless `len(material) == 1088`).
  - `sign.canonical(path: str, params: list[tuple[str, str]]) -> str`
  - `sign.sign(key: SiteKey, path: str, params: list[tuple[str, str]]) -> str`
  - `crypt.decrypt(key: SiteKey, data: bytes) -> bytes` (raises `ValueError` if `len(data) < 2`)

- [ ] **Step 1: Write failing tests** in `test_comix_sign.py`:
  - `test_canonical_strips_api_prefix_and_drops_underscore`: `canonical("/api/v1/manga", [("_","x"),("page","2")]) == "/manga?page=2"`.
  - `test_canonical_numbers_array_params_in_order`: `[("genres_in[]","7"),("genres_in[]","3"),("page","1")]` gives `"/manga?genres_in[0]=7&genres_in[1]=3&page=1"`.
  - `test_canonical_sorts_by_base_then_nested_then_index`: `order[number]` and `order[chapter_updated_at]` sort by base `order`, then by nested text `[chapter_updated_at]` before `[number]`; a plain `page` sorts after `order` alphabetically.
  - `test_canonical_without_params_is_just_the_path`.
  - `test_sign_is_hmac_when_ivs_are_the_padded_key_states`: define in the test `state_i = _blocks(H0, key ^ ipad)` and `state_o = _blocks(H0, key ^ opad)` for a 32-byte test key (`H0` the standard SHA-256 IV, `_blocks` imported from `sign`), build `SiteKey` from them, and assert the signature's base64 part equals `hmac.new(key, ("z|"+canonical).encode(), sha256).digest()[:12]` encoded URL-safe without padding, prefixed `"<kid>~"`.
  - `test_sign_changes_when_a_parameter_changes`.
  - `test_site_key_rejects_wrong_material_length`.
  In `test_comix_crypt.py`: round-trip with a test helper that encrypts (deflate raw, XOR with the same rotation, prepend the 2-byte start); cases `start=0`, `start=1023` with a payload over 2048 bytes (wrap), and `data=b"\x00"` raises `ValueError`.

- [ ] **Step 2: Run to verify failure**: `cd backend && POSTGRES_HOST=localhost POSTGRES_PORT=5433 .venv/bin/python -m pytest tests/test_comix_sign.py tests/test_comix_crypt.py -q` → FAIL, modules missing.

- [ ] **Step 3: Implement** the signatures above. `_blocks(iv: tuple[int, ...], data: bytes) -> list[int]` runs the SHA-256 compression function over already-padded 64-byte blocks (no padding added) and returns 8 words; `_compress(iv, message) -> bytes` pads exactly as `SiteKey.kt` does (`0x80`, zero fill, 64-bit big-endian bit length of `len(message) + 64`) then calls `_blocks`. `sign` is `_compress(outer, _compress(inner, b"z|" + canonical))`. Port `canonical` from `SiteKey.kt` (`name.endsWith("[]")` numbering, sort key `(base, nested, index)`). Pure 32-bit arithmetic: mask with `0xFFFFFFFF`. Add a comment citing why the digest is truncated and why the `+64` exists.

- [ ] **Step 4: Run tests** → all pass; `.venv/bin/python -m ruff check app/ tests/` clean.

- [ ] **Step 5: Commit**: `git add backend/app/sources/comix backend/tests/test_comix_sign.py backend/tests/test_comix_crypt.py` / `git commit -m "feat(comix): port request signing and response decryption"`.

---

### Task 2: Key reader (QuickJS)

**Files:**
- Modify: `backend/pyproject.toml` (add `"quickjs>=1.19"` with a why-comment: reads a key a site's script builds; MIT)
- Create: `backend/app/sources/comix/jskey.py`
- Test: `backend/tests/test_comix_jskey.py`, `backend/tests/fixtures/comix_secure_stub.js`

**Interfaces:**
- Produces:
  - `jskey.KeyReadError(RuntimeError)`
  - `jskey.read_key(script: str, *, base_url: str, time_limit: float = 20.0, memory_limit: int = 64 * 1024 * 1024) -> tuple[str, bytes]` returning `(kid, material)`. Raises `KeyReadError` when no holder is found, the material length is not 1088, the time limit trips, or the engine fails to start.

- [ ] **Step 1: Failing tests.** The stub fixture is an ES module (ends with `export{...}`) that sets `globalThis.__h = Object.create(null)` and stores `{kid:"tst", material(){ return Uint8Array from 0..1087 mod 256 }}` under a key, then throws `TypeError` afterwards (mirrors the real script's late error). Tests: `test_reads_kid_and_material_from_null_prototype_holder` (kid `"tst"`, 1088 bytes, `material[1087] == 1087 % 256`); `test_late_script_error_does_not_lose_the_key`; `test_no_holder_raises_key_read_error`; `test_wrong_material_length_raises`; `test_runaway_script_hits_time_limit` (`while(true){}` with `time_limit=0.5` raises `KeyReadError` in under 5 s); `test_each_read_uses_a_fresh_context` (a second read of a script that would see the first's globals does not).
  Add one opt-in test `test_real_script_yields_key` marked `@pytest.mark.skipif(not os.environ.get("COMIX_SECURE_JS"))` that reads the file at that path and asserts length 1088.

- [ ] **Step 2: Run** → FAIL (module missing).

- [ ] **Step 3: Implement `read_key`.** Fresh `quickjs.Context()` per call, `set_time_limit`, `set_memory_limit`. Evaluate a shim (window, self, navigator with `appCodeName: "Mozilla"`, location built from `base_url`, empty `document`, no-op `console`, no-op `setTimeout`, a `btoa`) then `ctx.module(script)`, swallowing `JSException` from the script itself (the real script throws after the key exists) but not the time-limit error. Then run the holder search from `SecureKey.kt` (`FIND_KEY`: walk `Object.getOwnPropertyNames(globalThis)`, objects with null or `Object` prototype, entries with string `kid` and function `material`, return when `material().length === 1088`), returning `kid` and `Array.from(material)` as JSON. The shim list is the minimum that makes the real script produce the key; extend it only when `test_real_script_yields_key` fails. Comment why the script error is swallowed.

- [ ] **Step 4: Run tests** → pass. Then run once with the real script: `curl -sS -A "Mozilla/5.0" https://comix.li/ ` → find `main-*.js` → find `./secure-*.js` import → save to `$TMPDIR/secure.js`, `COMIX_SECURE_JS=$TMPDIR/secure.js .venv/bin/python -m pytest tests/test_comix_jskey.py -q` → pass.

- [ ] **Step 5: Commit**: `git add backend/pyproject.toml backend/app/sources/comix/jskey.py backend/tests/test_comix_jskey.py backend/tests/fixtures/comix_secure_stub.js` / `git commit -m "feat(comix): read the site key by running its script in QuickJS"`.

---

### Task 3: Key store (find, cache, rotate)

**Files:**
- Create: `backend/app/sources/comix/keys.py`
- Test: `backend/tests/test_comix_keys.py`

**Interfaces:**
- Consumes: `jskey.read_key`, `jskey.KeyReadError`, `sign.SiteKey`.
- Produces: `keys.KeyStore(fetch_text: Callable[[str], Awaitable[str]], base_url: Callable[[], str], *, clock: Callable[[], float] = time.monotonic)` with
  - `async current() -> SiteKey`: cached key if its `host` matches the current base host; else `await extract()`; within 60 s of a failed read raises `KeyReadError("Couldn't read the site's key, try again later")` without fetching.
  - `async retire() -> None` drops the cache.
  - `async note_build(build_id: str | None) -> None`: if newer (base 36, both parse) than the cached build, drops the cache, once per build id.
  - Extraction: GET home page, first `script[src*='/dist/main-']` (regex on HTML is fine), build id from `^main-([a-z0-9]+)-` of the file name, first `\./(secure-[\w-]+\.js)` in `main-*.js`, resolved against the main script URL, then `read_key`.
  - A single `asyncio.Lock` guards all three methods' cache access.

- [ ] **Step 1: Failing tests** with a fake `fetch_text` dict and monkeypatched `read_key`: `test_extracts_key_through_home_main_secure_chain`; `test_cached_key_is_reused`; `test_retire_forces_a_new_read`; `test_failed_read_backs_off_for_a_minute_then_retries` (fake clock); `test_newer_build_drops_the_cache_once`; `test_older_or_unparseable_build_is_ignored`; `test_missing_main_script_raises_named_error`; `test_concurrent_current_reads_once` (`asyncio.gather` of five calls, one `read_key` call).

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement** to the interface; `read_key` is called via `asyncio.to_thread` so the event loop is not blocked by the script. Comment why each failure mode raises `KeyReadError` with a message naming the step that failed.

- [ ] **Step 4: Run tests** → pass; ruff clean.

- [ ] **Step 5: Commit**: `git add backend/app/sources/comix/keys.py backend/tests/test_comix_keys.py` / `git commit -m "feat(comix): cache the site key and re-read it on rotation"`.

---

### Task 4: Live proof and fixture recording (gate)

This task decides whether the extracted key is correct. Do not start Task 5 until it passes.

**Files:**
- Create: `backend/scripts/record_comix.py` (not imported by the app), `backend/tests/fixtures/comix_search.json`, `comix_chapters.json`, `comix_pages.json`, `comix_home.html` (trimmed to the two `<script>` tags), `comix_signed_request.json`
- Test: `backend/tests/test_comix_recorded.py`

**Interfaces:**
- Consumes: `KeyStore`, `sign.sign`, `crypt.decrypt`.
- Produces: recorded, decrypted API answers used by Task 5 and 6 tests; `comix_signed_request.json` holds `{kid, path, params, signature, key_material_sha256}` for one request the live site accepted. The key material itself is not committed.

- [ ] **Step 1: Write `record_comix.py`**: builds a `KeyStore` over plain httpx, performs search (`keyword=solo`), chapters for the first hit, pages for its first chapter, each signed with `_`, prints status codes and `x-enc`, and writes the decrypted JSON bodies into the fixture files. Exits non-zero with the HTTP status and refusal body if any call is refused.

- [ ] **Step 2: Run it** against comix.li. Expected: three 200 answers, at least one with `x-enc: 3`, fixtures written. A `captcha_required` refusal means Turnstile is up: stop and tell the user, who clears it in a browser and supplies `waf_pass` (pass it to the script with `--waf-pass`). A `key_retired`/`invalid_token` refusal on the first call means the extracted key or `canonical` is wrong: debug Task 1 or 2, not the script.

- [ ] **Step 3: Write `test_comix_recorded.py`**: pins what can be checked offline, since the key itself is not committed and the live acceptance in Step 2 is the real proof: each fixture is valid JSON with `result` containing `items` (search, chapters) or `pages.items` (pages), and the trimmed home page yields a `main-*.js` path via the `KeyStore` regex.

- [ ] **Step 4: Run tests** → pass.

- [ ] **Step 5: Commit**: `git add backend/scripts/record_comix.py backend/tests/fixtures/comix_*.json backend/tests/fixtures/comix_home.html backend/tests/test_comix_recorded.py` / `git commit -m "test(comix): record live answers and prove the extracted key against the site"`.

---

### Task 5: Parsers (pure)

**Files:**
- Create: `backend/app/sources/comix/parse.py`
- Test: `backend/tests/test_comix_parse.py`

**Interfaces:**
- Produces (all pure, `SITE = "comix"`, `BASE_URL = "https://comix.li"`):
  - `parse_titles(payload: dict, titles: list[str]) -> list[Candidate]`, best score first; `source_url = BASE_URL + item["url"]` (e.g. `/title/1vj2d-dawn-of-vengeance`); `cover_url` from `poster.large` else `poster.medium`, made absolute; `chapter_count` from `latestChapter`; `year`; `alt_titles` from `altTitles`; skips items with no title or url.
  - `parse_chapters(payload: dict) -> list[ChapterRef]`: `number` is `Decimal(str(number))`; `url = BASE_URL + "/" + url.lstrip("/")`; `title` is the chapter `name` or None; `volume` is `str(volume)` when `volume > 0` else None. Skips an item whose number does not parse.
  - `has_more(payload: dict) -> bool` from `result.meta.page < result.meta.lastPage`.
  - `parse_pages(payload: dict) -> list[PageRef]` from `result.pages.items[].url`, `headers={}`.
  - `title_id(url: str) -> str`: the segment after `/title/` up to the first `-`; accepts any of the four hosts and a bare path; raises `ValueError` for anything else.
  - `chapter_id(url: str) -> str`: last path segment up to `-chapter-`.

- [ ] **Step 1: Failing tests** against the Task 4 fixtures plus small inline payloads: scores sort descending; absolute cover URL; `Decimal("10.5")` and `Decimal("0")` preserved; unparseable number skipped; `has_more` true/false; `title_id("https://comix.to/title/1vj2d-dawn-of-vengeance") == "1vj2d"` and for `.li`, `.ws`, `.st` and `"/title/1vj2d-x"`; `title_id("https://example.com/x")` raises; `chapter_id` on a real fixture chapter URL equals its numeric id.

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement** to the interface; reuse `app.text_utils.best_similarity` for scoring as `mangafire/parse.py` does. Shapes come from the recorded fixtures, not from `Dto.kt`; where they differ, the fixture wins and a comment says so.

- [ ] **Step 4: Run tests** → pass.

- [ ] **Step 5: Commit**: `git add backend/app/sources/comix/parse.py backend/tests/test_comix_parse.py` / `git commit -m "feat(comix): parse search, chapters and pages from recorded answers"`.

---

### Task 6: ComixSource

**Files:**
- Create: `backend/app/sources/comix/source.py`
- Test: `backend/tests/test_comix_source.py`

**Interfaces:**
- Consumes: `KeyStore`, `sign.sign`, `crypt.decrypt`, `parse.*`, `net.SiteClient`, `net.CatalogueRow`, `net.get_client`.
- Produces: `source.ChallengeRequired(RuntimeError)`; `source.ComixSource(Source)` with `site = "comix"`, `domains = ("comix.li", "comix.ws", "comix.st", "comix.to")`, `__init__(self, client: SiteClient | None = None, *, waf_pass: str = "", keys: KeyStore | None = None)`; `search`, `list_chapters`, `list_pages` per `Source`. Constants `API = "/api/v1"`, `CHAPTER_PAGE_SIZE = 100`, `MAX_CHAPTER_PAGES = 200`.

- [ ] **Step 1: Failing tests** with `httpx.MockTransport` and a fake `KeyStore` returning a fixed `SiteKey`:
  - `test_request_carries_signature_and_ajax_headers`: query has `_` last, equal to `sign(key, ...)`; headers `Accept: application/json`, `X-Requested-With: XMLHttpRequest`, `X-Rt: 0`.
  - `test_encrypted_answer_is_decrypted` (`x-enc: 3`) and `test_plain_answer_is_parsed_without_decrypting` (header absent, and `"2"`).
  - `test_search_returns_scored_candidates_from_fixture`.
  - `test_list_chapters_follows_pages_until_last_page` (three pages) and `test_list_chapters_stops_at_the_guard` (meta `lastPage` huge, assert requests ≤ `MAX_CHAPTER_PAGES`).
  - `test_list_chapters_accepts_comix_to_url` (title id extracted).
  - `test_list_pages_returns_urls_without_referer_header` and `test_empty_page_list_raises_chapter_unavailable`.
  - `test_key_retired_refusal_retires_key_and_retries_once` (second refusal raises); `test_captcha_required_raises_challenge_required_naming_waf_pass`; `test_502_is_retried_once` (patch the sleep); `test_build_id_header_is_passed_to_the_key_store`.
  - `test_falls_back_to_next_mirror_on_connect_error`: first host fails to connect, `.ws` answers; the request path and signature are unchanged.
  - `test_waf_pass_is_set_as_cookie`.

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement.** One `_get(path, params, referer)` does: key from the store, `sign`, send, then the refusal handling listed under Global Constraints, `note_build` on success, decrypt when `x-enc == "3"`. Order params as given and send the query in that order with `_` appended; encode with the same quoting rule as `mangafire.vrf.target`. Search uses `GET /manga?keyword=<q>&limit=28&page=1`; chapters `GET /manga/<id>/chapters?page=N&limit=100&order[number]=desc&v=0&w=0`; pages `GET /chapters/<id>?v=0&w=0`. Mirror fallback loops hosts at the transport level, because `SiteClient` owns base URL; keep it in `source.py` and comment why the signature need not change (path and query are host-independent). Error messages for refusals list causes in the order worth checking, as MangaFire's does.

- [ ] **Step 4: Run tests** → pass; ruff clean.

- [ ] **Step 5: Commit**: `git add backend/app/sources/comix/source.py backend/tests/test_comix_source.py` / `git commit -m "feat(comix): add the Comix source"`.

---

### Task 7: Registration, catalogue row, setting, settings screen

**Files:**
- Modify: `backend/app/sources/registry.py` (import; add `"comix"` to `CONFIGURED_NATIVES`; build in `_configured_natives` with `settings_store.COMIX_WAF_PASS`), `backend/app/settings_store.py` (constant `COMIX_WAF_PASS = "comix_waf_pass"`, fallback, key list), `backend/app/api/routes_settings.py` (allow-list set and `SOURCE_SETTINGS`), `backend/app/config.py` (`comix_waf_pass` default, mirroring `mangafire_waf_pass`), `frontend/src/features/settings/SettingsPage.tsx` (a Comix card beside MangaFire, same primitives and tokens), `frontend/src` settings type if one declares `mangafire_waf_pass`
- Create: `backend/alembic/versions/0034_comix_site.py`
- Test: `backend/tests/test_source_registry.py` (extend), `backend/tests/test_comix_registry.py`

**Interfaces:**
- Consumes: `ComixSource(waf_pass=...)`.
- Produces: catalogue row `key='comix'`, `name='Comix'`, `template='native'`, `base_url='https://comix.li'`, `lang='en'`, `nsfw=true`, rate limit `{"permits": 2, "period_seconds": 1}`, `version='1.0.0'`, `hand_ported=true`; no `source_pref` row (off until a person enables it), same reasoning as `0015`.

- [ ] **Step 1: Failing tests:** `native_keys()` contains `"comix"`; `_configured_natives` returns a `ComixSource` whose cookie jar holds the stored `waf_pass`; the migration upgrades and downgrades cleanly on the test database (follow how `0015` is covered, if it is; otherwise assert the row exists after the session fixture migrates); `PUT /api/settings` accepts `comix_waf_pass` and a source reload is triggered.

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implement** the listed edits. Migration revision `0034_comix_site`, `down_revision = "0033_profiles"`, modelled on `0015` (insert with `on conflict (key) do nothing`; delete in downgrade). Frontend card: status label "Cookie set" / "Cookie not set", help text says it is usually unnecessary.

- [ ] **Step 4: Verify:** backend suite with the throwaway Postgres (`docker start manga-pg-dev` or the container from CLAUDE.md); `cd frontend && npm run build`; then `grep -c "comix_waf_pass" frontend/dist/assets/*.js` ≥ 1 (the built bundle, per CLAUDE.md, not the source).

- [ ] **Step 5: Commit** in two commits: backend (`git add` the Python files and migration; `feat(comix): register the source and seed its catalogue row`) and frontend (`feat(settings): add the Comix cookie field`).

---

### Task 8: Image, docs, end-to-end check

**Files:**
- Modify: `docs/features.md`, `docs/configuration.md` (Comix `waf_pass` row beside MangaFire's), `docs/superpowers/specs/2026-09-15-tachiyomi-extension-port-design.md` (correct the "scrambled images" claim in the table and the "deferred" paragraph, pointing to the new design), `backend/Dockerfile` only if `quickjs` has no wheel for the image's platform

**Interfaces:** none.

- [ ] **Step 1: Check the wheel:** `docker compose build api` succeeds and `docker compose run --rm api python -c "import quickjs; print(quickjs.Context().eval('1+1'))"` prints `2`. If the build needs a compiler, add the minimal build step in the Dockerfile with a why-comment rather than switching the base image.

- [ ] **Step 2: Docs edits** as listed. State plainly in `features.md` that Comix needs Turnstile cleared by a person only when the site raises it.

- [ ] **Step 3: End to end** on a rebuilt stack: `docker compose build api && docker compose up -d --force-recreate api worker worker-download && docker compose ps`; enable Comix on the sources screen; run a search from a mapping that Comix holds; read one chapter's page list through the API. Expected: candidates with covers, a chapter list, page URLs that return image bytes. Report any step not run.

- [ ] **Step 4: Commit:** `git add docs backend/Dockerfile` (the Dockerfile only if changed) / `git commit -m "docs: document the Comix source and correct the port design"`.

---

## Self-review notes

- Spec coverage: signing (T1), decryption (T1), key read and rotation (T2, T3), refusals and `waf_pass` (T6, T7), mirrors and `comix.to` (T5, T6), registration and catalogue (T7), `quickjs` dependency and image (T2, T8), non-goals untouched. Risk "key correctness only provable live" is Task 4's gate.
- One deliberate deviation from the design doc: `site = "comix"`, not `"comix.li"`, per Global Constraints.
