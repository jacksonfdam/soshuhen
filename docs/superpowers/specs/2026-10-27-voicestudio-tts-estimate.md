# VoiceStudio read-aloud: feasibility estimate

Status: estimate only, nothing built. Date: 2026-10-27.

The question: can Soshuhen use [VoiceStudio](https://github.com/debpalash/VoiceStudio), already
installed on this Mac, to read the light novels aloud? VoiceStudio was read at `main` on
2026-10-27 (app version 0.5.7 installed locally). Soshuhen was read at `8820d63`.

## Summary

**Yes, it is feasible.** VoiceStudio is not UI-only: its backend is a FastAPI server on
`127.0.0.1:3900` with an OpenAI-compatible `POST /v1/audio/speech`, a streaming `WS /ws/tts`, and a
chapterised audiobook renderer (`POST /longform/render`, M4B or MP3 out). Soshuhen can call it over
HTTP like any other edge service. The one hard constraint is that **VoiceStudio has to keep running
natively on macOS**: Linux containers cannot use the Apple GPU, so it cannot join the compose stack.

| Option | What it is | Size | Verdict |
|---|---|---|---|
| (d1) Web Speech API in the web reader | Browser's own voices, no new service | 2 days | **Do first**; builds the player every other option reuses |
| (d2) Android `TextToSpeech` in the app | On-device voices, offline | 3 days | **Do second**; the only option that works away from the Mac |
| (a) VoiceStudio on demand in the web reader | `api` proxies paragraph audio from VoiceStudio | 4–5 days on top of (d1) | Worth it **if** warm speed on the M3 Pro is good enough (not yet measured) |
| (c) Android over the same `api` stream | (a)'s endpoint, played by Media3 | 2–3 days on top of (a) and (d2) | Optional voice for (d2), only on the home network |
| (b) Pre-rendered audiobooks | A job renders a volume to M4B next to the EPUB | 8–10 days, plus 3–4 for an Android player | Last, and only if offline listening in VoiceStudio's voice matters |

Recommended order: **(d1) → measure → (d2) → (a) → (c)**, and (b) only on a clear yes.

## VoiceStudio, as read from the repository

### What it wraps

The default engine is **OmniVoice** (`k2-fsa/OmniVoice`, 2.4 GB, "600+ languages, zero-shot"), so
English, Portuguese and Japanese are all covered by the default model. Optional engines in
`backend/config/models.yaml`: VoxCPM2 (30 languages), CosyVoice 3, MOSS-TTS-Nano (20 languages,
CPU-realtime), KittenTTS (English), GPT-SoVITS, and on Apple Silicon only, through `mlx-audio`:
Kokoro-82M, Chatterbox, CSM-1B, Qwen3-TTS, Dia, OuteTTS, MeloTTS English. It also does voice cloning
from a reference clip and "voice design" from a description.

### API surface (`backend/api/routers/`)

- `POST /v1/audio/speech` (`openai_compat.py`). OpenAI shape: `model`, `input` (**max 4096
  characters**), `voice`, `response_format` (`mp3|opus|aac|flac|wav|pcm`), `speed`, plus extensions:
  `language`, `seed`, `instruct`, `chunk_duration`, `chunk_threshold`. `voice` resolves a voice
  profile by id or unique name; OpenAI names (`alloy`, …) map to the engine default.
  `stream_format: audio|sse` exists, but the audio is **generated in full first and then chunked**
  onto the wire — it is not incremental.
- `WS /ws/tts` (`tts_stream.py`). Send `{"text", "voice", "engine", …}`, receive binary PCM16 24 kHz
  mono chunks as they are generated, then `{"type":"done","rtf":…}`. This is the low-latency path.
- `GET /v1/audio/voices`, `GET /v1/models`, `GET /engines/tts` for discovery.
- `POST /audiobook` (script text) and `POST /longform/render` (a plan of chapters → spans) in
  `audiobook.py`. Server-side chunking, per-chapter resume, loudness mastering, cover and tags,
  a `lexicon` `{word: respelling}` applied before synthesis, multi-voice cast maps. Progress is SSE;
  the final event is `{"type":"done","output":"<job_type>_<id>.m4b",…}`, written to VoiceStudio's
  own `OUTPUTS_DIR`. **How a remote client downloads that file was not found** in the routers read;
  to verify before building (b).
- Text normalisation (numbers, abbreviations) runs on every request (`normalize_for_tts`).

### Auth and reachability (`docs/api-auth.md`)

Loopback-only and unauthenticated by default. Non-loopback callers need `OMNIVOICE_API_KEY` (bearer)
or a CIDR in `OMNIVOICE_TRUSTED_NETWORKS`. Soshuhen's `api` would call
`http://host.docker.internal:3900`. Docker Desktop normally forwards that to the host as a loopback
connection, which would need no key; **not verified**, and if it arrives from `192.168.65.x` instead,
the trusted-networks variable covers it.

### Hardware and speed

- Apple Silicon runs through MPS/MLX, **one generation at a time by design**
  (`docs/performance.md`). CPU is "~2x slower than MPS".
- `docs/install/docker.md`: "Linux containers cannot use an Apple GPU through MPS or MLX." VoiceStudio
  must stay the native app.
- `docs/benchmarks.md` has **no measured rows yet**. No published real-time factor exists for any
  engine on any Mac.
- The only local data point is the install test in `~/Library/Application Support/OmniVoice/`:
  2.3 s of audio, 21.3 s synthesis plus 8.1 s watermarking. That was a **cold** first generation
  (sidecar spawn, weight load) and says little about warm speed.
- OmniVoice runs in a sidecar that is **reaped after 300 s idle**; the next request pays the cold
  start again.
- An invisible AudioSeal watermark is **on by default** (`watermark.invisible`), and cost 8 s in that
  sample. It can be switched off with `POST /watermark/settings`.

### Licences

- VoiceStudio itself: AGPL-3.0. Soshuhen only calls it over HTTP and ships none of its code, so the
  AGPL places no obligation on Soshuhen.
- OmniVoice weights: **CC-BY-NC** (plus Higgs Audio 2 and Llama 3 tokenizer terms), per
  `backend/config/model_licenses.json`. Personal listening to books the user owns is non-commercial;
  sharing the generated audio is not covered.
- Kokoro-82M: Apache-2.0. KittenTTS: Apache-2.0. Both "unreviewed" in VoiceStudio's own inventory.

## The local install

- `/Applications/VoiceStudio.app`, Electron, version 0.5.7. Not Docker, not a checkout.
- Data in `~/Library/Application Support/OmniVoice/` (SQLite `omnivoice.db`, `voices/`, `outputs/`,
  `prefs.json`); runtime in `~/Library/Application Support/VoiceStudio/runtime/` (1.8 GB).
- Installed models: `k2-fsa/OmniVoice` (active TTS), faster-whisper large-v3, sherpa whisper-tiny and
  Parakeet (dictation), NLLB-200 (translation). No Kokoro, no MLX TTS.
- One voice profile: the bundled `Demo Voice` (English).
- **The app was not running**, nothing listened on `:3900`, so no probe or sample synthesis was made.
- Hardware: Apple M3 Pro, 36 GB unified memory. Comfortable for OmniVoice next to the compose stack.

## How Soshuhen holds prose today

- Library: 32 EPUBs, 196 MB — 26 light-novel volumes (`volume.edition = 'light'`) and 6 web-novel
  chapters. Measured with `epub_text` in the `api` container: **1.50 M words, median 56,700 per
  volume, largest 67,300**.
- At a narration pace of ~150 words a minute that is **~6.3 hours of audio per volume** and
  **~167 hours for the library**.
- `app/reader/epub_text.py` turns an EPUB into spine sections and allowlisted HTML. It has no
  plain-text-per-paragraph output yet; any TTS option needs one (small: walk the same tree, emit `p`
  and heading text).
- Web reader: `frontend/src/features/prose-reader/` renders sections as HTML into one scrolling
  column; position is `(section, fraction)` saved through `PUT /api/reader/.../position`.
- Android reader: `mobile/shared/.../reader/ProseReaderScreen.kt` renders natively in Compose; the
  position is `(section, block, offset)` — already the unit a TTS engine wants.
- Compose: `api` mounts `/manga` **read-only** and shares `reader-cache` with `worker-download`;
  only `worker-download` writes the library. Lanes are `fetch` and `download`.
- Komga has no audio playback. Nothing in the stack serves audio today.

## The options

### (d1) Web Speech API in the web reader — 2 days

`speechSynthesis` speaks with the browser's voices (on macOS, the system voices, including the
downloadable "Enhanced/Premium" ones). No backend change.

