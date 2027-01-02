import type { ListStatus } from './format'
import { profileHeaders } from './profiles'

/** `local`: no source to download from, but the library already holds some of it. */
export type SeriesState = 'mapped' | 'needs_review' | 'local' | 'downloading' | 'failed'

/** A chapter found after its series was already followed. */
export interface UpdateChapter {
  id: number
  number: number
  title: string | null
  state: string
  discovered_at: string
  series_id: number
  series_title: string
  prose: boolean
}

export interface Updates {
  days: number
  /** More chapters fell in the period than the API returns at once. */
  truncated: boolean
  chapters: UpdateChapter[]
}

/** What moving a series to another source would do. Nothing is changed by asking. */
export interface MappingPreview {
  source_site: string
  chapters: number
  last: number | null
  current_last: number | null
  progress: number
  stops_before_progress: boolean
  /** Chapters the new source has that nothing here does. */
  gained: number
  /** Failed or skipped here, listed there: tried again from the new source. */
  retried: number
  /** Not in the library and not listed there: set aside rather than fetched from the old site. */
  set_aside: number
  /** In the library already, and left as they are. */
  downloaded: number
}

/** One title of a Mihon backup, as read against the library. */
export interface MihonImportItem {
  title: string
  series_id: number | null
  /** map: takes the backup's source. same: already reads from it. kept: left as it is. unmatched: no series here. */
  action: 'map' | 'same' | 'kept' | 'unmatched'
  reason?: string
  matched_by?: string
  source_site?: string
  source_url?: string
  bookmarks?: number
}

export interface MihonImport {
  applied: boolean
  titles: number
  counts: Partial<Record<MihonImportItem['action'], number>>
  items: MihonImportItem[]
}

/** One title as a source answered it. `series_id` is set when the library
    already maps this exact URL. */
export interface SourceResult {
  source_site: string
  source_url: string
  title: string
  cover_url: string | null
  chapter_count: number | null
  year: number | null
  score: number
  series_id: number | null
}

export interface SourceSearch {
  query: string
  searched: number
  results: SourceResult[]
  errors: { site: string; detail: string }[]
}

/** A person using this server. The PIN itself never leaves the server. */
export interface AvatarCharacter {
  key: string
  name: string
}

export interface AvatarSeries {
  anilist_id: number
  title: string
  characters: AvatarCharacter[]
}

export interface AvatarCatalogue {
  original: string[]
  series: AvatarSeries[]
}

export interface Profile {
  id: number
  name: string
  avatar: string
  has_pin: boolean
  is_manager: boolean
  position: number
}

/** `pin: null` clears it; a PIN left out of the patch is left alone. */
export interface ProfilePatch {
  name?: string
  avatar?: string
  pin?: string | null
  position?: number
}

export interface ProfileConnection {
  provider: string
  connected: boolean
  account_name: string | null
  /** False for a provider that takes a key (MangaBaka) instead of a sign-in. */
  uses_oauth: boolean
}

export interface RemovalResult {
  ok: boolean
  /** Series that left the console's library. */
  removed: number
  /** Of those, series no one follows any more, deleted from the server. */
  deleted: number
  /** Ids only someone else follows, left alone. */
  skipped: number[]
}

export interface Series {
  id: number
  title: string
  /** Profiles whose lists hold this series. Empty for an import no list holds. */
  held_by: number[]
  slug: string
  cover_url: string | null
  source_site: string | null
  source_url: string | null
  providers: string[]
  /** Whether a progress or status write has anywhere to land. False for a
      series held only by read-only providers, where every write must fail. */
  writable: boolean
  downloaded: number
  /** Chapters and volumes held only by a device: the server deleted its copy. */
  offloaded: number
  known: number
  in_flight: number
  failed: number
  total_chapters: number | null
  auto_download: boolean
  /** Parts the source stops serving within a week and that are not downloaded. */
  expiring: { count: number; earliest: string } | null
  /** Comic or prose. Null when no provider said, which behaves as comic. */
  kind: 'comic' | 'prose' | null
  state: SeriesState
  status: ListStatus | null
  progress: number
  score: number | null
  genres: string[]
  format: string | null
  updated_at: string | null
  /** When reading last happened: a page turned in the reader or progress
      moving forward. Null for a series with no reading recorded yet. Not
      `updated_at`, which a list sync moves without anyone reading. */
  last_read_at: string | null
  /** Komga's own id for the series, once a scan has matched it. */
  komga_series_id: string | null
}

export interface JncSession {
  via: 'env' | 'settings' | 'none'
  expires_at: string | null
  level: string | null
}

export interface Candidate {
  id: number
  source_site: string
  source_url: string
  title: string
  cover_url: string | null
  chapter_count: number | null
  year: number | null
  score: number
}

export interface SeriesChapter {
  /** The reader opens a chapter by this. */
  id: number
  number: number
  title: string | null
  state: string
  file_path: string | null
  /** Komga's own id for the book, once it has indexed the downloaded file. */
  komga_book_id: string | null
  /** When the source stops serving this chapter. Null means it never expires. */
  available_until: string | null
  /** Marked to come back to. The one mark a chapter keeps here; read is derived from the lists. */
  bookmarked: boolean
  /** The user's own file, with no source to download it from again. */
  imported: boolean
  /** Its file is on disk inside the library, so a reader can open it. */
  readable: boolean
}

export type ReaderMode = 'paged_ltr' | 'paged_rtl' | 'long_strip' | 'double'
export type ReaderScale = 'fit_width' | 'fit_height' | 'fit_screen'
export type ReaderBackground = 'black' | 'gray' | 'white'

export type ProseKind = 'chapter' | 'volume'
export type ProseTheme = 'light' | 'sepia' | 'dark'

export interface ProsePrefs {
  /** A step from 1 to 7 on the reading type scale. */
  font_size: number
  theme: ProseTheme
}

