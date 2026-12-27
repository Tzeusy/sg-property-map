import { hasMeasure, MEASURES } from './measures'
import { LOOKS, type Look, type Measure, type Place, type Range, type RangeKey, type State, type View } from './types'

export const HOME_VIEW: View = { lat: 1.3521, lon: 103.8198, zoom: 10.6, pitch: 0, bearing: 0 }
export const MAX_COMPARE = 4
const RANGE_KEYS: RangeKey[] = ['psf', 'price', 'chg', 'yld', 'psf_yr', 'station', 'match', 'rent', 'rpsf', 'area', 'lease', 'n']
const RETIRED_WEIGHTS = new Set(['school_quality'])

export const defaultState = (): State => ({
  ctx: 'sale', measure: 'psf', classes: [], flat: null, tenure: null, ranges: {}, every: false, reverse: false, year: null, look: 'teal', flip: false, spans: {},
  weights: {}, places: [], sharedPlacesOmitted: false, home: null, compare: [], view: { ...HOME_VIEW }, page: 'map', dataset: null,
})

const finite = (raw: string | null | undefined, lo: number, hi: number): number | null => {
  if (raw == null || raw.trim() === '') return null
  const v = Number(raw)
  return Number.isFinite(v) && v >= lo && v <= hi ? v : null
}
const trim = (v: number, dp: number) => String(Number(v.toFixed(dp)))
const ID = /^[\p{L}\p{N}][\p{L}\p{N}-]{0,120}$/u

export function encode(s: State, opts: { includePlaces?: boolean } = {}): string {
  const q: [string, string][] = []
  if (s.page !== 'map') q.push(['page', s.page])
  if (s.page === 'catalog' && s.dataset) q.push(['data', s.dataset])
  if (s.ctx !== 'sale') q.push(['for', s.ctx])
  if (s.measure !== MEASURES[s.ctx][0].key) q.push(['by', s.measure])
  if (s.classes.length) q.push(['type', s.classes.join('.')])
  if (s.flat) q.push(['flat', s.flat])
  if (s.tenure) q.push(['tenure', s.tenure])
  for (const k of RANGE_KEYS) {
    const r = s.ranges[k]
    if (r) q.push([k, `${r[0] == null ? '' : trim(r[0], 4)}~${r[1] == null ? '' : trim(r[1], 4)}`])
  }
  if (s.every) q.push(['every', '1'])
  if (s.reverse) q.push(['order', 'reverse'])
  if (s.year != null) q.push(['year', String(s.year)])
  if (s.look !== 'teal') q.push(['look', s.look])
  if (s.flip) q.push(['flip', '1'])
  const spans = Object.entries(s.spans).map(([k, [a, b]]) => `${k}~${trim(a, 4)}~${trim(b, 4)}`)
  if (spans.length) q.push(['span', spans.join(',')])
  const w = Object.entries(s.weights).filter(([k, v]) => !RETIRED_WEIGHTS.has(k) && v > 0).sort(([a], [b]) => (a < b ? -1 : 1))
  if (w.length) q.push(['want', w.map(([k, v]) => `${k}~${trim(v, 0)}`).join('.')])
  if (s.places.length || s.sharedPlacesOmitted) {
    if (opts.includePlaces && s.places.length)
      q.push(['places', s.places.map((p) => [encodeURIComponent(p.name).replace(/[.~]/g, (c) => (c === '.' ? '%2E' : '%7E')), trim(p.lat, 5).replace('.', '_'), trim(p.lon, 5).replace('.', '_'), p.weight].join('~')).join('.')])
    else if (s.places.some((p) => p.weight > 0) || s.sharedPlacesOmitted) q.push(['private', '1'])
  }
  if (s.home) q.push(['home', s.home])
  if (s.compare.length) q.push(['compare', s.compare.join('.')])
  const v = s.view
  const at = [trim(v.lat, 5), trim(v.lon, 5), trim(v.zoom, 2)]
  if (v.pitch || v.bearing) at.push(trim(v.pitch, 0), trim(v.bearing, 0))
  if (at.join() !== [HOME_VIEW.lat, HOME_VIEW.lon, HOME_VIEW.zoom].join()) q.push(['at', at.join(',')])
  return q.length ? `?${q.map(([k, x]) => `${k}=${encodeURIComponent(x).replace(/%2C/g, ',').replace(/%7E/g, '~')}`).join('&')}` : ''
}

function readView(raw: string | null): View | null {
  if (!raw) return null
  const p = raw.split(',')
  const lat = finite(p[0], 1.1, 1.6), lon = finite(p[1], 103.4, 104.3), zoom = finite(p[2], 8, 19)
  if (lat == null || lon == null || zoom == null) return null
  return { lat, lon, zoom, pitch: finite(p[3], 0, 70) ?? 0, bearing: finite(p[4], -360, 360) ?? 0 }
}

/** Rejects blank strings, booleans, non-finite values and coordinates outside Singapore bounds. */
export function isValidSgCoord(lat: unknown, lon: unknown): boolean {
  if (lat == null || lon == null || typeof lat === 'boolean' || typeof lon === 'boolean') return false
  const la = String(lat).trim(), lo = String(lon).trim()
  return finite(la, 1.1, 1.6) != null && finite(lo, 103.4, 104.3) != null
}

