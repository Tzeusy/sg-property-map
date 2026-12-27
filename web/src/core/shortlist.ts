import { decode, encode } from './address'
import { figures, isUnitSliced, type Data } from './evidence'
import { area, CLASS_NAMES, count, distance, flatLabel, formatValue, leaseText, month } from './format'
import type { Context, HomeIndex, Manifest, Range, SourceKey, State } from './types'

export const SHORTLIST_KEY = 'spm.shortlist.v1'
export const MAX_SHORTLIST = 50
export const MAX_SAVED_VIEWS = 30
export const MAX_NOTE_LEN = 240
export const MAX_VIEW_NAME_LEN = 80

export interface ShortlistItem {
  id: string
  note: string
  addedAt: string
}
export interface SavedView {
  id: string
  name: string
  search: string
  savedAt: string
}
export interface ShortlistStoreData {
  version: 1
  items: ShortlistItem[]
  views: SavedView[]
}
export interface StorageLike {
  getItem: (key: string) => string | null
  setItem: (key: string, value: string) => void
}
export interface SaveResult {
  ok: boolean
  data: ShortlistStoreData
  error?: string
}

const HOME_ID = /^[\p{L}\p{N}][\p{L}\p{N}-]{0,120}$/u
const EMPTY: ShortlistStoreData = { version: 1, items: [], views: [] }

function safeStorage(): StorageLike | null {
  try {
    return typeof localStorage !== 'undefined' ? localStorage : null
  } catch {
    return null
  }
}

/** Canonicalizes a map view query string and strips private `places=` (hard privacy invariant). */
export function sanitizeViewSearch(raw: string): string {
  const decoded = decode(raw)
  return encode({ ...decoded, page: 'map', dataset: null, places: [], sharedPlacesOmitted: false }, { includePlaces: false })
}

export function stateToViewSearch(state: State): string {
  return encode({ ...state, page: 'map', dataset: null, places: [], sharedPlacesOmitted: false }, { includePlaces: false })
}

function validateStore(raw: unknown): ShortlistStoreData {
  if (!raw || typeof raw !== 'object' || (raw as { version?: unknown }).version !== 1) {
    return { version: 1, items: [], views: [] }
  }
  const obj = raw as { items?: unknown; views?: unknown }
  const seenIds = new Set<string>()
  const items: ShortlistItem[] = []
  if (Array.isArray(obj.items)) {
    for (const entry of obj.items) {
      if (!entry || typeof entry !== 'object') continue
      const e = entry as Record<string, unknown>
      if (typeof e.id !== 'string' || !HOME_ID.test(e.id) || seenIds.has(e.id)) continue
      seenIds.add(e.id)
      items.push({
        id: e.id,
        note: typeof e.note === 'string' ? e.note.slice(0, MAX_NOTE_LEN) : '',
        addedAt: typeof e.addedAt === 'string' && e.addedAt ? e.addedAt : '',
      })
      if (items.length >= MAX_SHORTLIST) break
    }
  }
  const seenViews = new Set<string>()
  const views: SavedView[] = []
  if (Array.isArray(obj.views)) {
    for (const entry of obj.views) {
      if (!entry || typeof entry !== 'object') continue
      const e = entry as Record<string, unknown>
      const name = typeof e.name === 'string' ? e.name.trim().slice(0, MAX_VIEW_NAME_LEN) : ''
      if (typeof e.id !== 'string' || !e.id || !name || seenViews.has(e.id)) continue
      seenViews.add(e.id)
      views.push({
        id: e.id.slice(0, 80),
        name,
        search: typeof e.search === 'string' ? sanitizeViewSearch(e.search) : '',
        savedAt: typeof e.savedAt === 'string' && e.savedAt ? e.savedAt : '',
      })
      if (views.length >= MAX_SAVED_VIEWS) break
    }
  }
  return { version: 1, items, views }
}

export function loadShortlist(storage: StorageLike | null = safeStorage()): ShortlistStoreData {
  if (!storage) return { version: 1, items: [], views: [] }
  try {
    const raw = storage.getItem(SHORTLIST_KEY)
    return raw ? validateStore(JSON.parse(raw)) : { version: 1, items: [], views: [] }
  } catch {
    return { version: 1, items: [], views: [] }
  }
}