Pieces:
- A `useReadAloud` hook in `prose-reader/`: split the rendered column into utterances (paragraph,
  then sentence for long ones), queue them, highlight the current paragraph, follow it with
  `scrollToPlace`, save position through the existing debounce.
- Controls in the reader chrome: play/pause, previous/next paragraph, rate, voice picker; voice and
  rate saved per device (`localStorage`, since voices differ per browser).

Risks: voice quality varies by browser; Chrome has a long-standing habit of stopping utterances
after ~15 s, which sentence-sized utterances avoid; nothing speaks with the screen locked on a phone.

### (d2) Android `TextToSpeech` — 3 days

Pieces:
- One utterance per block from `ProseReaderViewModel`, `onRangeStart` for word highlight, position
  advanced as blocks finish.
- A foreground `MediaSessionService` so listening continues with the screen off, with lock-screen
  controls. This is most of the effort.
- Voice/rate in `ProseSettings`.

Risks: Google's on-device voices are decent in English and Portuguese; quality differs by phone.
Offline, free, and independent of the Mac — the only option here that works on a commute.

### (a) VoiceStudio on demand in the web reader — 4–5 days on top of (d1)

Pieces:
- `backend/app/tts/voicestudio.py`, a pure edge client like `komga/`: `speech(text, voice, language,
  seed) -> bytes`, `voices()`, `health()`. Recorded-fixture tests.
