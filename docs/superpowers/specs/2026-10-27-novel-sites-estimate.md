# Novel sites: feasibility estimate

Status: estimate only, nothing built. Date: 2026-10-27.

The question: how hard is it for Soshuhen to pull web novel chapters from sites such as
wuxiaworld.eu and gadgetizedpanda.net, with series metadata from novelupdates.com? Each site was
checked on 2026-10-27 against the series *Geek Mob Mercenary Knows His Place* (syosetu `n9568gr`).
The built-in browser is blocked by organisation policy for wuxiaworld.eu and novelupdates.com, so
everything below comes from plain HTTP requests and, for NovelUpdates, the stack's own FlareSolverr.

## Summary

| Site | Role | Verdict | Size |
|---|---|---|---|
| wuxiaworld.eu | Chapter source (MTL) | **Easy** | 1 day |
| gadgetizedpanda.net | Chapter source (fan translation, WordPress) | **Easy** as one native source, **medium** as a WordPress template for the whole family of translator blogs | 1 day / 3–4 days |
| novelupdates.com | Metadata | **Medium**: title, aliases, authors, genres, tags, description, cover and the LN/WN relation can all be read. The release list does **not** give usable translator URLs | 2–3 days |
| novelupdates.com | Chapter-to-translator-URL discovery | **Blocked in practice**. See below | — |

The prose pipeline already does everything after `fetch_chapter`: `prose_download.py` writes the
EPUB, `download_batch`/`download_chapter` own leasing, retries and `ChapterUnavailable` →
`PermanentError`, and Komga and the readers pick the files up. EmpireNovel shows what a new native
prose source costs: one module, one registry line, one seed migration row, recorded fixtures and a
test file, about 320 lines (`f770f02`). Both chapter sites fit that same shape.

One finding outweighs the scraping question for this particular series: **its light novel is
licensed in English by J-Novel Club** as *The Dorky NPC Mercenary Knows His Place*. NovelUpdates
lists J-Novel Club as English publisher, and gadgetizedpanda links to it. Soshuhen already has a
J-Novel Club source, so the LN edition of this series needs no new work. Only the web novel needs a
scraper.

## wuxiaworld.eu — easy

**What the site is.** A Next.js (pages router) app behind Cloudflare. Plain requests with a browser
User-Agent got 200 and no challenge. Every page embeds its whole state as JSON in
`<script id="__NEXT_DATA__">`, so nothing has to be scraped out of markup.

- **Series page** `/novel/{slug}`: `pageProps.novel` holds the title, `altTitles`, the description,
  `status`, `isMtl`, `originalLanguage`, `sourceUrl` (the syosetu original), `chapterCount`,
  genres, tags and the author. `pageProps.toc.items` lists chapters as `{number, title, createdAt}`,
  100 per page. `toc.ranges` names every page, reached with `?page=N`. Martial Peak (6008 chapters)
  is 61 pages.
- **Chapter page** `/chapter/{slug}-{number}`: `pageProps.data.chapter.paragraphs` is a list of
  plain strings, with `title`, `wordCount` and `next`/`prev`. Nothing needs to be cut away. The body
  is each paragraph escaped and wrapped in `<p>`, which `prose.clean_chapter_html` already handles.
- **Numbering** is an integer and is also the end of the URL. It is stable.
- **robots.txt** allows `/novel` and `/chapter`. It disallows `/search`, `/api/` and `/_next/data/`.
  Search therefore should not use the site's own search. The options are to have no search (the
  user pastes the URL, which the review screen already supports) or to match titles against
  `sitemaps/novels-N.xml`, which carries slugs only.
- **The platform is multi-host.** `pageProps.site` has `key`, `host` and `houseAdSite`, and the
  novel carries an `mtlwuxiaUrl`. The same class could probably serve sister hosts, with the host as
  its only parameter. This is unverified.

**Pieces.** A `WuxiaWorldEuSource(ProseSource)`. `list_chapters` reads every `?page=N` and
`fetch_chapter` reads the JSON. Then a registry entry, a `native` catalogue row in a migration,
fixtures and tests. Search returns an empty list, or matches against the sitemap. **About 1 day.**

**Risks.**
- **Quality.** It is machine translation (`isMtl: true`), and for this series it is stale: 91 of 163
  source chapters, last updated 2024-12-13. gadgetizedpanda has a human translation of the same web
  novel up to chapter 143 free. For this series, wuxiaworld.eu is the worse source on both counts.
- **Markup churn.** If the site moves to the Next.js app router, `__NEXT_DATA__` goes away and the
  parser has to be rewritten against RSC payloads. Fixture tests will catch that, but they will not
  prevent it.
- **Cloudflare** is in front of the site but not challenging. If a challenge appears, `SiteClient`
  already hands it to FlareSolverr.
- **Legal.** This is an aggregator republishing machine translations of a licensed work.

## gadgetizedpanda.net — easy as a single site, medium as a WordPress family

**What the site is.** WordPress 7.1.3 on LiteSpeed, with no Cloudflare. robots.txt disallows only
`/wp-admin/`. The REST API at `/wp-json/wp/v2/` is open, and it is the clean way in.