const listeners = new Set<() => void>()
let cached: ShortlistStoreData | null = null
let storageWired = false

function notify(next: ShortlistStoreData) {
  cached = next
  for (const fn of [...listeners]) fn()
}

function wireStorageEvent() {
  if (storageWired || typeof addEventListener !== 'function') return
  storageWired = true
  addEventListener('storage', (e) => {
    if (e.key === SHORTLIST_KEY || e.key === null) notify(loadShortlist())
  })
}

export function getShortlistSnapshot(): ShortlistStoreData {
  if (!cached) cached = loadShortlist()
  return cached
}

export function subscribeShortlist(fn: () => void): () => void {
  wireStorageEvent()
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}

function persist(next: ShortlistStoreData, storage: StorageLike | null, syncCache: boolean): SaveResult {
  if (!storage) {
    return { ok: false, data: syncCache ? getShortlistSnapshot() : EMPTY, error: 'Browser storage is unavailable, so changes could not be saved.' }
  }
  try {
    storage.setItem(SHORTLIST_KEY, JSON.stringify(next))
    if (syncCache) notify(next)
    return { ok: true, data: next }
  } catch {
    return { ok: false, data: syncCache ? getShortlistSnapshot() : loadShortlist(storage), error: 'Could not save to browser storage (private mode or storage full).' }
  }
}

export function toggleShortlistHome(
  id: string,
  opts: { storage?: StorageLike | null; now?: string } = {},
): SaveResult & { saved: boolean } {
  const custom = 'storage' in opts
  const storage = custom ? (opts.storage ?? null) : safeStorage()
  const cur = custom ? loadShortlist(storage) : getShortlistSnapshot()
  if (!HOME_ID.test(id)) return { ok: false, data: cur, saved: false, error: 'Invalid home id.' }
  const exists = cur.items.some((x) => x.id === id)
  if (exists) {
    const next: ShortlistStoreData = { ...cur, items: cur.items.filter((x) => x.id !== id) }
    const res = persist(next, storage, !custom)
    return { ...res, saved: !res.ok }
  }
  if (cur.items.length >= MAX_SHORTLIST) {
    return { ok: false, data: cur, saved: false, error: `You can shortlist up to ${MAX_SHORTLIST} homes. Remove one first.` }
  }
  const item: ShortlistItem = { id, note: '', addedAt: opts.now ?? new Date().toISOString() }
  const next: ShortlistStoreData = { ...cur, items: [item, ...cur.items] }
  const res = persist(next, storage, !custom)
  return { ...res, saved: res.ok }
}

export function updateShortlistNote(
  id: string,
  note: string,
  opts: { storage?: StorageLike | null } = {},
): SaveResult {
  const custom = 'storage' in opts
  const storage = custom ? (opts.storage ?? null) : safeStorage()
  const cur = custom ? loadShortlist(storage) : getShortlistSnapshot()
  if (!cur.items.some((x) => x.id === id)) return { ok: false, data: cur, error: 'Home is not in shortlist.' }
  const trimmed = note.slice(0, MAX_NOTE_LEN)
  const next: ShortlistStoreData = {
    ...cur,
    items: cur.items.map((x) => (x.id === id ? { ...x, note: trimmed } : x)),
  }
  return persist(next, storage, !custom)
}

export function removeShortlistHome(
  id: string,
  opts: { storage?: StorageLike | null } = {},
): SaveResult {
  const custom = 'storage' in opts
  const storage = custom ? (opts.storage ?? null) : safeStorage()
  const cur = custom ? loadShortlist(storage) : getShortlistSnapshot()
  const next: ShortlistStoreData = { ...cur, items: cur.items.filter((x) => x.id !== id) }
  return persist(next, storage, !custom)
}