export interface ProseBookRef {
  kind: ProseKind
  id: number
  number: number
  title: string | null
}

export interface ProseManifest {
  kind: ProseKind
  id: number
  series: { id: number; title: string }
  title: string | null
  number: number
  edition: 'web' | 'light' | null
  sections: { index: number; title: string | null }[]
  previous: ProseBookRef | null
  next: ProseBookRef | null
  /** Where reading stopped in this book: a section and how far through it. */
  position: { section: number; fraction: number } | null
  prefs: ProsePrefs
}

export interface ProseSection {
  index: number
  title: string | null
  /** Sanitised by the api to an allowlist; images point back at the api. */
  html: string
}

export interface ProseResume {
  kind: ProseKind
  id: number
  section: number
  fraction: number
}

export interface ReaderPrefs {
  mode: ReaderMode
  scale: ReaderScale
  background: ReaderBackground
  /** False while the series follows the default for every series. */
  custom: boolean
}

export interface ReaderChapterRef {
  id: number
  number: number
  title: string | null
}

export interface ReaderChapter extends ReaderChapterRef {
  state: string
}

export interface ReaderNeighbour extends ReaderChapterRef {
  revision: string | null
}

export interface ReaderManifest {
  chapter: ReaderChapter
  series: { id: number; title: string }
  /** `stream` means the pages come from the source and are saved to the
      library once every one of them has loaded. */
  origin: 'archive' | 'stream'
  page_count: number
  /** Changes when the archive is replaced; null while pages are streamed. */
  revision: string | null
  previous: ReaderNeighbour | null
  next: ReaderNeighbour | null
  /** The saved page, only when the saved position is in this chapter. */
  position: number | null
  prefs: ReaderPrefs
}

/** An address, not a request: the browser loads it as an image. It carries the
    archive's revision because pages are cached as immutable, and a chapter
    downloaded again would otherwise keep showing its old pages. */
export function readerPageUrl(chapterId: number, index: number, revision: string | null): string {
  const url = `/api/reader/chapters/${chapterId}/pages/${index}`
  return revision ? `${url}?v=${revision}` : url
}

/** How the rows of a page are read: right to left for manga, left to right
    for everything else. */
export type NarrationDirection = 'rtl' | 'ltr'

/** Lettering a listener hears as one utterance: a bubble, a caption. */
export interface TranscriptBlock {
  /** x, y, width, height in the page's own pixels. */
  box: number[]
  text: string
}

export interface TranscriptPanel {
  box: number[]
  /** In reading order. Empty for a panel nobody speaks in. */
  blocks: TranscriptBlock[]
}

/** What a page says, as the narrator service read it. */
export interface PageTranscript {
  engine: string
  language: string
  width: number
  height: number
  /** In reading order, and never empty: a page with no borders is one panel. */
  panels: TranscriptPanel[]
}

export interface SeriesEntry {
  provider: string
  provider_media_id: string
  status: ListStatus | null
  user_progress_chapter: number
  /** Volumes read as the list records them. Null when the list never said. */
  user_progress_volume: number | null
  updated_at: string | null
}

export interface SeriesCredit {
  role: string
  name: string
}

export interface SeriesCharacter {
  name: string
  role: string | null
  image_url: string | null
}

export interface SimilarWork {
  media_id: string
  title: string | null
  cover_url: string | null
  score: number | null
  chapters: number | null
  genres: string[]
  /** The series in this library that is the same work, if there is one. */
  series_id: number | null
}

/**
 * Everything the detail screen shows that is not a column of its own. Every
 * field is nullable because neither provider is a superset of the other: only
 * MyAnimeList names the magazine a series runs in, only AniList reports its
 * country of origin, and a series synced before those fields were requested
 * reports neither. A null here is rendered as an absence, never as a zero.
 */
export interface SeriesMetadata {
  native_title: string | null
  synopsis: string | null
  publisher: string | null
  publication_status:
    | 'releasing'
    | 'finished'
    | 'not_yet_released'
    | 'cancelled'
    | 'hiatus'
    | null
  start_year: number | null
  end_year: number | null
  country: string | null
  demographic: string | null
  site_url: string | null
  global_score: number | null
  vote_count: number | null
  rank: number | null
  popularity: number | null
  favourites: number | null
  user_score: number | null
  volumes_total: number | null
  volumes_read: number | null
  reread_count: number | null
  started_at: string | null
  completed_at: string | null
  list_updated_at: string | null
  notes: string | null
  user_tags: string[]
  credits: SeriesCredit[]
  characters: SeriesCharacter[]
  similar: SimilarWork[]
  providers: string[]
  enriched_at: string | null
}

export interface ReadingFrequencyWeekday {
  weekday: number
  label: string
  chapters: number
}

/**
 * `progress_event` fills forward only from 2026-09-13, so `first_event_at`
 * null means this series has never had a recorded event — not that the week
 * was quiet. The seven weekday buckets are still always present and zero
 * where nothing landed, because inside a series that *has* been tracked a
 * zero is a real zero, the same distinction `Velocity` draws for the log as
 * a whole.
 */
export interface SeriesReadingFrequency {
  weekdays: ReadingFrequencyWeekday[]
  total_chapters: number
  active_days: number
  busiest_weekday: number | null
  first_event_at: string | null
}

export interface SeriesVolume {
  id: number
  number: number
  /** `web` rows are a range of imported web novel chapters; only `light` rows own a file. */
  edition: 'web' | 'light'
  title: string | null
  status: 'owned' | 'preorder'
  state: string
  last_updated: string | null
  /** A newer edition exists than the file downloaded. Downloading again by
      itself, except for an offloaded volume, which waits for the user. */
  revised: boolean
  komga_book_id: string | null
  file_path: string | null
  /** A web volume's chapter range. Null for a light volume, which is one file. */
  first_part: number | null
  last_part: number | null
  readable: boolean
}