- Settings: `voicestudio_url` (default `http://host.docker.internal:3900`), voice profile, engine,
  optional API key; a health line on the settings screen.
- `epub_text.paragraphs(path, section)` returning plain text blocks.
- `GET /api/reader/prose/{kind}/{id}/sections/{s}/speech/{p}` in `routes_reader.py`: text of
  paragraph `p`, the series lexicon applied, `POST /v1/audio/speech` as MP3, cached in
  `reader-cache` keyed on `(book mtime, section, paragraph, voice, seed)`.
- The (d1) player gains a second engine: it fetches paragraph audio, plays it in `<audio>`, and
  prefetches the next two or three.
- A per-series pronunciation lexicon (see risks), stored in Soshuhen.

Risks:
- **Speed is the deciding unknown.** A ~100-word paragraph is ~40 s of audio. To play without gaps,
  the next paragraph must render while the current one plays, so warm RTF must be comfortably
  below 1 (≤ 0.5 to absorb long paragraphs). Unmeasured on this Mac.
- **Cold starts.** Pausing more than 5 minutes lets VoiceStudio reap its sidecar; resuming pays the
  cold start (~20–30 s in the one sample).
- **The app must be open.** VoiceStudio is a desktop app; whether its bundled backend can run
  headless from `runtime/` is unverified.
- `/v1/audio/speech` is not incremental; latency per request is the full render of that paragraph.
  `WS /ws/tts` would cut first-audio latency but means proxying a WebSocket through `api`; leave it
  for later.

### (b) Pre-rendered audiobooks — 8–10 days, plus 3–4 for an Android player

Pieces:
- A third lane, `tts`, concurrency 1, in its own container with `/manga` read-write. Not the
  download lane: a volume holds the Mac's GPU for hours and would starve downloads, which is the
  reason the lanes were split.
- One job per EPUB section, not per volume, for the same reason batching exists: a single job for a
  six-hour render would hold one lease for hours and fail all or nothing. A final `audiobook_assemble`
  job concatenates sections into an M4B with chapter marks (ffmpeg in the image), or uses
  VoiceStudio's `/longform/render` once its output can be fetched over HTTP.