export function saveView(
  state: State,
  rawName: string,
  opts: { storage?: StorageLike | null; now?: string; id?: string } = {},
): SaveResult & { view?: SavedView } {
  const custom = 'storage' in opts
  const storage = custom ? (opts.storage ?? null) : safeStorage()
  const cur = custom ? loadShortlist(storage) : getShortlistSnapshot()
  const name = rawName.trim().slice(0, MAX_VIEW_NAME_LEN)
  if (!name) return { ok: false, data: cur, error: 'Enter a name for this saved view.' }
  if (cur.views.length >= MAX_SAVED_VIEWS) {
    return { ok: false, data: cur, error: `You can keep up to ${MAX_SAVED_VIEWS} saved views. Delete one first.` }
  }
  const now = opts.now ?? new Date().toISOString()
  const view: SavedView = {
    id: opts.id ?? `v-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    name,
    search: stateToViewSearch(state),
    savedAt: now,
  }
  const next: ShortlistStoreData = { ...cur, views: [view, ...cur.views] }
  const res = persist(next, storage, !custom)
  return res.ok ? { ...res, view } : res
}

export function deleteSavedView(
  viewId: string,
  opts: { storage?: StorageLike | null } = {},
): SaveResult {
  const custom = 'storage' in opts
  const storage = custom ? (opts.storage ?? null) : safeStorage()
  const cur = custom ? loadShortlist(storage) : getShortlistSnapshot()
  const next: ShortlistStoreData = { ...cur, views: cur.views.filter((v) => v.id !== viewId) }
  return persist(next, storage, !custom)
}

/**
 * Builds a state patch for restoring a Saved View without clobbering the visitor's persisted
 * `weights`, `places`, `look`, or `flip` unless the saved view explicitly encoded them.
 */
export function viewPatchFromSearch(search: string): Partial<State> {
  const params = new URLSearchParams(search)
  const decoded = decode(search)
  const { weights, look, flip, places: _places, ...rest } = decoded
  void _places
  const patch: Partial<State> = { ...rest, sharedPlacesOmitted: false, page: 'map', dataset: null }
  if (params.has('want')) patch.weights = weights
  if (params.has('look')) patch.look = look
  if (params.has('flip')) patch.flip = flip
  return patch
}

const mdCell = (s: string) =>
  s.replace(/[\r\n]+/g, ' ').replace(/\\/g, '\\\\').replace(/\|/g, '\\|').replace(/</g, '&lt;').replace(/>/g, '&gt;').trim()

const SOURCE_LABELS: Record<SourceKey, string> = {
  sale_hdb: 'HDB resale',
  sale_private: 'Private sales (URA)',
  rent_hdb: 'HDB rentals',
  rent_private: 'Private rentals (URA)',
}

export interface BriefInput {
  items: ShortlistItem[]
  data: Data
  index: HomeIndex
  manifest: Manifest
  ctx: Context
  flat: string | null
  areaRange?: Range
  generatedAt?: string
}

const areaPhrase = ([lo, hi]: Range) =>
  lo != null && hi != null ? `${count(lo)} to ${area(hi)}` : lo != null ? `from ${area(lo)}` : `up to ${area(hi!)}`

/** Builds a provenance-stamped Markdown research brief for the visitor's local shortlist. */
export function buildResearchBrief({ items, data, index, manifest, ctx, flat, areaRange, generatedAt }: BriefInput): string {
  const today = generatedAt ?? new Date().toISOString().slice(0, 10)
  const h = data.homes, f = figures(data, flat, ctx, areaRange), rent = ctx === 'rent'
  const sliced = isUnitSliced(data, ctx, areaRange)
  const idMap = new Map(h.id.map((id, i) => [id, i]))

  const lines: string[] = [
    '# Singapore Property Research Brief',
    '',
    `- **Revision:** \`${manifest.revision}\``,
    `- **Data as of:** ${manifest.as_of}`,
    `- **Generated:** ${today}`,
    `- **View:** ${rent ? 'Rent' : 'Buy (Sale)'}${flat ? ` · ${flatLabel(flat)} HDB flats` : ''}${sliced && areaRange ? ` · units ${areaPhrase(areaRange)}` : ''}`,
    '- **Source windows:**',
  ]
  for (const key of ['sale_hdb', 'sale_private', 'rent_hdb', 'rent_private'] as const) {
    const end = manifest.end_month[key]
    const exp = manifest.expected_by[key]
    const late = exp != null && exp < today
    lines.push(`  - ${SOURCE_LABELS[key]}: ${end != null ? `through ${month(end)}` : 'date unknown'}${late ? ' (out of date)' : ''}`)
  }
  lines.push(
    '- **Privacy:** This brief was generated locally in your browser from your local shortlist. Private places and notes are never uploaded.',
    '',
  )

  const resolved: { item: ShortlistItem; i: number }[] = []
  const missing: ShortlistItem[] = []
  for (const item of items) {
    const idx = idMap.get(item.id)
    if (idx == null) missing.push(item)
    else resolved.push({ item, i: idx })
  }

  lines.push(`## Shortlisted Homes (${resolved.length})`, '')
  if (!resolved.length) {
    lines.push('_No shortlisted homes matched the current data revision._', '')
  } else {
    const header = rent
      ? '| Home | Type | Area | Lease | Monthly rent | Rent PSF (est.) | Gross yield | Nearest station (straight line) | Basis | Private note |'
      : '| Home | Type | Area | Lease | Price PSF | Typical price | 12m change | Gross yield | Nearest station (straight line) | Basis | Private note |'
    const sep = rent
      ? '| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |'
      : '| --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |'
    lines.push(header, sep)

    for (const { item, i } of resolved) {
      const lease = leaseText(h.lease_end[i], data.asOfYear) ?? 'Unknown'
      const st = h.loc[i] !== 2 && h.station[i] != null && h.station_m[i] != null
        ? `${index.stations[h.station[i]!].name} (${h.loc[i] === 1 ? 'about ' : ''}${distance(h.station_m[i]!)})`
        : h.loc[i] === 2 ? 'Location not verified' : '–'
      const n = rent ? f.rent_n[i] : f.sale_n[i]
      const w = rent ? f.rent_w[i] : f.sale_w[i]
      const basis = n
        ? `${count(n)} ${rent ? 'rental' : 'sale'}${n === 1 ? '' : 's'} / ${w ?? 12}m${n < 3 ? ' (thin)' : ''}`
        : 'No recent deals'
      const note = item.note ? mdCell(item.note) : '–'
      if (rent) {
        lines.push(`| ${[
          mdCell(h.name[i]),
          CLASS_NAMES[h.cls[i]],
          mdCell(h.area[i] || '–'),
          lease,
          formatValue('rent', f.rent[i]),
          formatValue('rpsf', f.rent_psf[i]),
          formatValue('yld', f.yld[i]),
          mdCell(st),
          basis,
          note,
        ].join(' | ')} |`)
      } else {
        lines.push(`| ${[
          mdCell(h.name[i]),
          CLASS_NAMES[h.cls[i]],
          mdCell(h.area[i] || '–'),
          lease,
          formatValue('psf', f.psf[i]),
          formatValue('price', f.price[i]),
          formatValue('chg', f.chg[i]),
          formatValue('yld', f.yld[i]),
          mdCell(st),
          basis,
          note,
        ].join(' | ')} |`)
      }
    }
    lines.push('')
  }

  if (missing.length) {
    lines.push('## Not Found in Current Revision', '')
    for (const item of missing) {
      lines.push(`- \`${item.id}\`${item.note ? ` — ${mdCell(item.note)}` : ''}`)
    }
    lines.push('')
  }

  lines.push(
    '## Methodology & Caveats',
    '',
    '- Headline figures are medians over the latest 12 months, falling back to 36 months when fewer than 3 transactions occurred in 12 months. Thin samples (< 3 deals) are flagged.',
    ...(sliced && areaRange
      ? [`- Active floor-area slice (units ${areaPhrase(areaRange)}): active-context medians and deal counts reflect matching units only; 12-month change and gross yield remain whole-building figures.`]
      : []),
    '- Private rental floor areas are reported by URA in bands (midpoints or open-ended); rent per sq ft and gross yield are estimates and are withheld when sample counts are below 3 or typical sold vs rented sizes differ by more than 25%.',
    '- Station distances are straight-line estimates, not walking routes. Verify school distance bands directly with OneMap.',
    '- Remaining lease is measured from the `as_of` year; Freehold and 999-year leases are labelled separately from finite leaseholds.',
    '',
  )
  return lines.join('\n')
}