export interface SeriesDetail {
  series: Series
  metadata: SeriesMetadata
  mapping: { source_site: string; source_url: string } | null
  chapters: SeriesChapter[]
  /** Volumes owned on J-Novel Club or imported from the user's own files. */
  volumes: SeriesVolume[]
  entries: SeriesEntry[]
  reading_minutes_per_chapter: number
  /** Where Komga is served to a browser. Empty until it is configured. */
  komga_public_url: string
  reading_frequency: SeriesReadingFrequency
  /** How often chapters have turned up here, in days. Observed, not stated by
      any source; null until enough new chapters have been seen. */
  rhythm_days: number | null
}

export interface ReviewPayload {
  series: {
    id: number
    title: string
    titles: string[]
    english: string[]
    romaji: string[]
    cover_url: string | null
  }
  candidates: Candidate[]
}

/**
 * One series waiting in the review queue.
 *
 * Everything a scannable row needs and nothing more: the candidates are a
 * request of their own, and fetching 168 sets of them to draw a list nobody
 * has read yet is how a screen that exists to move fast stops moving.
 */
export interface ReviewQueueItem {
  id: number
  title: string
  cover_url: string | null
  candidate_count: number
}

/** `total` is the length of `items`, counted from the same rows — the screen
    numbers a series "3 of 168" out of this list, so a total it cannot account
    for would be a position past the end of it. */
export interface ReviewQueue {
  total: number
  items: ReviewQueueItem[]
}

export type DiscoverKind = 'suggestion' | 'review' | 'unmatched'
export type DiscoverSort = 'rank' | 'title' | '-title' | 'added' | '-added'

export interface DiscoverQuery {
  q: string
  kinds: DiscoverKind[]
  sort: DiscoverSort
  page: number
  per: number
}

export interface DiscoverFeed {
  items: DiscoverItem[]
  total: number
  actionable: number
  page: number
  per: number
  pages: number
}

export interface DiscoverItem {
  kind: DiscoverKind
  id: number
  series_id: number | null
  title: string
  cover_url: string | null
  /** Why this is in front of you: which anime it came from, or that it is on
      your list with no source. */
  why: string
  /** The step owed now, and only that one. What an item owes after it is
      answered depends on the answer, and a card that named the whole journey
      was promising steps this screen has no control for. */
  needs: string[]
  candidates: { url: string; site: string; score: number; chapters?: number }[]
  /** A source good enough to take without a decision. */
  confident: boolean
  candidate_count: number
  /** When it arrived. Null for an unmatched anime: `anime_entry` records only
      when the sync last touched the row, so there is no answer to give. */
  added_at: string | null
}

export interface Job {
  id: number
  type: string
  state: string
  attempts: number
  max_attempts: number
  /** Which worker owns it: 'fetch' or 'download'. Stated by the API rather
      than derived here, so the mapping has one home. */
  lane: string
  last_error: string | null
  /** Whether retrying could ever help. False for an ordinary failure; true for
      one nothing about a second attempt would change. */
  permanent: boolean
  series_id: number | null
  series_title: string | null
  chapter_number: number | null
  chapter_title: string | null
  pct: number | null
  last_message: string | null
  created_at: string | null
  started_at: string | null
  finished_at: string | null
}

export interface JobEvent {
  ts: string
  level: string
  message: string
  pct: number | null
}

export interface SettingsPayload {
  values: Record<string, string>
  providers: Record<string, ProviderStatus>
  sources: Record<string, SourceStatus>
  library_path: string
}

/** An OAuth provider is connected or not; a token provider just needs its
 * environment variable set, so it has no connect/disconnect state at all —
 * and no account name or token expiry to report either. */
export type ProviderStatus =
  | {
      uses_oauth: true
      connected: boolean
      configured: boolean
      account_name?: string
      expires_at?: string | null
    }
  | { uses_oauth: false; configured: boolean }

// The PUT answers with more than the GET: what was ignored, and whether the
// worker has to be restarted for the new schedule to be read. It is not a
// SettingsPayload, and typing it as one is what let the restart flag go
// unnoticed.
export interface SettingsSaved {
  ok: boolean
  ignored: string[]
  restart_worker_required: boolean
  values: Record<string, string>
}

export interface Integration {
  name: string
  state: 'ok' | 'unauthenticated' | 'unreachable'
  detail: string | null
}

/**
 * GET /api/dashboard — the Home screen in one request.
 *
 * Six requests to fill one above-the-fold view is fine on localhost and falls
 * apart on a NAS, so the whole screen is one payload. Where the design carries
 * a figure nothing measures — network throughput, per-job CPU, a pool health
 * verdict, the storage split by content type, a suggestion's "resume at
 * chapter N" — the field is absent here rather than zero, and the screen is
 * expected to leave the element out rather than draw a dash.
 */
export interface DashboardIntegrations {
  items: Integration[]
  connected: number
  total: number
}

export interface ActiveReading {
  series: number
  /** Of those, how many have a chapter the pipeline knows about beyond progress. */
  with_unread: number
  /** Of those, how many have one on disk — a different fact from with_unread. */
  readable_now: number
}

export interface DownloadCounts {
  in_flight: number
  queued: number
  /** Bounded on purpose: lifetime failures only ever grow. */
  failed_24h: number
  sources: string[]
}

export interface MappingCounts {
  pending: number
  /** Of those, how many are one click from resolved on the Review screen. */
  with_candidates: number
}

export interface DiscoveryCounts {
  new: number
  new_today: number
  /** The anime providers the suggestions came from, not the manga ids'. */
  providers: string[]
}

export interface WorkerState {
  /** `stalled` is a worker that died holding a lease; reclaim picks it up
      within a minute. There is no heartbeat, so `idle` cannot tell a worker
      waiting for work apart from one that is not running at all. */
  state: 'busy' | 'stalled' | 'idle'
  running: number
  expired_leases: number
  last_finished_at: string | null
}