- `audiobook` state per volume/chapter (migration), progress over the existing `pg_notify` → SSE.
- "Make audiobook" on the series screen, with an explicit range — the same deliberate stop as
  downloads, because a render costs hours of machine time.
- Serving: an `api` route with HTTP `Range` for `<audio>` in the web reader, and Media3 on Android
  with download-for-offline. **Alternative: add Audiobookshelf to compose** and point it at the
  folder; it serves M4B with chapters and has its own Android app, which removes the Android player
  work but adds a service and a second library to keep in step.

Risks:
- **Machine time.** ~6.3 h of audio per volume × RTF. At RTF 0.5 that is ~3 h per volume and ~80 h
  for the library, with the Mac awake and VoiceStudio open throughout.
- **Storage.** 167 h of mono speech is ~3.6 GB at 48 kbps AAC, ~4.8 GB at 64 kbps MP3 — twenty times
  the EPUBs, but small for the disk.
- Re-rendering a volume (new voice, fixed lexicon) repeats all of that.

### (c) Android: `api` stream vs on-device

Streaming (a)'s endpoint into Media3 is 2–3 days once (a) and the (d2) service exist, and gives the
same voice on phone and web. It only works where the phone reaches the Mac and VoiceStudio is up.
On-device `TextToSpeech` (d2) is cheaper and works everywhere; the VoiceStudio voice is best offered
as a second engine inside it, not as a replacement.

## Cross-cutting risks

- **GPU in Docker on macOS.** Not possible. VoiceStudio stays native; Soshuhen calls it across the
  Docker boundary. Its own Docker image would run on CPU and should not be used here.
- **Generation speed against reading speed.** See (a). Measure before building (a) or (b).
- **Voice consistency across chunks.** Zero-shot OmniVoice without a reference clip can drift
  between requests. Use a voice profile with a reference clip and transcript, and a fixed `seed`
  (profiles remember one). Paragraph-sized requests are more exposed to drift than VoiceStudio's
  own chapter renderer, which chunks internally with shared settings.
- **Japanese names read in English.** Names like *Ryuunosuke* or honorifics like *-senpai* will be
  read by English letter-to-sound rules. VoiceStudio's audiobook API takes a `lexicon`
  `{word: respelling}`; `/v1/audio/speech` does not, so Soshuhen should keep a per-series lexicon and
  apply it before sending (it also has a `pronunciation_entries` table, whose reach was not checked).
  Passing `language: "en"` stops the model guessing Japanese for a whole sentence because of one name.
- **Watermark.** On by default; switch off for personal listening to save time per request.
- **One generation at a time.** Web and Android listening at once, or a render job plus live
  listening, queue behind each other on the Mac.

## Recommended order

1. **(d1) Web Speech in the web reader.** Two days, no dependency, and it builds the player,
   paragraph splitting, highlighting and position-following that (a) reuses unchanged.
2. **Measure VoiceStudio on this Mac.** With the app open: one voice profile with a reference clip,
   watermark off, ten ~100-word paragraphs through `/v1/audio/speech`, warm RTF from timings. Half an
   hour. Decides (a) and (b).
3. **(d2) Android `TextToSpeech`** with background playback.
4. **(a)** if warm RTF ≤ ~0.5, as a second engine in the (d1) player.
5. **(c)** as a second engine in (d2), if the phone is mostly used at home.
6. **(b)** only if listening offline in the VoiceStudio voice is wanted, after step 2's numbers show
   the machine time is acceptable.

## Open questions for the user

1. Where do you want to listen: at the Mac, on the phone at home, or on the phone away from home?
   Away from home rules out (a) and (c) and points at (d2) or (b).
2. Is the system/browser voice acceptable to start with, or is the VoiceStudio voice the point?
3. May I start VoiceStudio and run the speed test in step 2 (no model downloads; uses the installed
   OmniVoice and creates one voice profile)?
4. Which voice: the bundled demo voice, a designed one, or a clip you supply?
5. What language are the books in — all English translations, or some Portuguese or Japanese?
6. Are you happy to switch VoiceStudio's invisible watermark off?
7. For (b): serve audiobooks from Soshuhen itself, or add Audiobookshelf to the stack?
