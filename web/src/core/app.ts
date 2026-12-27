import { cleanWeights, decode, previousWeights, encode, HOME_VIEW, MAX_COMPARE } from './address'
import { evaluate, summarise, type Bounds, type Data, type Result, type Summary } from './evidence'
import { MEASURES } from './measures'
import { openData, UnsupportedProduct, type Loader } from './load'
import { buildSearch, type Search } from './search'
import { createStore, nextFrame, type Schedule, type Store } from './store'
import { LOOKS, type Context, type HomeIndex, type Look, type Place, type State, type View } from './types'

export interface Counters { requests: Record<string, number>; derivations: number; mapUpdates: number; frames: number; maxMapUpdatesPerFrame: number; dropped: number }
export interface Problem { id: string; text: string }
export type MapStatus = 'waiting' | 'loading' | 'ready' | 'unavailable'

/** What the screen shows now. Replaced as a whole, once per frame. */
export interface Shown {
  phase: 'loading' | 'ready' | 'failed'
  state: State
  index: HomeIndex | null
  data: Data | null
  result: Result | null
  summary: Summary | null
  bounds: Bounds | null
  home: number | null
  compare: number[]
  map: MapStatus
  problems: Problem[]
  /** The priorities came from a link; the visitor's own are untouched. */
  linked: boolean
  busy: string[]
  theme: 'light' | 'dark'
  revision: string | null
}

/** A temporary map pin dropped from a home's nearby items or comparables. */
export interface MapPin {
  lat: number
  lon: number
  label: string
  detail?: string
  from?: [number, number]
}

export type FacilityKind = 'supermarket' | 'hawker' | 'mall' | 'park' | 'primary_school' | 'station'
export interface FacilityPoint {
  kind: FacilityKind
  name: string
  lat: number
  lon: number
  detail?: string
}
export interface LocateRing {
  lat: number
  lon: number
  radiusM: number
  items: FacilityPoint[]
}

/** The map, seen from here: something to draw on that reports when it has caught up. */
export interface Surface {
  draw: (shown: Shown, sequence: number) => void
  setHover: (home: number | null) => void
  setPin: (pin: MapPin | null, frame?: boolean) => void
  setFacilities: (items: FacilityPoint[]) => void
  setLocate: (ring: LocateRing | null) => void
  goTo: (view: View, animate: boolean) => void
  /** Call when a panel opened, closed or changed height. */
  fit: () => void
  settledAt: () => number
  drawn: () => { home: number; bucket: number; shape: 'point' | 'building' }[]
  areasDrawn: () => { value: string; count: number; bucket: number }[]
  renderer: () => string
  /** Visible size in pixels; a map that is drawn but has no room is not a map. */
  size: () => [number, number]
  /** Whether the background map has finished arriving; homes do not wait for it. */
  background: () => boolean
  /** Buildings drawn around the homes, on the background map. */
  surroundings: () => number
  destroy: () => void
}

export interface App {
  shown: Store<Shown>
  hover: Store<number | null>
  /** The latest request, ahead of `shown` by up to a frame. Only controls read it, so they never lag the hand. */
  intent: Store<State>
  counters: Counters
  loader: () => Loader | null
  search: Search
  update: (patch: Partial<State>, how?: 'push' | 'replace') => void
  retry: () => void
  setTheme: (t: 'light' | 'dark') => void
  attach: (s: Surface) => void
  mapStatus: (s: MapStatus) => void
  moved: (view: View, bounds: Bounds) => void
  problem: (id: string, text: string | null) => void
  need: (what: 'signals' | 'trends' | 'flats' | 'units') => Promise<void>
  link: (includePlaces: boolean) => string
  /** Ends the use of a link's priorities: return to the visitor's own, or save the link's as theirs. */
  settlePriorities: (use: 'own' | 'link') => void
  /** Marks work in progress until the returned function is called. */
  hold: (kind: string) => () => void
  settled: () => boolean
  whenSettled: (ms?: number) => Promise<void>
  sequence: () => number
  surface: () => Surface | null
}