export interface ContinueReadingEntry {
  series_id: number
  /** Whether a progress write has anywhere to land. */
  writable: boolean
  title: string
  slug: string
  /** Prose has no in-app reader, so its Continue link goes to the series page. */
  kind: 'comic' | 'prose'
  cover_url: string | null
  progress: number
  total_chapters: number | null
  /** Null when the total is unknown: 0 reads as "caught up", which is a
      different claim from "nobody said how long this manga is". */
  chapters_remaining: number | null
  known_ahead: number
  downloaded_ahead: number
  in_komga: boolean
  updated_at: string | null
}

export interface DashboardSuggestion {
  id: number
  title: string
  cover_url: string | null
  total_chapters: number | null
  year: number | null
  publishing_status: string | null
  /** 0..1, the order the highlights are picked in. */
  rank_score: number
  series_id: number | null
  best_source: { site: string; url: string; score: number } | null
  reason: {
    origin_provider: string | null
    origin_title: string | null
    origin_status: string | null
    episodes_watched: number | null
    total_episodes: number | null
    relation: string | null
  }
}

/** Absent byte fields, not zeroed ones, so a missing volume cannot render as
    an empty pool. */
export type StorageUsage =
  | {
      path: string
      available: true
      total_bytes: number
      used_bytes: number
      free_bytes: number
      used_pct: number
    }
  | { path: string; available: false; detail: string }

export interface Dashboard {
  generated_at: string
  integrations: DashboardIntegrations
  active_reading: ActiveReading
  downloads: DownloadCounts
  mappings: MappingCounts
  discovery: DiscoveryCounts
  queue: Record<string, number>
  worker: WorkerState
  cron: { id: string; expression: string; valid: boolean; next_run_at: string | null }[]
  continue_reading: ContinueReadingEntry[]
  suggestions: DashboardSuggestion[]
  activity: { running: Job[]; recent: Job[] }
  storage: StorageUsage
}

/**
 * GET /api/stats?period= — the statistics screen.
 *
 * Two fields carry a caveat the screen is required to repeat rather than
 * quietly drop. `velocity.has_history` is false until something is recorded,
 * and an absent chart is an absent log, not a month of reading nothing.
 * `time_spent.estimated` is always true, because nothing in this pipeline
 * watches a clock: the flag travels with the number so that a caption cannot
 * be the only thing carrying it.
 */
export type StatsPeriodKey = '7d' | '30d' | '90d' | '365d'

export interface StatsPeriod {
  key: StatsPeriodKey
  days: number
  /** ISO calendar days, both ends inclusive. */
  from: string
  to: string
}

export interface StatsTotals {
  series: number
  tracked: number
  in_komga: number
  chapters_known: number
  chapters_downloaded: number
  /** Lifetime, summed from where each list says the reader stands. It owes
      nothing to progress_event, so it covers reading done before the log. */
  chapters_read: number
}

export interface VelocityDay {
  date: string
  chapters: number
}

export interface Velocity {
  /** The earliest event ever recorded, or null when there is none. */
  tracking_since: string | null
  has_history: boolean
  /** Whether the buckets can honestly claim the whole period. */
  covers_full_period: boolean
  from: string | null
  to: string | null
  /** Empty — not a run of zeros — when nothing was ever recorded. Inside a
      measured range a zero is a real zero. */
  days: VelocityDay[]
  chapters: number
  days_counted: number
  /** Divided by the days measured, not by the days in the period. */
  per_day: number
  busiest: VelocityDay | null
  /** Which path reported the reading: `komga` or `manual`. */
  by_source: Record<string, number>
}

export interface TimeSpent {
  estimated: true
  /** The formula, in words, as the payload spells it. */
  basis: string
  minutes_per_chapter: number
  period_minutes: number
  recorded_minutes: number
  /** Null means recorded_minutes is zero because nothing was measured, not
      because nothing was read. */
  recorded_from: string | null
  library_minutes: number
}

/** What a batch status apply reports back. `skipped` are series on no list. */
export interface BatchStatusResult {
  ok: boolean
  status: ListStatus
  queued: number
  skipped: number[]
  destinations: string[]
}

export interface Stats {
  period: StatsPeriod
  totals: StatsTotals
  /** All five statuses in enum order, zero-filled. */
  status_distribution: { status: ListStatus; count: number }[]
  top_genres: { genre: string; count: number }[]
  /** The empty decades in between are included: a gap left out of the list
      draws as a narrower bar beside its neighbour instead of as silence. */
  publication_eras: { decade: number; label: string; count: number }[]
  without_publication_year: number
  velocity: Velocity
  time_spent: TimeSpent
}

// Callers that need to tell "the thing you asked for doesn't exist" apart
// from "the request failed" (and show one, not the other) need the status
// code — a plain Error only carries a message a caller would have to
// string-match against.
export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

/**
 * The sentence a user is shown for a rejection. Every screen reports a failure
 * through this, so the wording never depends on which screen made the request.
 */
export function messageOf(failure: unknown): string {
  return failure instanceof Error ? failure.message : String(failure)
}

/** MangaDex has an account; comick has none, so it only reports whether it answers. */
export type SourceStatus =
  | { authenticated: boolean; username: string | null }
  | { reachable: boolean }

export interface SuggestionSource {
  site: string
  url: string
  chapters: number | null
  score: number
}

export interface Suggestion {
  id: number
  title: string
  cover_url: string | null
  total_chapters: number | null
  year: number | null
  publishing_status: string | null
  state: 'new' | 'dismissed' | 'added'
  rank_score: number
  series_id: number | null
  reason: {
    origin_title: string | null
    origin_status: string | null
    total_episodes: number | null
    relation: string | null
  }
  sources: SuggestionSource[]
  best_source: { site: string; url: string; score: number } | null
  write_results: {
    target: string
    ok: boolean
    // A target that has nothing configured to write to, rather than one that failed.
    skipped?: boolean
    error: string | null
    at?: string
  }[]
}