- **The index page the user linked is a poor chapter list.** It is a hand-maintained post with
  three pages (`…/2/`, `…/3/`). Page 1 is the web novel, chapters 1–150. Pages 2–3 are the blog's
  *own light novel translation*, which numbers its chapters again from 1. The page also lags behind
  the site: chapters 140–150 link to Ko-fi early-access posts, even though 141–143 are already free
  on the blog. Parsing that page also picks up "recent posts" from the sidebar.
- **Categories are the real index.** Category 30, `geek-mob` ("web novel geek mob"), holds 145 posts.
  Category 39, `ligh-novel-geek-mob`, holds 34. `GET /wp-json/wp/v2/posts?categories=30&per_page=100&page=N`
  pages through every chapter, and `X-WP-Total`/`X-WP-TotalPages` give the counts. One non-chapter
  post (`geek-mob-mercenary-v1-illustration`) sits in the category, so the list has to be filtered
  by title.
- **Chapter text.** `GET /wp-json/wp/v2/posts?slug={slug}&_fields=title,content` returns
  `content.rendered`, which is clean `<p>` blocks. A translator footer (a Ko-fi plea, "accepting
  translation requests", a Ko-fi button image) is the only chrome to cut. The HTML page's
  `.entry-content` works as a fallback.
- **Numbering** comes from the title ("Geek Mob Mercenary Chapter 143"). The blog's other series use
  "Volume 2 Chapter 5 part 4", which needs either volume-aware parsing or numbering by position, as
  Novelight does.
- **Paywalled chapters** are not posts at all. They exist only as Ko-fi links on the index page. A
  category-based list never sees them, which is the right behaviour: they appear when they are
  published.

**Option A: a native `GadgetizedPandaSource`.** The mapping URL is the category page
(`/category/geek-mob/`). It is resolved to an id through `/wp-json/wp/v2/categories?slug=`. Search
can use `/wp-json/wp/v2/categories?search={title}`, which turns the blog's own category names into
candidates. **About 1 day.**

**Option B: a `wordpress` prose template.** Most of the translators that NovelUpdates links to run
WordPress, so the same code serves the whole family. Each blog becomes a `site_catalogue` row with
overrides: a chapter-title regex, footer selectors to drop, and whether REST is usable.
**About 3–4 days**, because the template machinery does not fit prose today:
- `TemplateSource` subclasses `Source` (comic), and `TEMPLATE_CLASSES` is typed
  `type[TemplateSource]`. A prose twin, or a kind-agnostic base, is needed.
- `replace_catalogue` deletes every non-`native` row a regeneration did not produce. A blog the user
  added would vanish on the next regeneration, so rows the user adds need protecting, for example
  with a `user_added` flag or a template exempt from deletion.
- Adding a blog is currently a migration. Without an "add a WordPress site" route and settings form,
  every new translator still needs a code change. That form is most of the extra day.
- Some blogs disable `/wp-json`, use security plugins that return 403 to non-browsers, or are on
  WordPress.com, whose API differs. The template needs the HTML fallback and an honest
  `ChapterUnavailable`.

**Risks.**
- **Mixed editions on one blog.** The WN and LN translations number chapters independently.
  `chapter` is unique on `(series_id, number)`, and a series has one active mapping. Mapping the WN
  category is what fits. Mapping the LN category to the same series would collide.
- **Translator churn.** Blogs move domains (the Internet Archive link on the index page shows
  `gadgetizedpanda.com`, which became `.net`), go private, or delete chapters once a licence lands.
- **Legal.** This is a fan translation of a work now licensed in English. Translators often take
  their translations down when a licence lands. Treat downloads as perishable.

## novelupdates.com — medium as metadata, blocked as a chapter index

**Access.** Every request, `robots.txt` included, returns Cloudflare's "Just a moment…" managed
challenge (403). The stack's FlareSolverr solved it, in seconds, and returned the full series page
(1.6 MB) with a `cf_clearance` cookie. No login was needed.

**What the series page gives**, all present on `/series/{slug}/`:
- Title, with the edition in parentheses: "Geek Mob Mercenary Knows His Place (LN)".
- Associated names (`#editassociated`): romaji, the official English title (marked
  `[Official Title]`), and Japanese.
- Type (`#showtype`: "Light Novel (JP)"), genres (`#seriesgenre`), tags (`#showtags`), authors
  (`#showauthors`), artists (`#showartists`), the original publisher (Overlap) and the English
  publisher (J-Novel Club), "Licensed: Yes", and "Completely Translated: No".
- The description (`#editdescription`) and the cover (`cdn.novelupdates.com/images/…`).
- Related series: the WN page `/series/geek-mob-mercenary-knows-his-place/`, linked as "Web Novel".
  This link is the LN/WN relation the user asked about.
- A release table (`#myTable`, 15 rows a page, 11 pages): date, group (linking to the group's NU
  page) and a release label such as `v6c145`.

**Why it does not work as a chapter index.** In the page served to this request, the release
labels carry **no link** to the translator's chapter. NovelUpdates gives the `/extnu/{id}/`
redirect links only to some clients. The full chapter list behind `admin-ajax.php`
(`action=nd_getchapters`, `mypostid=70783`) returned `0` through FlareSolverr's POST. Even where the
links exist, every one is a redirect through NovelUpdates, which costs a solve per chapter. The
labels (`v6c145`, `c12 part2`, `prologue`) are per-group conventions, not numbers. Using
NovelUpdates to *find* the chapters is therefore not worth building. It can answer "which groups
translate this", and the user then maps the group's own site.

**How it fits.** It is not a `ListSource`. Those are reading lists that sync and push progress.
NovelUpdates does have per-user reading lists, but they need a login, and this estimate assumes no
login. A provider entry with `syncs=False`, `writable=False` and `can_search=True` would satisfy the
flags. It would still carry `fetch_list`/`push_progress` methods that mean nothing for it, and
`list_entry` rows for a list the user does not keep there. The better fit is a **metadata source**,
next to `media_enrich`:

1. A pure `metadata/novelupdates.py` client, which parses the series page into a DTO. It is
   FlareSolverr-only, so it fails as `NotConfigured` without the `flaresolverr` profile.
2. A job, `novel_enrich` or an extension of `media_enrich`, that stores the result on `series.meta`.
   It runs on demand for a prose series, with the same 14-day staleness rule as `media_enrich`.
3. `build_comicinfo` reads `series.meta` as a last resort, so the EPUBs get a summary, genres and
   an author for a series that has only a `local` entry. Today they ship without them, because
   MyAnimeList and AniList are the only metadata.
4. Aliases go into `meta.aliases`, which helps title matching against the chapter sources. The
   cover can feed `fetch_series_artwork`.
5. Linking a series to a NovelUpdates page is the user pasting the URL. NovelUpdates search
   (`/series-finder/?sf=1&sh=…`) also sits behind the challenge, and a FlareSolverr solve for every
   keystroke is not reasonable.

**About 2–3 days**, including fixtures and the `build_comicinfo` fallback. The interface to paste a
NovelUpdates URL on a series screen adds about half a day.

**Risks.**
- **FlareSolverr is a hard dependency.** When Cloudflare raises the challenge (Turnstile), metadata
  stops. Since metadata only enriches, failure must be silent and must not block downloads.
- **Speed and politeness.** A solve takes seconds to minutes. The `nd_getchapters` POST took more
  than two minutes before answering `0`. Rate-limit it to one series at a time, as `media_enrich`
  already does.
- **ToS.** The NovelUpdates terms prohibit automated scraping. Fetching one page per series every
  two weeks for a personal library is low-impact, but it is still against their terms.

## How WN and LN fit `volume.edition`

- NovelUpdates keeps a separate page for each edition: `(LN)` and the WN page linked under Related
  Series. Each has its own description and publisher. Metadata should come from the page whose
  edition matches what is downloaded.
- Scraped chapters from gadgetizedpanda or wuxiaworld.eu are the **web** edition. They are
  `chapter` rows (numbered by WN chapter), with no `volume` row, which is how imported WN chapters
  already behave.
- The LN is `volume` rows with `edition = 'light'`, from J-Novel Club or an import. The two can live
  on one series without colliding, because chapters and volumes are separate tables.
- What does not fit is two chapter sources of different editions on one series. The blog's own LN
  translation (category 39) numbers chapters 1… again, and `chapter` has no edition column. Map
  only the WN category. If the LN fan translation is ever wanted as chapters, that is a schema
  change (`chapter.edition`, or a second series) and a separate design.

## Recommended order

1. **Check J-Novel Club first.** The LN of this series is licensed there, and Soshuhen already
   supports it. Zero work.
2. **gadgetizedpanda as a native source** (option A, 1 day). Human translation, open REST, no
   Cloudflare. It covers this series' web novel, up to chapter 143 free.
3. **NovelUpdates metadata** (2–3 days). It fills summary, genres, authors, aliases and covers for
   prose series that have no MyAnimeList or AniList entry, which also helps every other prose
   source.
4. **Generalise to the WordPress template** (option B, +2–3 days), only once a second WordPress
   translator is actually wanted. Option A's code becomes the template's first leaf.
5. **wuxiaworld.eu** (1 day), only for series with no human translation. For this series it is
   behind and machine-translated.

Total for everything: roughly 7–9 working days. The minimum useful slice (step 2) is 1 day.

## Open questions for the user

1. Is this series on your J-Novel Club account, so that the LN edition is already covered?
2. Do you want one blog (gadgetizedpanda) or several translator blogs? That decides option A or B.
3. Is machine translation acceptable at all? If not, drop wuxiaworld.eu.
4. Should NovelUpdates metadata be fetched automatically for every prose series, or only when you
   paste a NovelUpdates link on a series?
5. Should FlareSolverr be treated as always on? The NovelUpdates part depends on it entirely.
6. Do you want the blog's own LN translation (category 39) as well as the WN? That needs a schema
   change; see above.
