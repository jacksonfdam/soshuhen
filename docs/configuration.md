# Configuration

## Before you start

You need Docker with Compose, and about 2 GB of disk for the images. The library itself grows
with what you download.

## First run

```bash
cp .env.example .env
docker compose up -d
```

Give it a minute on the first start — Komga builds its database, and the images are compiled.

Then:

- **Soshuhen** at http://localhost:8080
- **Komga** at http://localhost:25600

Open Settings, connect your lists, press **Sync now**, then work through the Review queue.
Nothing downloads until you ask.

## Environment

Everything is configured in `.env`. Only the database and library settings are required to start;
the rest unlock features as you fill them in.

### Database

| Variable | What it does |
|---|---|
| `POSTGRES_USER` / `POSTGRES_PASSWORD` | The account Compose creates and the application connects with |
| `POSTGRES_DB` | The database name. Default `manga` |
| `POSTGRES_HOST` / `POSTGRES_PORT` | Where to reach it. Leave as `postgres` and `5432` inside Compose |

Compose creates the database from these on first start, and the application reads the same four to
build its connection string, so changing one after the volume exists changes only the second half
and the application can no longer connect. Change them before the first `docker compose up`, or
remove the `postgres` volume and start again.

### Library and ownership

| Variable | What it does |
|---|---|
| `LIBRARY_PATH_HOST` | Where chapters are written on your machine. Defaults to `./data/manga` — **set an absolute path**, see below |
| `LIBRARY_PATH` | Where that folder appears inside the containers. Leave as `/manga` |
| `PUID` / `PGID` | Your user and group, from `id -u` and `id -g` |
| `TZ` | Your timezone, used for schedules |

`PUID` and `PGID` apply to the worker, which is the only service that writes to the library.
Komga runs as the user its own image defines — **do not override it**, or it cannot write its own
configuration and restarts in a loop.

### Downloads

| Variable | What it does |
|---|---|
| `DOWNLOAD_CONCURRENCY` | How many downloads run at once. Default 3 |

Both this and the batch size can be changed later in Settings without editing `.env`.

Downloading is Python end to end — pages are fetched, verified to be images, and written into a CBZ
by this application. There is no external downloader binary and no `downloader_binary` setting; if
you are reading an older `.env`, that line does nothing.

### Settings that are not environment variables

These live in the database and are edited in Settings, because they change without a redeploy.