/** One anime from the list that no relation could turn into a manga. */
export interface UnmatchedAnime {
  id: number
  provider: string
  media_id: string
  title: string | null
  title_romaji: string | null
  title_english: string | null
  cover_url: string | null
  total_episodes: number | null
  progress_episode: number
  status: string
  providers: string[]
  hidden: boolean
}

export interface UnmatchedPage {
  total: number
  items: UnmatchedAnime[]
}

export interface AnimeMember {
  provider: string
  media_id: string
  url: string | null
}

/**
 * A relation AniList declared as this anime's SOURCE or ADAPTATION that still
 * cannot become a manga — a light novel, most often. MyAnimeList never asks
 * for anime relations at all, so `provider` is always `"anilist"` here; kept
 * as a plain string anyway since this type mirrors what the wire sends.
 */
export interface DiscardedRelation {
  provider: string
  media_id: string
  relation: string
  title: string
  format: string | null
}

/**
 * The list payload carries only what a row renders; everything else is
 * fetched one anime at a time when the panel opens. There is no *usable*
 * relation list here — both providers drop a relation whose format is not a
 * manga format before it is ever stored, so an anime that reaches this
 * screen has none, by construction. `discarded_relations` is the other half
 * of that same filter, kept instead of dropped: null means this anime has
 * not been through a sync that records it yet, and that is a different fact
 * from the empty array recorded for an anime where AniList declared nothing.
 */
export interface UnmatchedDetail extends UnmatchedAnime {
  synonyms: string[]
  members: AnimeMember[]
  discarded_relations: DiscardedRelation[] | null
}

/** Null when the provider did not say, which the screen has to admit to. */
export type MangaFormat = 'MANGA' | 'MANHWA' | 'MANHUA' | 'OEL'

/** What the database already knows about a candidate, strongest state first. */
export type KnownState = 'added' | 'on_list' | 'dismissed' | 'suggested'

export interface SearchCandidate {
  provider: string
  media_id: string
  alt_ids: Record<string, string>
  providers: string[]
  title: string
  cover_url: string | null
  total_chapters: number | null
  year: number | null
  publishing_status: string | null
  format: MangaFormat | null
  score: number
  known_state: KnownState | null
  series_id: number | null
}

/**
 * `query_unsupported` is the one a retry cannot answer: the provider refuses the
 * query itself, so the screen must not offer to search again.
 */
export type SearchErrorCode =
  | 'not_connected'
  | 'rate_limited'
  | 'provider_error'
  | 'query_unsupported'

export interface SearchProviderError {
  provider: string
  code: SearchErrorCode
  detail: string
}

/** `candidates` and `errors` are independent: one provider down is half an answer. */
export interface UnmatchedSearch {
  anime: UnmatchedAnime
  query: string
  /**
   * What each provider that answered was actually asked, keyed by provider.
   * Usually `query` again - but MyAnimeList sometimes substitutes a name the
   * anime is also known by, or a trimmed prefix, and `query` alone would hide
   * that from the user.
   */
  queries: Record<string, string>
  candidates: SearchCandidate[]
  errors: SearchProviderError[]
}

export interface UnmatchedAdded {
  ok: boolean
  series_id: number
  job_ids: number[]
  needs_review: boolean
  suggestion_id: number
}

export interface HiddenResult {
  ok: boolean
  hidden: boolean
  rows: number
}

/**
 * The sentence out of a rejected response.
 *
 * FastAPI answers a refusal with `{"detail": "..."}` and a failed validation
 * with `{"detail": [{"msg": "...", ...}]}`. Passing the raw body through meant
 * every screen showed a user the JSON — a refused +1 read as
 * `{"detail":"this series is only known to have 30 chapters"}`, braces and all.
 */
function sentenceOf(body: string, response: Response): string {
  try {
    const parsed = JSON.parse(body) as { detail?: unknown }
    const detail = parsed.detail
    if (typeof detail === 'string' && detail) return detail
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => (item as { msg?: unknown }).msg)
        .filter((msg): msg is string => typeof msg === 'string')
      if (messages.length > 0) return messages.join('. ')
    }
  } catch {
    // Not JSON — a proxy error page or an empty body. Fall through.
  }
  return body || `${response.status} ${response.statusText}`
}

export interface Source {
  key: string
  name: string
  template: string
  base_url: string
  lang: string
  nsfw: boolean
  hand_ported: boolean
  version: string
  enabled: boolean
  priority: number
  /** Why this site cannot run, in the API's words. Null when it can. */
  reason: string | null
}

export interface SourcePage {
  items: Source[]
  /** Every row matching the filters, which is not items.length: the catalogue
      is generated output in four figures and the listing is paged. */
  total: number
  page: number
  size: number
}

export type NotificationKind = 'chapters' | 'volumes' | 'parts'

/** Not `Notification`: that name is the browser's, and this file is imported
    by the code that raises one. */
export interface AppNotification {
  id: number
  series_id: number
  series_title: string
  cover_url: string | null
  kind: NotificationKind
  count: number
  first_number: number
  last_number: number
  /** Set on `parts` only: the volume the new parts belong to. */
  volume_number: number | null
  created_at: string
  read_at: string | null
}

export interface NotificationPage {
  items: AppNotification[]
  /** Every unread row, not the unread rows on this page. */
  unread_count: number
}

export type ImportEdition = 'web' | 'light'

export interface ImportFile {
  name: string
  sha256: string
  volume: string | null
  edition: ImportEdition
  chapters: string[]
  outputs: string[]
  status: 'ready' | 'exists' | 'conflict' | 'unreadable' | 'duplicate'
  reason: string | null
}