const KEYS = { theme: 'spm.theme', look: 'spm.colours', want: 'spm.priorities', oldTheme: 'property_agent_theme', oldWeights: 'property_agent:accessibility:anonymous' }
const read = (key: string): string | null => { try { return localStorage.getItem(key) } catch { return null } }
const write = (key: string, value: string) => { try { localStorage.setItem(key, value) } catch { /* works without storage */ } }
const parse = (raw: string | null): unknown => { try { return raw ? JSON.parse(raw) : null } catch { return null } }

const cleanPlaces = (raw: unknown): Place[] =>
  (Array.isArray(raw) ? raw : []).filter((p): p is Place =>
    p != null && typeof p.name === 'string' && [p.lat, p.lon, p.weight].every((v: unknown) => typeof v === 'number' && Number.isFinite(v))).slice(0, 10)

/** What the address leaves out for privacy, kept by the browser with each history entry so a reload loses nothing. */
interface Aside { places: Place[]; omitted: boolean; linked: boolean }
const aside = (): Aside | null => {
  const a = (history.state as { map?: Aside } | null)?.map
  return a ? { places: cleanPlaces(a.places), omitted: a.omitted === true, linked: a.linked === true } : null
}
const hasPriorities = (p: Pick<State, 'weights' | 'places'>) => Object.keys(p.weights).length > 0 || p.places.length > 0

export function savedPriorities(): { weights: Record<string, number>; places: Place[] } {
  const own = parse(read(KEYS.want)) as { weights?: unknown; places?: unknown } | null
  if (own && typeof own === 'object') {
    return { weights: cleanWeights(own.weights), places: cleanPlaces(own.places) }
  }
  const old = parse(read(KEYS.oldWeights)) as { weights?: unknown } | null
  return { weights: previousWeights(old?.weights), places: [] }
}

function savedLook(): Partial<Pick<State, 'look' | 'flip'>> {
  const own = parse(read(KEYS.look)) as { look?: unknown; flip?: unknown } | null
  return own && LOOKS.includes(own.look as Look) ? { look: own.look as Look, flip: own.flip === true } : {}
}

/** Products the page can do without, as a visitor knows them. */
const NAMES: Record<string, string> = {
  home_signals: 'place scores', home_trends: 'yearly prices', home_flat_types: 'flat types', home_transactions: 'transactions', home_footprints: 'building shapes', transit: 'train lines', catalog: 'data catalog',
}
const SAME = ['ctx', 'measure', 'classes', 'flat', 'tenure', 'ranges', 'reverse', 'year', 'look', 'flip', 'spans', 'weights', 'places'] as const

declare global { interface Window { early?: { manifest?: Promise<Response>; index?: Promise<Response> } } }
/** Uses the requests index.html already started, once each. */
const get: typeof fetch = (url, init) => {
  const early = window.early, which = String(url).endsWith('/manifest.json') ? 'manifest' : String(url).includes('/home-index') ? 'index' : null
  const started = which && early?.[which]
  if (!started) return fetch(url, init)
  delete early[which]
  return started.then((r) => (r.url === String(url) ? r : fetch(url, init)), () => fetch(url, init))
}