| Setting | What it does |
|---|---|
| Komga address | Where Komga answers **in a browser**, used to link a chapter into its reader. Not the address the worker uses — that one names a container and means nothing outside the compose network. Empty by default, and the series screen offers no reader links while it is. |
| MangaFire `waf_pass` | Usually unnecessary. The site sits behind Cloudflare, which FlareSolverr clears on its own. Fill this in only if the site raises its own challenge, which a person clears in a browser before copying the cookie here. |
| Comix `waf_pass` | Usually unnecessary. Comix raises a check of its own now and then, which a person clears in a browser on comix.li before copying the cookie here. A search or download that stops with a message saying Comix raised its own check is the sign. With the cookie set, chapter lists are fetched without the pause the source otherwise leaves between pages. |
| Sources | Which of the catalogued sites are searched. See [features](features.md#settings). |

### Komga

| Variable | What it does |
|---|---|
| `KOMGA_URL` | Where Komga lives. Leave as the default inside Compose |
| `KOMGA_API_KEY` | An API key from Komga: Settings, Account, API keys |
| `KOMGA_USER` / `KOMGA_PASS` | Only needed once, to create the first Komga account |
| `KOMGA_LIBRARY_NAME` | The library name Soshuhen creates. Default `Manga` |

One variable belongs to nothing in Compose:

| | |
|---|---|
| `SOSHUHEN_API_URL` | Where the MCP server reaches the API. Default `http://localhost:8080`. See [mcp.md](mcp.md) |

On a brand-new Komga there is no account yet, so no API key can exist. Fill in `KOMGA_USER` and
`KOMGA_PASS` and Soshuhen creates the first administrator for you on startup, then creates the
library. After that, generate an API key and use it — it can be revoked on its own.

### Reading lists

Register an application with each service you want to connect, then set its credentials here.

| Service | Register at | Redirect URL to enter there |
|---|---|---|
| MyAnimeList | https://myanimelist.net/apiconfig | `http://localhost:8080/api/auth/mal/callback` |
| AniList | https://anilist.co/settings/developer | `http://localhost:8080/api/auth/anilist/callback` |

```
MAL_CLIENT_ID=
MAL_CLIENT_SECRET=
ANILIST_CLIENT_ID=
ANILIST_CLIENT_SECRET=
```

**The redirect URL must match exactly**, character for character. A trailing slash, `https`
instead of `http`, `127.0.0.1` instead of `localhost`, or a different port will all be rejected —
usually with a message about the client being invalid, which does not mention the redirect at all.

If you reach Soshuhen at a different address, set `PUBLIC_BASE_URL` to it. Redirect URLs are
built from that value, and it must agree with what you registered.

Once the stack is running, go to Settings and press Connect for each service. You approve on
their site; Soshuhen only ever stores the resulting token.

### MangaBaka (optional)

```
MANGABAKA_TOKEN=
```

An API key from your MangaBaka account settings, used to read your library there and to write
status and progress back to it. MangaBaka grants this key full access to your account — it is not
scoped to the library — so treat it with more care than the others: it belongs only in `.env`, it
is never written to the database, and revoking it is the first response to anything suspicious.

Leave it empty and MangaBaka is simply absent. Nothing is read and nothing is written; the other
lists are unaffected.

### MangaDex (optional)

```
MANGADEX_CLIENT_ID=
MANGADEX_CLIENT_SECRET=
MANGADEX_USERNAME=
MANGADEX_PASSWORD=
```

Searching and listing chapters works without any of this, and MangaDex caches anonymous requests
but not authenticated ones — so signing in makes searches *slower*. Leave these empty unless your
account needs to see titles that are otherwise restricted.

### J-Novel Club (optional)

```
JNC_LOGIN=
JNC_PASSWORD=
```

Your J-Novel Club email and password. With both set, Soshuhen signs in and renews the token on its
own, and the J-Novel Club card in Settings shows "Signed in from .env" with nothing to change. Leave
them empty to sign in from that card instead, which stores only the token, never the password, and
asks again when it lapses after up to 14 days. Search works without either; downloading parts needs
a Premium membership.

### Comick (optional)

```
COMICK_API_URL=
```

A second chapter source, self-hosted beside the rest of the stack and enabled in Settings. The
default points at the bundled `comick` service and is what Compose uses when the variable is empty,
so set it only to reach an instance running elsewhere.

The bundled service sits behind a Compose profile and does not start on its own. The upstream ships
no Dockerfile, so the recipe in `docker-compose.yml` builds it from source, and nobody sourcing
chapters from MangaDex alone should pay for that compile:

```bash
docker compose --profile comick up -d
```

### FlareSolverr (optional)

```
FLARESOLVERR_URL=
```

Some Madara and Keyoapp sites sit behind a Cloudflare challenge; the worker clears it once per host
through FlareSolverr and reuses the cookies it returns for every later request, page images
included. Leave this empty unless a source you use needs it — most catalogue sites do not, and a
headless-Chrome image is several hundred megabytes nobody else should have to pull.

It is not started by `docker compose up -d`. Bring it up first, then point the worker at it:

```bash
docker compose --profile flaresolverr up -d
```

```
FLARESOLVERR_URL=http://flaresolverr:8191
```

With the variable empty, a site that needs a challenge solved fails clearly, saying so — it does
not look like the site itself being unreachable.

### Narrator (optional)

```
NARRATOR_URL=
```

Reads the lettering of a comic page so the reader can [speak it](features.md#having-a-chapter-read-to-you).
Leave this empty unless you want that: with it empty the reader shows no Read aloud button, and
nothing else about Soshuhen changes.

It is not started by `docker compose up -d`. Build and start it, then point the api at it and
recreate the api:

```bash
docker compose --profile narrator up -d --build
```

```
NARRATOR_URL=http://narrator:8000
```

```bash
docker compose up -d --force-recreate api
```

The first build installs a text recognition engine and its models, a few hundred megabytes; nothing
is downloaded after that. A page takes about a second on a laptop CPU, and no GPU is used.

The service is given as little as it can run on. It has no volume, a read-only filesystem, no
privileges, and sits on a network of its own with no route off the host, shared only with the api.
That last part is deliberate: the engine's runtime (ONNX Runtime) reports usage to its vendor by
default. The service switches that off, and the network is what makes it a fact rather than a
setting.

To turn narration off again, empty the variable and recreate the api. Nothing is stored, so nothing
is left behind.

## Reading on your phone

Komga on port 25600 is what your reader connects to. Install any Komga-compatible reader, point
it at your machine's address, and sign in with your Komga account.

Progress meets in your lists rather than syncing everywhere at once:

- What you finish in Soshuhen's reader moves your lists forward, and marks the book read in Komga
  when Komga has indexed it.
- What Komga records as read reaches your lists through `progress_push`, hourly.
- When Komga indexes a series, every book at or below your list progress is marked read in it, so a
  chapter read in Soshuhen before Komga had it, or read in an app that tracks to your lists, does not
  stay unread there.

## The reader cache

Pages of a chapter you read before it was downloaded wait in the `reader-cache` volume until every
page has loaded, then become the chapter's archive and are removed. A chapter left half read keeps
its pages for a week.

`READER_CACHE_PATH` names the directory inside the containers, `/reader-cache` by default. `api`
runs as `PUID:PGID` because `worker-download` deletes what it wrote.

## Profiles

One installation can serve a household. Each profile has its own list accounts, its own library
(the series its own lists hold), reading positions, bookmarks, reading history and which
notifications it has read. Files, mappings, downloads and settings are shared, so a series two
people read is downloaded once.

- **The managing profile** is the one the upgrade created, named `Me`. The web interface acts as it
  and its library shows every series on the server (`GET /api/series?scope=all`), each one only
  someone else follows marked with their avatar. It confirms mappings, chooses downloads and owns
  Komga, anime suggestions and the J-Novel Club sign-in. The `MANGABAKA_TOKEN` in `.env` is its key.
- **Other profiles** are managed in Settings, under Profiles: add one with a name, an avatar and an
  optional PIN, rename it, change or remove its PIN, reorder the list, or delete it. Its
  **Accounts** button connects its MyAnimeList or AniList account — the sign-in happens in your
  browser, so sign in as that person — stores its MangaBaka key, and queues a sync. The redirect URL
  registered with each service does not change. Scripts can do the same through `/api/profiles`,
  `GET /api/auth/{provider}/start?profile_id=<id>` and
  `PUT /api/profiles/<id>/credentials/mangabaka`.
- **A client names its profile** with the header `X-Soshuhen-Profile: <id>`. No header means the
  managing profile, which is why the web interface and the MCP server work unchanged. An id that
  names no profile is refused with 400.
- **Komga stays one account.** Reading under another profile moves that profile's lists and never
  marks anything read in Komga, so it cannot move the manager's lists through `progress_push`.
- **Deleting a profile** removes its accounts and reading data, and the series only it held.

**The PIN is not security.** A PIN of 4 to 6 digits stops someone opening another person's profile
by tapping the wrong avatar. It guards the picker, not the API: anyone who can reach the server can
act as any profile by naming it. The section below applies to profiles exactly as it does to
everything else.

## The stack has no authentication of its own

Read this before you forward a port, and before you decide the default is fine.

Soshuhen ships no sign-in. There is no password, no API key and no session — not on the interface
and not on the API behind it. `docker compose up` publishes `:8080` on **every** interface of the
host, and Caddy proxies `/api/*` straight through. Anyone who can reach that port has the same
control over the pipeline that you do, without being asked for anything.

What that is worth to someone who finds it:

| | |
|---|---|
| `POST /api/series/{id}/status`, `/progress` | Writes to your **real** MyAnimeList, AniList and MangaBaka accounts |
| `DELETE /api/series` | Removes series from the library |
| `POST /api/series/{id}/download` | Queues downloads |
| `DELETE /api/auth/{provider}` | Disconnects a list and discards its stored token |
| `PUT /api/settings` | Rewrites the schedules, concurrency and service addresses |
| `GET /api/settings` | Returns every stored value, including `mangafire_waf_pass` and `comix_waf_pass` |

The list writes are what make this more than a homelab annoyance: this is the one component holding
write credentials for three external accounts, and it will spend them for whoever asks.

**What it is not.** A random website cannot drive most of this from your browser. The JSON bodies
force a CORS preflight and no CORS middleware is configured, so those requests never leave the page
that tried them. The realistic case is someone already on your network, not a page you happened to
open.

Komga on `:25600` is the exception in the stack — it has its own login and enforces it.

### What to do about it

Pick the one that matches where you run it:

- **A machine only you use.** The default is defensible. Know that "on my network" is the whole of
  the protection, and that it includes anything else on that network.
- **A shared network.** Publish the interface on loopback only — change the `web` service's port to
  `"127.0.0.1:8080:80"` — and reach it through SSH forwarding or a private network such as
  Tailscale.
- **Reachable from outside.** Put it behind a reverse proxy that terminates TLS **and demands a
  credential**, and set `PUBLIC_BASE_URL` to the address you actually use, updating the redirect
  URLs registered with each list service to match. TLS alone changes nothing here: the API does not
  care who is asking, only that they asked over HTTPS.

Do not forward `:8080` from a router. There is nothing behind it.

## Where things live

| | |
|---|---|
| Chapters | `LIBRARY_PATH_HOST`, `./data/manga` by default |
| Komga's data | A Docker volume, `soshuhen_komga_config` |
| Soshuhen's database | A Docker volume, `soshuhen_pgdata` |
| Credentials | `.env`, which is never committed |

Tokens obtained by connecting a list are kept in the database, never in `.env`.

### Set `LIBRARY_PATH_HOST` to an absolute path

The default is relative, and `./` resolves against whichever directory `docker compose` was run
from. Run it from a git worktree and the library mount points at that worktree's `data/manga` — a
directory that has never existed. Docker creates a missing bind source silently, as an empty one,
so nothing fails: the worker writes every archive into a directory Komga does not read, marks the
chapters downloaded, and — since an existing file is how a chapter is recognised as already held —
fetches them again on the next run.

The worker refuses to start when the library it can see holds no archives and the database says
chapters are downloaded, which catches this. An absolute path avoids it altogether.

## Upgrading from KuroManga

The project was called KuroManga until it was renamed. Docker Compose derives volume names from the
project name, so an installation that predates the rename holds its data in `kuromanga_pgdata` and
`kuromanga_komga_config` while the stack now looks for `soshuhen_pgdata` and
`soshuhen_komga_config`. Start it without copying first and Docker creates the new volumes empty:
the database comes up with no series and Komga comes up having forgotten the library. Nothing is
deleted — the old volumes are still there — but the stack will happily run beside them.

Copy the data across once, with the stack stopped:

```bash
docker compose down

docker volume create soshuhen_pgdata
docker run --rm -v kuromanga_pgdata:/from -v soshuhen_pgdata:/to alpine \
  sh -c 'cd /from && cp -a . /to'

docker volume create soshuhen_komga_config
docker run --rm -v kuromanga_komga_config:/from -v soshuhen_komga_config:/to alpine \
  sh -c 'cd /from && cp -a . /to'

docker compose up -d
```

Keep the old volumes until the library, the queue and your reading progress all look right. Remove
them with `docker volume rm kuromanga_pgdata kuromanga_komga_config` once you are sure.

Two other things change with the name:

- `KUROMANGA_API_URL` is now `SOSHUHEN_API_URL`. It only matters if you run the MCP server; the
  setting is what the environment variable is read from, so the old name is no longer read at all.
- Container names follow the project, so `kuromanga-worker-1` is now `soshuhen-worker-1`. Any script
  or `docker inspect` invocation naming a container has to follow.

## When something goes wrong

The **Downloads** screen is the first place to look — failures show the real error and the full
job log, so container output is rarely needed.

If a service will not start at all, `docker compose logs <service>` has the reason.

Two failures are worth naming because their messages point elsewhere:

- **Komga restarting in a loop with a database error** usually means its user was overridden.
  Remove any `user:` setting from the `komga` service.
- **A list refusing to connect** is almost always the redirect URL not matching exactly what you
  registered.