export interface ImportPreview {
  token: string
  files: ImportFile[]
}

export interface ImportOverride {
  volume: string | null
  edition: ImportEdition | null
  replace: boolean
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    throw new ApiError(sentenceOf(await response.text(), response), response.status)
  }
  return response.json() as Promise<T>
}

export const api = {
  /** Upload PDFs for review. The server writes nothing until confirmImport. */
  previewImport: async (seriesId: number, files: File[]): Promise<ImportPreview> => {
    const form = new FormData()
    for (const file of files) form.append('files', file)
    // No JSON Content-Type here: the browser sets the multipart boundary itself.
    const response = await fetch(`/api/series/${seriesId}/import`, { method: 'POST', body: form })
    if (!response.ok) {
      throw new ApiError(sentenceOf(await response.text(), response), response.status)
    }
    return response.json() as Promise<ImportPreview>
  },
  confirmImport: (seriesId: number, token: string, overrides: Record<string, ImportOverride>) =>
    request<{ job_id: number | null; files: ImportFile[] }>(
      `/api/series/${seriesId}/import/${encodeURIComponent(token)}`,
      { method: 'POST', body: JSON.stringify({ files: overrides }) },
    ),
  dashboard: () => request<Dashboard>('/api/dashboard'),
  /** Apply one status to many series. One job per series; see routes_series. */
  batchStatus: (seriesIds: number[], status: ListStatus) =>
    request<BatchStatusResult>('/api/series/status', {
      method: 'POST',
      body: JSON.stringify({ series_ids: seriesIds, status }),
    }),
  statusDestinations: () =>
    request<{ destinations: string[] }>('/api/series/status/destinations'),
  stats: (period: StatsPeriodKey) => request<Stats>(`/api/stats?period=${period}`),
  // The console sees every series on the server, not only the manager's own:
  // removal, status and downloads for someone else's series live here too.
  series: (state?: string, scope: 'own' | 'all' = 'all') => {
    const params = new URLSearchParams({ scope })
    if (state) params.set('state', state)
    return request<Series[]>(`/api/series?${params}`)
  },
  chapters: (id: number) => request<unknown[]>(`/api/series/${id}/chapters`),
  seriesDetail: (id: number) => request<SeriesDetail>(`/api/series/${id}`),
  readerManifest: (chapterId: number) =>
    request<ReaderManifest>(`/api/reader/chapters/${chapterId}`),
  readerResume: (seriesId: number) =>
    request<{ chapter_id: number; page: number }>(`/api/reader/series/${seriesId}/resume`),
  readerChapters: (seriesId: number) =>
    request<ReaderChapter[]>(`/api/series/${seriesId}/chapters`),
  readerNarration: () => request<{ available: boolean }>('/api/reader/narration'),
  readerTranscript: (chapterId: number, index: number, direction: NarrationDirection) =>
    request<PageTranscript>(
      `/api/reader/chapters/${chapterId}/pages/${index}/transcript?direction=${direction}`,
    ),
  saveReaderPosition: (seriesId: number, chapterId: number, page: number) =>
    request<{ ok: boolean }>(`/api/reader/series/${seriesId}/position`, {
      method: 'PUT',
      body: JSON.stringify({ chapter_id: chapterId, page }),
    }),
  completeChapter: (chapterId: number) =>
    request<{ progress_queued: boolean; komga_queued: boolean }>(
      `/api/reader/chapters/${chapterId}/complete`,
      { method: 'POST' },
    ),
  completeVolume: (volumeId: number) =>
    request<{ progress_queued: boolean; komga_queued: boolean }>(
      `/api/reader/volumes/${volumeId}/complete`,
      { method: 'POST' },
    ),
  proseManifest: (kind: ProseKind, id: number) =>
    request<ProseManifest>(`/api/reader/prose/${kind}/${id}`),
  proseSection: (kind: ProseKind, id: number, index: number) =>
    request<ProseSection>(`/api/reader/prose/${kind}/${id}/sections/${index}`),
  proseResume: (seriesId: number) =>
    request<ProseResume>(`/api/reader/prose/series/${seriesId}/resume`),
  saveProsePrefs: (prefs: ProsePrefs) =>
    request<ProsePrefs>('/api/reader/prose/prefs', {
      method: 'PUT',
      body: JSON.stringify(prefs),
    }),
  saveProsePosition: (
    seriesId: number,
    book: { kind: ProseKind; id: number },
    section: number,
    fraction: number,
  ) =>
    request<{ ok: boolean }>(`/api/reader/series/${seriesId}/position`, {
      method: 'PUT',
      body: JSON.stringify({
        [book.kind === 'chapter' ? 'chapter_id' : 'volume_id']: book.id,
        page: section,
        fraction,
      }),
      // Saved on the way out too, when the page may be gone before the
      // response arrives.
      keepalive: true,
    }),
  saveReaderPrefs: (seriesId: number, prefs: Omit<ReaderPrefs, 'custom'>) =>
    request<ReaderPrefs>(`/api/reader/series/${seriesId}/prefs`, {
      method: 'PUT',
      body: JSON.stringify(prefs),
    }),
  saveReaderDefaults: (prefs: Omit<ReaderPrefs, 'custom'>) =>
    request<{ ok: boolean }>('/api/reader/defaults', {
      method: 'PUT',
      body: JSON.stringify(prefs),
    }),
  candidates: (id: number) => request<ReviewPayload>(`/api/series/${id}/candidates`),
  reviewQueue: () => request<ReviewQueue>('/api/series/review/queue'),
  reviewIgnored: () => request<ReviewQueue>('/api/series/review/ignored'),
  // "Stop asking me about this one", and the way back out of it. The series
  // keeps its list entries, its status and its syncs either way — this only
  // ever changes which screen shows it.
  ignoreInReview: (id: number) =>
    request<{ ok: boolean; ignored: boolean }>(`/api/series/${id}/review-ignore`, {
      method: 'POST',
    }),
  unignoreInReview: (id: number) =>
    request<{ ok: boolean; ignored: boolean }>(`/api/series/${id}/review-ignore`, {
      method: 'DELETE',
    }),
  trackLocally: (id: number) =>
    request<{ tracked: boolean; series_id: number }>(`/api/series/${id}/track-local`, {
      method: 'POST',
    }),
  confirmMapping: (id: number, sourceUrl: string) =>
    request<{ ok: boolean }>(`/api/series/${id}/mapping`, {
      method: 'POST',
      body: JSON.stringify({ source_url: sourceUrl }),
    }),
  setBookmark: (seriesId: number, chapterId: number, bookmarked: boolean) =>
    request<{ ok: boolean; bookmarked: boolean }>(
      `/api/series/${seriesId}/chapters/${chapterId}/bookmark`,
      { method: 'PUT', body: JSON.stringify({ bookmarked }) },
    ),
  previewMapping: (id: number, sourceUrl: string) =>
    request<MappingPreview>(
      `/api/series/${id}/mapping/preview?source_url=${encodeURIComponent(sourceUrl)}`,
    ),
  importMihon: (file: Blob, apply: boolean) =>
    request<MihonImport>(`/api/backup/mihon${apply ? '?apply=true' : ''}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    }),
  research: (id: number) =>
    request<{ ok: boolean }>(`/api/series/${id}/search`, { method: 'POST' }),
  setProgress: (id: number, chapter: number) =>
    request<{ progress: number; queued: boolean }>(`/api/series/${id}/progress`, {
      method: 'POST',
      body: JSON.stringify({ chapter }),
    }),
  jncSession: () => request<JncSession>('/api/sources/jnovelclub/session'),
  jncSignIn: (login: string, password: string) =>
    request<{ signed_in: boolean; expires_at: string }>('/api/sources/jnovelclub/sign-in', {
      method: 'POST',
      body: JSON.stringify({ login, password }),
    }),
  jncLibrarySync: () =>
    request<{ ok: boolean; job_id: number | null }>('/api/sources/jnovelclub/library-sync', {
      method: 'POST',
    }),
  jncSignOut: () =>
    request<{ signed_in: boolean }>('/api/sources/jnovelclub/sign-in', { method: 'DELETE' }),
  setAutoDownload: (id: number, enabled: boolean) =>
    request<{ auto_download: boolean; queued: number }>(`/api/series/${id}/auto-download`, {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
  setKind: (id: number, kind: 'comic' | 'prose') =>
    request<{ ok: boolean; kind: 'comic' | 'prose' }>(`/api/series/${id}/kind`, {
      method: 'POST',
      body: JSON.stringify({ kind }),
    }),
  download: (id: number, from?: number, to?: number, force = false) =>
    request<{ queued: number }>(`/api/series/${id}/download`, {
      method: 'POST',
      body: JSON.stringify({ from_chapter: from ?? null, to_chapter: to ?? null, force }),
    }),
  deleteDownloads: (id: number) =>
    request<{ ok: boolean }>(`/api/series/${id}/downloads`, { method: 'DELETE' }),
  downloadVolume: (id: number) =>
    request<{ queued: boolean }>(`/api/volumes/${id}/download`, { method: 'POST' }),
  setListStatus: (id: number, status: ListStatus) =>
    request<{ ok: boolean; status: ListStatus; queued: boolean }>(
      `/api/series/${id}/status`,
      { method: 'POST', body: JSON.stringify({ status }) },
    ),
  saveNotes: (id: number, notes: string, tags: string[]) =>
    request<{ ok: boolean; queued: boolean }>(`/api/series/${id}/notes`, {
      method: 'POST',
      body: JSON.stringify({ notes, tags }),
    }),
  jobs: (state?: string) => request<Job[]>(`/api/jobs${state ? `?state=${state}` : ''}`),
  jobCounts: () => request<Record<string, number>>('/api/jobs/counts'),
  jobEvents: (id: number) => request<JobEvent[]>(`/api/jobs/${id}/events`),
  retry: (id: number) =>
    request<{ ok: boolean; retried: boolean; reason: string | null }>(
      `/api/jobs/${id}/retry`,
      { method: 'POST' },
    ),
  removeSeries: (ids: number[]) =>
    request<RemovalResult>('/api/series', {
      method: 'DELETE',
      body: JSON.stringify({ ids }),
    }),
  clearFailedJobs: () =>
    request<{ ok: boolean; cleared: number }>('/api/jobs/failed', { method: 'DELETE' }),
  discover: (query: DiscoverQuery) => {
    const params = new URLSearchParams({
      sort: query.sort,
      page: String(query.page),
      per: String(query.per),
    })
    if (query.q) params.set('q', query.q)
    // Repeated rather than comma-joined: the endpoint declares a list of
    // enums, and one value carrying two names would be refused as neither.
    for (const kind of query.kinds) params.append('kind', kind)
    return request<DiscoverFeed>(`/api/discover?${params}`)
  },
  retryFailed: () =>
    request<{ ok: boolean; requeued: number }>('/api/jobs/retry-failed', { method: 'POST' }),
  promoteQueue: (seriesId: number) =>
    request<{ ok: boolean; moved: number }>(`/api/series/${seriesId}/queue/top`, {
      method: 'POST',
    }),
  cancelQueue: (seriesId: number) =>
    request<{ ok: boolean; dropped: number }>(`/api/series/${seriesId}/queue`, {
      method: 'DELETE',
    }),
  sync: (provider: string, profileId?: number) =>
    request<{ ok: boolean }>(`/api/sync/${provider}`, {
      method: 'POST',
      headers: profileHeaders(profileId),
    }),
  settings: () => request<SettingsPayload>('/api/settings'),
  saveSettings: (values: Record<string, string>) =>
    request<SettingsSaved>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify({ values }),
    }),
  authStart: (provider: string, profileId?: number) =>
    request<{ url: string }>(
      `/api/auth/${provider}/start${profileId === undefined ? '' : `?profile_id=${profileId}`}`,
    ),
  disconnect: (provider: string, profileId?: number) =>
    request<{ ok: boolean }>(`/api/auth/${provider}`, {
      method: 'DELETE',
      headers: profileHeaders(profileId),
    }),
  profiles: () => request<Profile[]>('/api/profiles'),
  avatars: () => request<AvatarCatalogue>('/api/avatars'),
  createProfile: (body: { name: string; avatar: string; pin?: string }) =>
    request<Profile>('/api/profiles', { method: 'POST', body: JSON.stringify(body) }),
  updateProfile: (id: number, patch: ProfilePatch) =>
    request<Profile>(`/api/profiles/${id}`, { method: 'PATCH', body: JSON.stringify(patch) }),
  deleteProfile: (id: number) =>
    request<{ ok: boolean; series_removed: number }>(`/api/profiles/${id}`, {
      method: 'DELETE',
    }),
  profileConnections: (id: number) =>
    request<ProfileConnection[]>(`/api/profiles/${id}/connections`),
  storeProfileCredential: (id: number, provider: string, key: string) =>
    request<{ ok: boolean }>(`/api/profiles/${id}/credentials/${provider}`, {
      method: 'PUT',
      body: JSON.stringify({ key }),
    }),
  sources: (params: {
    q?: string
    lang?: string
    nsfw?: boolean
    enabled?: boolean
    page?: number
  }) => {
    const query = new URLSearchParams()
    if (params.q) query.set('q', params.q)
    if (params.lang) query.set('lang', params.lang)
    if (params.nsfw !== undefined) query.set('nsfw', String(params.nsfw))
    if (params.enabled !== undefined) query.set('enabled', String(params.enabled))
    query.set('page', String(params.page ?? 1))
    return request<SourcePage>(`/api/sources?${query}`)
  },
  updates: (days: number) => request<Updates>(`/api/updates?days=${days}`),
  searchSources: (q: string) =>
    request<SourceSearch>(`/api/sources/search?q=${encodeURIComponent(q)}`),
  addFromSource: (body: { source_url: string; title: string; cover_url: string | null }) =>
    request<{ series_id: number; created: boolean }>('/api/series/from-source', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  setSourceEnabled: (key: string, enabled: boolean) =>
    request<Source>(`/api/sources/${key}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled }),
    }),
  integrations: () =>
    request<{ integrations: Integration[] }>('/api/health/integrations').then(
      (body) => body.integrations,
    ),
  suggestions: (state = 'new', options: { writeFailed?: boolean } = {}) =>
    request<Suggestion[]>(
      `/api/suggestions?state=${state}${options.writeFailed ? '&write_failed=true' : ''}`,
    ),
  // Counted, not measured off the list: /api/suggestions pages at 100, so the
  // length of its first page is a floor and not a total.
  suggestionCounts: () => request<Record<string, number>>('/api/suggestions/counts'),
  addSuggestion: (id: number, status: ListStatus, download: boolean) =>
    request<{ ok: boolean; series_id: number; needs_review: boolean }>(
      `/api/suggestions/${id}/add`,
      { method: 'POST', body: JSON.stringify({ status, download }) },
    ),
  dismissSuggestion: (id: number) =>
    request<{ ok: boolean }>(`/api/suggestions/${id}/dismiss`, { method: 'POST' }),
  refreshDiscovery: () =>
    request<{ ok: boolean; queued: number }>('/api/discovery/refresh', { method: 'POST' }),
  // Unlike /api/suggestions this answers with an envelope, because 500 anime are
  // paged and a bare array could not carry the total.
  unmatched: (
    options: { hidden?: boolean; q?: string; limit?: number; offset?: number } = {},
  ) => {
    const query = new URLSearchParams({
      hidden: String(options.hidden ?? false),
      limit: String(options.limit ?? 50),
      offset: String(options.offset ?? 0),
    })
    // The route filters the whole list and counts what matched, so an empty
    // filter is simply left out rather than sent as one that matches all.
    if (options.q) query.set('q', options.q)
    return request<UnmatchedPage>(`/api/discovery/unmatched?${query}`)
  },
  unmatchedDetail: (id: number) =>
    request<UnmatchedDetail>(`/api/discovery/unmatched/${id}`),
  searchUnmatched: (id: number) =>
    request<UnmatchedSearch>(`/api/discovery/unmatched/${id}/search`, { method: 'POST' }),
  addUnmatched: (
    id: number,
    candidate: SearchCandidate,
    status: ListStatus,
    download: boolean,
  ) =>
    request<UnmatchedAdded>(`/api/discovery/unmatched/${id}/add`, {
      method: 'POST',
      // The route ignores unknown keys, so the candidate goes back as it arrived
      // rather than being re-assembled field by field and drifting from it.
      body: JSON.stringify({ ...candidate, status, download }),
    }),
  hideUnmatched: (id: number) =>
    request<HiddenResult>(`/api/discovery/unmatched/${id}/hide`, { method: 'POST' }),
  unhideUnmatched: (id: number) =>
    request<HiddenResult>(`/api/discovery/unmatched/${id}/hide`, { method: 'DELETE' }),
  notifications: () => request<NotificationPage>('/api/notifications'),
  markNotificationRead: (id: number) =>
    request<{ ok: boolean }>(`/api/notifications/${id}/read`, { method: 'POST' }),
  markAllNotificationsRead: () =>
    request<{ marked: number }>('/api/notifications/read-all', { method: 'POST' }),
}
