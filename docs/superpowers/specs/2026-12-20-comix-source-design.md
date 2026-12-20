# Comix source (comix.li)

Date: 2026-12-20. Supersedes the "deferred" note in
`2026-09-15-tachiyomi-extension-port-design.md`.

## Intent

Comix moved from comix.to to comix.li and the repository has no source for it. Add one, so a mapping
can point at Comix and its chapters download like any other site's. The reference is the upstream
Tachiyomi extension (`keiyoushi/extensions-source`, `src/en/comix`, versionCode 70).

## What the site actually does

The earlier spec called Comix a "cipher and a descrambler" for scrambled images. That is wrong. Read
from upstream and checked against the live site on 2026-12-20:

- **Page image URLs are plain.** Nothing is descrambled.
- **Requests are signed.** Each API call carries `_=<kid>~<sig>`. The signature is SHA-256 with the
  two 8-word IVs taken from the key material instead of the standard ones (inner pass, then outer
  pass), over `"z|" + canonical(path, query)`, truncated to 12 bytes, URL-safe base64. `canonical`
  strips `/api/v1`, drops `_`, and sorts parameters, numbering `name[]` entries.
- **Responses may be encrypted.** When `x-enc: 3`, the first two bytes pick a rotation into a
  1024-byte mask, the rest is XOR-ed with it, then raw-deflate decoded.
- **The key is not a literal.** The 1088 bytes (32 IV bytes, 32 IV bytes, 1024 mask) are produced by
  `secure-*.js`, a 212 KB virtual-machine-obfuscated module named by `main-*.js`, which the home
  page names. It rotates per site build. Upstream runs it in a WebView and reads
  `{kid, material()}` off a null-prototype global holder.
- **Refusals** are JSON: `captcha_required` (Turnstile, cleared by a person, yields `waf_pass`),
  `key_retired` / `invalid_token` (re-read the key, once), and 502 (wait, once).
- **Mirrors:** comix.li, comix.ws, comix.st; upstream falls back across them per request.

## Spike result (throwaway, not kept)

`quickjs` (PyPI) loads `secure-*.js` as a module and, after minimal `window`, `navigator`, `location`,
`btoa` shims, upstream's own finder returns `kid=s3e` and a 1088-byte array. The module then throws
later (`TypeError: not a function`), after the key already exists, so the finder has to run
regardless of that error. Whether the bytes are *correct* is not yet proven: the first test is
decrypting a live `x-enc: 3` response with them.

## Goals

- A native `Source` for comix.li: `search`, `list_chapters`, `list_pages`, in the shape of
  `sources/mangafire/`.
- Signing, decryption and the key read each behind their own module, tested from recorded fixtures
  with no network, matching the "pure at the edges" rule.
- A key that survives rotation: cached per site build, dropped and re-read on `key_retired` /
  `invalid_token`, and re-read when a response's `x-build-id` is newer.
- A clear named error when the site raises its Turnstile check, with `waf_pass` as a setting,
  exactly as MangaFire does.
- Mirror fallback across the three hosts.

## Non-goals

- Solving Turnstile. A person clears it in a browser and pastes the cookie.
- Upstream's filters, content-rating and blocked-genre preferences, deduplication, blocked groups,
  related titles, deep links. This pipeline needs search, chapters and pages only.
- A JavaScript runtime anywhere except this one key read.

## Anti-goals

- A key read that silently yields wrong bytes. Signatures would then be refused with an error that
  looks like a stale key; the failure must say which it was.
- Executing the site's script with network or filesystem reach. The engine gets no host bindings
  beyond the shims.

## Constraints

- The host has no Node; the stack is Python containers. Hence an embedded engine.
- The script is untrusted third-party code. It runs in QuickJS with a time limit and a memory
  limit, in a throwaway context, and is never evaluated in the API or worker's own interpreter.
- Credentials and cookies follow the existing settings store, as `waf_pass` does for MangaFire.
- Every contract here was read from the extension's source and observed on the site, not recalled.

## Approaches considered

1. **Embedded QuickJS (chosen).** Run `secure-*.js` with shims, read the key. One small
   wheel, no browser, deterministic, testable with a saved copy of the script.
2. **Node in the image.** Same idea, bigger image, a subprocess boundary. Rejected for weight.
3. **Paste the key as a setting.** No engine, but the key rotates with site builds, so it would go
   stale and need a person each time. Kept only as the documented fallback if QuickJS stops
   working against a future build.

Reimplementing the VM statically was not considered: the obfuscation is rebuilt per site build.

## Design

Package `backend/app/sources/comix/`, beside `mangafire/`:

- `sign.py`: the SHA-256 variant and `canonical()`. Pure.
- `crypt.py`: `decrypt(data, mask)`. Pure.
- `keys.py`: finds `main-*.js` in the home page, the `secure-*.js` import in it, runs the script in
  QuickJS, returns a `SiteKey(kid, inner, outer, mask, build, host)`. Owns the cache, the lock, the
  one-minute back-off after a failed read, and invalidation.
- `parse.py`: API JSON to `Candidate`, `ChapterRef`, `PageRef`. Pure.
- `source.py`: `ComixSource(Source)`, `site = "comix"` (not the domain, which has already moved once), domains for all three mirrors plus
  `comix.to`, so an existing mapping that holds an old URL still resolves.

Registration: built per reload like MangaFire, because it takes `waf_pass`; added to
`CONFIGURED_NATIVES`. Catalogue row for the native source and a settings key for `waf_pass`
follow whatever MangaFire needed; the builder confirms from `0014` and the settings store.

`quickjs` goes in `backend/pyproject.toml` and the image.

## Left to the builder

- The exact shim list, found by running against a saved copy of the script until the finder
  succeeds; no more than needed.
- Memory and time limits for the engine.
- Fixtures: a saved home page, `main-*.js` excerpt, `secure-*.js`, one signed request, one
  encrypted response and its decrypted JSON, plus search / chapters / pages answers.
- Whether the post-key `TypeError` matters (likely not) and a one-line comment saying why.
- Chapter dedupe by number: upstream's rule is official first, then votes, then newest id. Port it
  only if duplicate chapters show up in real answers.
- Page `alt` hosts on images: port only if the real answers carry them.

## Risks

- The site changes its bundle layout. Mitigation: every step fails with a named error, and the
  paste-the-key setting is the escape hatch.
- Correctness of the extracted key is proven only against a live response. That check is the
  builder's first task and the plan's gate.
- Upstream hub (mycomix.info) lists current mirrors; this design hard-codes three and leaves the
  hub unused.