/** Unusable values are dropped one by one, so a damaged link still opens as far as it can. */
export function decode(search: string): State {
  const q = new URLSearchParams(search)
  const s = defaultState()
  if ([...q.keys()].some((k) => k.startsWith('m.'))) readPreviousVersion(q, s)
  const page = q.get('page')
  if (page === 'compare' || page === 'catalog') s.page = page
  const data = q.get('data')
  if (s.page === 'catalog' && data && /^[a-z_]{1,60}$/.test(data)) s.dataset = data
  if (q.has('for')) s.ctx = q.get('for') === 'rent' ? 'rent' : 'sale'
  const by = q.get('by')
  s.measure = by && hasMeasure(s.ctx, by) ? by : hasMeasure(s.ctx, s.measure) ? s.measure : MEASURES[s.ctx][0].key
  s.classes = [...new Set((q.get('type') ?? '').split('.').filter((x) => /^[0-3]$/.test(x)).map(Number))].sort()
  const flat = q.get('flat')
  if (flat && /^[A-Z0-9 -]{1,30}$/.test(flat)) s.flat = flat
  const tenure = q.get('tenure')
  if (tenure === 'fh' || tenure === 'lh') s.tenure = tenure
  for (const k of RANGE_KEYS) {
    const raw = q.get(k)
    if (raw == null || !raw.includes('~')) continue
    const [a, b] = raw.split('~')
    const r: Range = [finite(a, -1e9, 1e9), finite(b, -1e9, 1e9)]
    if ((r[0] == null && r[1] == null) || (r[0] != null && r[1] != null && r[0] > r[1])) continue
    s.ranges[k] = r
  }
  s.every = q.get('every') === '1'
  s.reverse = q.get('order') === 'reverse'
  const year = finite(q.get('year'), 1990, 2100)
  if (year != null && Number.isInteger(year)) s.year = year
  const look = q.get('look') as Look
  if (LOOKS.includes(look)) s.look = look
  s.flip = q.get('flip') === '1'
  for (const part of (q.get('span') ?? '').split(',')) {
    const [k, a, b] = part.split('~'), span = cleanSpan(k as Measure, finite(a, -1e9, 1e9), finite(b, -1e9, 1e9))
    if (span && (hasMeasure('sale', k) || hasMeasure('rent', k))) s.spans[k] = span
  }
  for (const part of (q.get('want') ?? '').split('.')) {
    const [k, v] = part.split('~')
    const w = finite(v, 0, 100)
    if (/^[a-z_]{1,40}$/.test(k) && !RETIRED_WEIGHTS.has(k) && w) s.weights[k] = w
  }
  for (const part of (q.get('places') ?? '').split('.').slice(0, 10)) {
    const place = readPlace(part)
    if (place) s.places.push(place)
  }
  s.sharedPlacesOmitted = q.get('private') === '1'
  const home = q.get('home')
  if (home && ID.test(home)) s.home = home
  s.compare = [...new Set((q.get('compare') ?? '').split('.').filter((x) => ID.test(x)))].slice(0, MAX_COMPARE)
  s.view = readView(q.get('at')) ?? s.view
  return s
}

/** Change keeps zero in the middle, or a small fall could take a rising colour. */
export function cleanSpan(measure: Measure, lo: number | null, hi: number | null): [number, number] | null {
  if (lo == null || hi == null || lo >= hi) return null
  if (measure !== 'chg') return [lo, hi]
  const far = Math.max(Math.abs(lo), Math.abs(hi))
  return [-far, far]
}

function readPlace(raw: string): Place | null {
  const [name, a, o, w] = raw.split('~')
  const lat = finite(a?.replace('_', '.'), 1.1, 1.6), lon = finite(o?.replace('_', '.'), 103.4, 104.3)
  if (!name || lat == null || lon == null) return null
  try {
    return { name: decodeURIComponent(name).slice(0, 60), lat, lon, weight: finite(w, 0, 100) ?? 50 }
  } catch {
    return null
  }
}

function readPreviousVersion(q: URLSearchParams, s: State): void {
  s.ctx = q.get('m.mode') === 'buy' ? 'sale' : 'rent'
  const lat = finite(q.get('m.lat'), 1.1, 1.6), lon = finite(q.get('m.lon'), 103.4, 104.3)
  const zoom = finite(q.get('m.z'), 9, 19)
  if (lat != null && lon != null) s.view = { ...s.view, lat, lon, zoom: 12 }
  if (zoom != null) s.view = { ...s.view, zoom: zoom - 1 } // that map counted zoom on tiles half as wide
  try {
    s.weights = previousWeights(JSON.parse(q.get('m.aw') ?? '{}'))
  } catch { /* unreadable weights are ignored */ }
  if (q.get('m.hm') === 'accessibility') s.measure = 'match'
}

/** The previous version scored a few things twice; the pairs are one priority now. */
const RENAMED: Record<string, string> = { mrt: 'train_station', train_station_exit: 'train_station', childcare: 'preschool' }
export function previousWeights(raw: unknown): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [k, v] of Object.entries(cleanWeights(raw))) out[RENAMED[k] ?? k] = Math.max(v, out[RENAMED[k] ?? k] ?? 0)
  return out
}

export function cleanWeights(raw: unknown): Record<string, number> {
  const out: Record<string, number> = {}
  if (raw == null || typeof raw !== 'object') return out
  for (const [k, v] of Object.entries(raw))
    if (/^[a-z_]{1,40}$/.test(k) && !RETIRED_WEIGHTS.has(k) && typeof v === 'number' && v > 0 && v <= 100) out[k] = v
  return out
}