export function createApp(base: string, schedule: Schedule = nextFrame): App {
  const counters: Counters = { requests: {}, derivations: 0, mapUpdates: 0, frames: 0, maxMapUpdatesPerFrame: 0, dropped: 0 }
  let state = decode(location.search)
  // A shared link's priorities apply to this visit only; the visitor's own are saved when they edit them here.
  const kept = aside()
  let linked = kept ? kept.linked : hasPriorities(state) || state.sharedPlacesOmitted
  if (kept) state = { ...state, places: kept.places, sharedPlacesOmitted: kept.omitted }
  else if (!linked) state = { ...state, ...savedPriorities() }
  // A link's own colours win for this visit; otherwise the visitor's last choice applies.
  if (state.look === 'teal' && !state.flip) state = { ...state, ...savedLook() }
  let theme: 'light' | 'dark' = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
  let loader: Loader | null = null
  let index: HomeIndex | null = null
  let data: Data | null = null
  let ids = new Map<string, number>()
  let phase: Shown['phase'] = 'loading'
  let bounds: Bounds | null = null
  let map: MapStatus = 'waiting'
  let problems: Problem[] = []
  let surface: Surface | null = null
  let mapView: View = state.view
  let marked = false
  let wanted = 1, applied = 0, queued = false
  let previous: { data: Data; result: Result; summary: Summary; bounds: Bounds | null } | null = null
  const busy = new Map<string, number>()
  const waiting = new Set<() => void>()
  let searchFn: Search = () => []

  const snapshot = (): Shown => {
    let result: Result | null = null, summary: Summary | null = null
    if (data) {
      const p = previous
      if (p && p.data === data && SAME.every((k) => p.result.state[k] === state[k])) {
        result = p.result
        summary = p.bounds === bounds ? p.summary : summarise(data, result, bounds)
      } else {
        counters.derivations++
        result = evaluate(data, state)
        summary = summarise(data, result, bounds)
      }
      previous = { data, result, summary, bounds }
    }
    return {
      phase, state, index, data, result, summary, bounds, map, problems, theme, linked,
      home: state.home != null ? (ids.get(state.home) ?? null) : null,
      compare: state.compare.map((id) => ids.get(id)).filter((i): i is number => i != null),
      busy: [...busy.keys()], revision: loader?.manifest.revision ?? null,
    }
  }
  const shown = createStore<Shown>(snapshot())
  const hover = createStore<number | null>(null)
  const intent = createStore<State>(state)

  const isSettled = () =>
    applied === wanted && phase !== 'loading' && busy.size === 0 &&
    (state.page !== 'map' || map === 'unavailable' || phase === 'failed' || (map === 'ready' && surface != null && surface.settledAt() === applied))
  const checkWaiting = () => { if (isSettled()) for (const fn of [...waiting]) fn() }

  const change = () => {
    wanted++
    intent.set(state)
    if (queued) { counters.dropped++; return }
    queued = true
    schedule(() => {
      queued = false
      counters.frames++
      const sequence = wanted
      const before = counters.mapUpdates
      const next = snapshot()
      shown.set(next)
      applied = sequence
      if (next.result && !marked) { marked = true; requestAnimationFrame(() => performance.mark('homes-shown')) }
      if (surface && map === 'ready' && next.result) {
        if (state.view !== mapView) { mapView = state.view; surface.goTo(state.view, true) }
        surface.draw(next, sequence)
      }
      counters.maxMapUpdatesPerFrame = Math.max(counters.maxMapUpdatesPerFrame, counters.mapUpdates - before)
      checkWaiting()
    })
  }

  const begin = (kind: string) => { busy.set(kind, (busy.get(kind) ?? 0) + 1) }
  const end = (kind: string) => {
    const left = (busy.get(kind) ?? 1) - 1
    if (left) busy.set(kind, left)
    else busy.delete(kind)
    change()
  }

  const beside = (): { map: Aside } => ({ map: { places: state.places, omitted: state.sharedPlacesOmitted, linked } })
  let addressTimer: ReturnType<typeof setTimeout> | undefined
  const writeAddress = (how: 'push' | 'replace') => {
    clearTimeout(addressTimer)
    const go = () => {
      const url = `${location.pathname}${encode(state)}`, same = url === `${location.pathname}${location.search}`
      if (same && JSON.stringify(history.state) === JSON.stringify(beside())) return
      if (how === 'push' && !same) history.pushState(beside(), '', url)
      else history.replaceState(beside(), '', url)
    }
    // Browsers limit how often the address may change, so continuous edits are written once they pause.
    if (how === 'push') go()
    else addressTimer = setTimeout(go, 150)
  }
  const flushAddress = () => { clearTimeout(addressTimer); history.replaceState(beside(), '', `${location.pathname}${encode(state)}`) }

  const problem = (id: string, text: string | null) => {
    const has = problems.find((p) => p.id === id)
    if (has?.text === text || (!has && !text)) return
    problems = problems.filter((p) => p.id !== id)
    if (text) problems = [...problems, { id, text }]
    change()
  }

  const hold: App['hold'] = (kind) => {
    begin(kind)
    let held = true
    return () => { if (held) { held = false; end(kind) } }
  }

  const need: App['need'] = async (what) => {
    if (!loader || !data || (what !== 'units' && data[what])) return
    const texts = { signals: 'Place scores', trends: 'Yearly prices', flats: 'Flat types', units: 'Unit sizes' }
    const ctx = state.ctx, cur = loader
    if (what === 'units' && (!cur.has(`home_unit_${ctx}`) || data.unitSlice?.[ctx])) return
    const done = what === 'units' ? hold(what) : null
    try {
      if (what === 'units') {
        const [u, m] = await Promise.all([cur.unitTransactions(ctx), import('./unitSlice')])
        if (loader === cur && data) data = { ...data, unitSlice: { ...data.unitSlice, [ctx]: u, slice: m.sliceFigures } }
      } else {
        const value = await cur[what]()
        if (loader === cur && data) data = { ...data, [what]: value }
        if (what === 'flats' && state.flat && !data.flats?.by_type[state.flat]) { state = { ...state, flat: null }; writeAddress('replace') }
        if (what === 'trends' && state.year != null && !data.trends?.years.includes(state.year)) { state = { ...state, year: null }; writeAddress('replace') }
      }
      problem(what, null)
    } catch (e) {
      problem(what, e instanceof UnsupportedProduct ? null : `${texts[what]} could not be loaded.`)
    } finally {
      if (done) done()
      else change()
    }
  }
  const needForState = () => {
    if (state.flat && data?.flats && !data.flats.by_type[state.flat]) { state = { ...state, flat: null }; writeAddress('replace') }
    if (state.year != null && data?.trends && !data.trends.years.includes(state.year)) { state = { ...state, year: null }; writeAddress('replace') }
    if (state.measure === 'match' || state.ranges.match || state.home || state.page === 'compare') void need('signals')
    if (state.year != null || state.home || state.page === 'compare') void need('trends')
    if (state.flat) void need('flats')
    const a = state.ranges.area
    if (a && (a[0] != null || a[1] != null)) void need('units')
    else problem('units', null)
  }

  const start = async () => {
    phase = 'loading'
    problem('index', null)
    change()
    try {
      loader = await openData(base, {
        onRequest: (kind) => { counters.requests[kind] = (counters.requests[kind] ?? 0) + 1; begin(kind) },
        onSettled: end,
      }, get)
      index = await loader.index()
      data = { homes: index.homes, asOfYear: Number(loader.manifest.as_of.slice(0, 4)) }
      ids = new Map(index.homes.id.map((id, i) => [id, i]))
      searchFn = buildSearch(index)
      const newer = Object.keys(NAMES).filter((k) => loader!.manifest.products[k] && !loader!.has(k)).map((k) => NAMES[k])
      problem('version', newer.length ? `This page is too old to read the current ${newer.join(', ')}. Reload to update.` : null)
      phase = 'ready'
      if (state.home && !ids.has(state.home)) problem('home', 'The home in this link is not in the current data.')
      if (state.flat && !loader.has('home_flat_types')) state = { ...state, flat: null }
      if (state.year != null && !loader.has('home_trends')) state = { ...state, year: null }
      needForState()
    } catch (e) {
      phase = 'failed'
      problems = [{ id: 'index', text: e instanceof UnsupportedProduct ? 'Prices are unavailable: the published data needs a newer version of this page. Reload to update.' : 'Prices are unavailable: the data could not be loaded.' }]
    }
    change()
  }

  const update: App['update'] = (patch, how = 'replace') => {
    const next = { ...state, ...patch }
    if (patch.ctx && patch.ctx !== state.ctx) Object.assign(next, contextChange(state, patch.ctx, patch))
    if (patch.weights || patch.places) {
      if (linked && !hasPriorities(savedPriorities())) linked = false
      if (!linked) {
        next.sharedPlacesOmitted = false
        write(KEYS.want, JSON.stringify({ weights: next.weights, places: next.places }))
      }
    }
    if (patch.look || patch.flip != null) write(KEYS.look, JSON.stringify({ look: next.look, flip: next.flip }))
    if (how === 'push') flushAddress()
    state = next
    if (patch.home !== undefined) problem('home', null)
    writeAddress(how)
    needForState()
    change()
  }

  addEventListener('popstate', () => {
    // Going back returns to an earlier view, not to earlier priorities or colours.
    const { places, weights, sharedPlacesOmitted, look, flip } = state
    state = { ...decode(location.search), look, flip, places, weights, sharedPlacesOmitted }
    writeAddress('replace')
    needForState()
    change()
  })

  void start()
  return {
    shown, hover, intent, counters, update, problem, need,
    loader: () => loader,
    search: (q, limit) => searchFn(q, limit),
    retry: () => void start(),
    setTheme: (t) => {
      theme = t
      document.documentElement.dataset.theme = t
      write(KEYS.theme, t)
      change()
    },
    attach: (s) => { surface = s; hover.subscribe(() => s.setHover(hover.get())) },
    mapStatus: (s) => { map = s; change() },
    moved: (raw, b) => {
      bounds = b
      // Kept as precisely as the address keeps it, so a shared link opens on the same view.
      const to = (v: number, dp: number) => Number(v.toFixed(dp))
      const view = { lat: to(raw.lat, 5), lon: to(raw.lon, 5), zoom: to(raw.zoom, 2), pitch: to(raw.pitch, 0), bearing: to(raw.bearing, 0) }
      mapView = view
      state = { ...state, view }
      writeAddress('replace')
      change()
    },
    hold,
    link: (includePlaces) => `${location.origin}${location.pathname}${encode(state, { includePlaces })}`,
    settlePriorities: (use) => {
      if (use === 'own') state = { ...state, ...savedPriorities() }
      else write(KEYS.want, JSON.stringify({ weights: state.weights, places: state.places }))
      state = { ...state, sharedPlacesOmitted: false }
      linked = false
      writeAddress('replace')
      change()
    },
    settled: isSettled,
    whenSettled: (ms = 15000) => new Promise((resolve, reject) => {
      let calm = 0
      // Showing a state can itself start work, such as a panel asking for its rows, so it must hold for a few frames.
      const done = () => {
        if (!isSettled()) { calm = 0; return }
        if (++calm < 3) { schedule(done); return }
        finish()
      }
      const finish = () => { waiting.delete(done); clearTimeout(timer); clearInterval(poll); resolve() }
      const poll = setInterval(checkWaiting, 50)
      const timer = setTimeout(() => {
        waiting.delete(done)
        clearInterval(poll)
        reject(new Error(`Not settled after ${ms} ms: ${JSON.stringify({ wanted, applied, phase, map, busy: [...busy.keys()], drawn: surface?.settledAt() })}`))
      }, ms)
      waiting.add(done)
      done()
    }),
    sequence: () => wanted,
    surface: () => surface,
  }
}

/** Sale and rent share location, class filters and selection, but not price filters or price measures. */
export function contextChange(s: State, ctx: Context, patch: Partial<State>): Partial<State> {
  const keep = patch.measure ?? s.measure
  const measure = MEASURES[ctx].some((m) => m.key === keep) ? keep : MEASURES[ctx][0].key
  const ranges = { ...(patch.ranges ?? s.ranges) }
  for (const k of ctx === 'rent' ? (['psf', 'price', 'chg', 'psf_yr'] as const) : (['rent', 'rpsf'] as const)) delete ranges[k]
  return { measure, ranges, reverse: false }
}
export function toggleCompare(s: State, id: string): { compare: string[]; full: boolean } {
  if (s.compare.includes(id)) return { compare: s.compare.filter((x) => x !== id), full: false }
  if (s.compare.length >= MAX_COMPARE) return { compare: s.compare, full: true }
  return { compare: [...s.compare, id], full: false }
}
export const islandView = (): View => ({ ...HOME_VIEW })
