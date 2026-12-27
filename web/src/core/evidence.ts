import { measureInfo } from './measures'
import { month } from './format'
import type { Context, FlatTypes, Homes, Manifest, Measure, N, Place, Range, RangeKey, Signals, SourceKey, State, Trends, UnitTransactions } from './types'

export const THIN = 3
export const BUCKETS = 7
/** Change is judged around zero, so its steps are fixed rather than taken from the data. */
const CHANGE_STEPS = [-0.1, -0.05, -0.01, 0.01, 0.05, 0.1]

export type SliceFn = (d: Data, base: Figures, units: UnitTransactions, ctx: Context, areaRange: Range, flat: string | null) => Figures
export interface UnitSliceData { sale?: UnitTransactions | null; rent?: UnitTransactions | null; slice?: SliceFn }
export interface Data {
  homes: Homes
  asOfYear: number
  trends?: Trends
  signals?: Signals
  flats?: FlatTypes
  unitSlice?: UnitSliceData
}
/** The current figures for each home: whole-home figures, or one flat type's or unit-area slice's when that filter is on. */
export interface Figures {
  psf: N[]; price: N[]; sale_n: N[]; sale_w: N[]; sale_area: N[]
  rent: N[]; rent_psf: N[]; rent_n: N[]; rent_w: N[]; rent_area: N[]; chg: N[]; chg_n0: N[]; chg_n1: N[]; chg_mix: N[]; yld: N[]
}

const blank = (n: number): N[] => new Array<N>(n).fill(null)
const flatCache = new WeakMap<FlatTypes, Map<string, Figures>>()
const flatMaskCache = new WeakMap<FlatTypes, Map<string, Uint8Array>>()
export const isUnitSliced = (d: Data, ctx?: Context, r?: Range): boolean =>
  Boolean(ctx && r && (r[0] != null || r[1] != null) && d.unitSlice?.[ctx] && d.unitSlice.slice)

const nothing = (n: number): Figures => {
  const b = blank(n)
  return { psf: b, price: b, sale_n: b, sale_w: b, sale_area: b, rent: b, rent_psf: b, rent_n: b, rent_w: b, rent_area: b, chg: b, chg_n0: b, chg_n1: b, chg_mix: b, yld: b }
}

function flatMask(d: Data, flat: string): Uint8Array {
  const n = d.homes.id.length
  if (!d.flats) return new Uint8Array(n)
  let cache = flatMaskCache.get(d.flats)
  if (!cache) flatMaskCache.set(d.flats, (cache = new Map()))
  let mask = cache.get(flat)
  if (!mask) {
    mask = new Uint8Array(n)
    const members = d.flats.by_type[flat]?.homes
    if (members) for (const idx of members) mask[idx] = 1
    cache.set(flat, mask)
  }
  return mask
}

export function figures(d: Data, flat: string | null, ctx?: Context, areaRange?: Range): Figures {
  const h = d.homes
  let base: Figures
  if (!flat) {
    base = h
  } else {
    const t = d.flats?.by_type[flat]
    if (!d.flats || !t) {
      base = nothing(h.id.length) // never another type's figures under this type's name
    } else {
      let cache = flatCache.get(d.flats)
      if (!cache) flatCache.set(d.flats, (cache = new Map()))
      let f = cache.get(flat)
      if (!f) {
        const n = h.id.length
        const spread = (src: N[]) => {
          const out = blank(n)
          t.homes.forEach((i, k) => (out[i] = src[k]))
          return out
        }
        f = {
          psf: spread(t.psf), price: spread(t.price), sale_n: spread(t.sale_n), sale_w: spread(t.sale_w), sale_area: spread(t.sale_area),
          rent: spread(t.rent), rent_psf: blank(n), rent_n: spread(t.rent_n), rent_w: spread(t.rent_w), rent_area: blank(n), chg: spread(t.chg),
          chg_n0: t.chg_n0 ? spread(t.chg_n0) : blank(n), chg_n1: t.chg_n1 ? spread(t.chg_n1) : blank(n), chg_mix: t.chg_mix ? spread(t.chg_mix) : blank(n),
          yld: spread(t.yld),
        }
        cache.set(flat, f)
      }
      base = f
    }
  }
  return isUnitSliced(d, ctx, areaRange)
    ? d.unitSlice!.slice!(d, base, d.unitSlice![ctx!]!, ctx!, areaRange!, flat)
    : base
}

export function yearly(d: Data, kind: 'psf' | 'rent', flat: string | null): { v: N[][]; n: N[][] } | null {
  if (!d.trends) return null
  const t = flat ? d.flats?.by_type[flat] : undefined
  if (flat && !t) return null
  if (!t) return { v: d.trends[kind], n: d.trends[`${kind}_n`] }
  const n = d.homes.id.length
  const spread = (rows: N[][]) => rows.map((row) => {
    const out = blank(n)
    t.homes.forEach((i, k) => (out[i] = row[k]))
    return out
  })
  return { v: spread(t.years[kind]), n: spread(t.years[`${kind}_n`]) }
}

const RAD = Math.PI / 180
export function metres(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const x = (lon2 - lon1) * Math.cos(((lat1 + lat2) / 2) * RAD) * 111320
  return Math.hypot(x, (lat2 - lat1) * 110574)
}
/** 100 on the doorstep, 50 at 3 km, near zero beyond 12 km. */
export const closeness = (m: number) => 100 * 2 ** (-m / 3000)

export interface MatchPart { key: string; name: string; weight: number; score: N; points: number }
export function matchParts(d: Data, i: number, weights: Record<string, number>, places: Place[]): MatchPart[] {
  const failed = d.homes.loc[i] === 2
  const parts: MatchPart[] = []
  d.signals?.dims.forEach((dim, k) => {
    const w = weights[dim.code]
    if (!w) return
    if (failed && dim.code !== 'value_for_money') return
    parts.push({ key: `dim:${dim.code}`, name: dim.name, weight: w, score: d.signals!.scores[k][i], points: 0 })
  })
  if (!failed) {
    places.forEach((p, idx) => {
      if (p.weight) parts.push({ key: `place:${idx}:${p.name}`, name: p.name, weight: p.weight, score: closeness(metres(p.lat, p.lon, d.homes.lat[i], d.homes.lon[i])), points: 0 })
    })
  }
  const total = parts.reduce((a, p) => a + (p.score == null ? 0 : p.weight), 0)
  for (const p of parts) p.points = p.score == null || !total ? 0 : (p.score * p.weight) / total
  return parts
}
export function matchScores(d: Data, weights: Record<string, number>, places: Place[]): N[] {
  const h = d.homes, n = h.id.length, sum = new Float64Array(n), tot = new Float64Array(n)
  const wanted = places.filter((p) => p.weight)
  d.signals?.dims.forEach((dim, k) => {
    const w = weights[dim.code]
    if (!w) return
    const row = d.signals!.scores[k], allowFailed = dim.code === 'value_for_money'
    for (let i = 0; i < n; i++) {
      if (h.loc[i] === 2 && !allowFailed) continue
      const s = row[i]
      if (s != null) { sum[i] += s * w; tot[i] += w }
    }
  })
  for (const p of wanted)
    for (let i = 0; i < n; i++) {
      if (h.loc[i] === 2) continue
      sum[i] += closeness(metres(p.lat, p.lon, h.lat[i], h.lon[i])) * p.weight
      tot[i] += p.weight
    }
  return Array.from({ length: n }, (_, i) => (tot[i] ? sum[i] / tot[i] : null))
}

/** Sale PSF divided by remaining finite leasehold years (excludes freehold, 999-yr, unknown, and <1 yr left). */
export function psfPerLeaseYear(psf: N, leaseEnd: N, asOfYear: number): N {
  if (psf == null || leaseEnd == null || leaseEnd <= 0 || leaseEnd >= 9999) return null
  const left = leaseEnd - asOfYear
  return left < 1 ? null : psf / left
}

function current(d: Data, f: Figures, key: RangeKey, s: State): N[] {
  const h = d.homes
  switch (key) {
    case 'psf': return f.psf
    case 'price': return f.price
    case 'chg': return f.chg
    case 'yld': return f.yld
    case 'rent': return f.rent
    case 'rpsf': return f.rent_psf
    case 'station': return h.station_m
    case 'match': return matchScores(d, s.weights, s.places)
    case 'area': return s.ctx === 'rent' ? f.rent_area : f.sale_area
    case 'lease': return h.lease_end.map((e) => (e == null ? null : e === 0 ? 1000 : e >= 9999 ? 999 : Math.max(0, e - d.asOfYear)))
    case 'psf_yr': return f.psf.map((p, i) => psfPerLeaseYear(p, h.lease_end[i], d.asOfYear))
    case 'n': return s.ctx === 'rent' ? f.rent_n : f.sale_n
  }
}

export interface Scale { steps: number[]; lo: number; hi: number }
const at = (sorted: Float64Array, q: number) => sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * q))]
export function makeScale(pools: N[][], measure: Measure): Scale {
  let n = 0
  for (const p of pools) for (const v of p) if (v != null) n++
  const all = new Float64Array(n)
  n = 0
  for (const p of pools) for (const v of p) if (v != null) all[n++] = v
  all.sort()
  if (!n) return { steps: [], lo: 0, hi: 1 }
  if (measure === 'lease') {
    let finN = 0
    while (finN < n && all[finN] < 900) finN++
    if (!finN) {
      const lo = all[0], hi = all[n - 1]
      return { steps: hi > lo ? [hi] : [], lo, hi: hi > lo ? hi : lo + 1 }
    }
    const fin = all.subarray(0, finN), hasLong = finN < n
    const lo = at(fin, 0.02), hiFin = at(fin, 0.98)
    const steps: number[] = []
    const slots = hasLong ? BUCKETS - 1 : BUCKETS
    for (let k = 1; k < slots; k++) {
      const v = at(fin, k / slots)
      if (!steps.length || v > steps[steps.length - 1]) steps.push(v)
    }
    if (hasLong) {
      const cap = Math.min(899, Math.max(hiFin + 1, fin[finN - 1] + 1))
      if (!steps.length || cap > steps[steps.length - 1]) steps.push(cap)
      return { steps, lo, hi: Math.max(cap, lo + 1) }
    }
    return { steps, lo, hi: hiFin > lo ? hiFin : lo + 1 }
  }
  const lo = at(all, 0.02), hi = at(all, 0.98)
  if (measure === 'chg') return { steps: CHANGE_STEPS, lo: Math.min(lo, -0.1), hi: Math.max(hi, 0.1) }
  const steps: number[] = []
  for (let k = 1; k < BUCKETS; k++) {
    const v = at(all, k / BUCKETS)
    if (!steps.length || v > steps[steps.length - 1]) steps.push(v)
  }
  return { steps, lo, hi: hi > lo ? hi : lo + 1 }
}
/** Even steps between the visitor's own ends; change keeps its shape around zero. */
export const spread = ([lo, hi]: [number, number], measure: Measure): number[] =>
  measure === 'chg' ? CHANGE_STEPS.map((v) => v * 10 * hi) : Array.from({ length: BUCKETS - 1 }, (_, k) => lo + ((hi - lo) * k) / (BUCKETS - 2))
/** Ends that use every colour on the homes in view. */
export function fitSpan(r: Result, homes: number[]): [number, number] | null {
  if (homes.length < 2) return null
  let vals = homes.map((i) => r.values[i]!)
  if (r.state.measure === 'lease') {
    const fin = vals.filter((v) => v < 900)
    if (fin.length >= 2) vals = fin
  }
  const v = Float64Array.from(vals).sort(), lo = tidy(at(v, 1 / BUCKETS)), hi = tidy(at(v, 1 - 1 / BUCKETS))
  if (r.state.measure !== 'chg') return lo < hi ? [lo, hi] : null
  const far = Math.max(Math.abs(lo), Math.abs(hi))
  return far ? [-far, far] : null
}
export const tidy = (v: number) => Number(v.toPrecision(3))
export function bucket(scale: Scale, v: number): number {
  let b = 0
  while (b < scale.steps.length && v >= scale.steps[b]) b++
  return b
}

export interface Result {
  state: State
  values: N[]
  samples: N[]
  /** 1 when a home has a value and passes every filter. */
  shown: Uint8Array
  scale: Scale
  /** Homes passing every filter except the range on the measure itself; the histogram's population. */
  pool: Uint8Array
  /** Homes that pass the other filters but have no value: drawn neutral, never ranked. */
  blank: Uint8Array
  yearIndex: number | null
}
export interface Bounds { w: number; s: number; e: number; n: number }

const memo = new WeakMap<Data, Map<string, Scale>>()

/** A project with both condo and landed homes belongs to both. */
const ofClass = (chosen: number[], cls: number) => chosen.includes(cls) || (cls === 3 && (chosen.includes(1) || chosen.includes(2)))
export const isFreehold = (leaseEnd: N) => leaseEnd != null && (leaseEnd === 0 || leaseEnd >= 9999)
export const isLeasehold = (leaseEnd: N) => leaseEnd != null && leaseEnd > 0 && leaseEnd < 9999

export function evaluate(d: Data, s: State): Result {
  const h = d.homes, n = h.id.length, f = figures(d, s.flat, s.ctx, s.ranges.area)
  const sliced = isUnitSliced(d, s.ctx, s.ranges.area)
  let values: N[], samples: N[], yearIndex: number | null = null
  const kind = s.measure === 'psf' || s.measure === 'rent' ? s.measure : null
  const rows = kind && s.year != null ? yearly(d, kind, s.flat) : null
  const yi = rows && d.trends ? d.trends.years.indexOf(s.year!) : -1
  if (rows && yi >= 0) {
    yearIndex = yi
    values = rows.v[yi]
    samples = rows.n[yi]
  } else if (kind && s.year != null) {
    // Trends not loaded yet or year out of range: never silently fall back to latest figures.
    values = blank(n)
    samples = blank(n)
  } else {
    values = current(d, f, s.measure, s)
    samples = s.ctx === 'rent' ? f.rent_n : f.sale_n
  }

  const pooled = Boolean(kind && s.year != null)
  const classKey = s.flat ? '0' : s.classes.join('.')
  const key = `${s.ctx}/${s.measure}/${s.flat ?? ''}/${classKey}/${pooled ? 'years' : ''}/${sliced ? s.ranges.area!.join('~') : ''}`
  const scopePool = (src: N[][]): N[][] => {
    if (s.flat) {
      const mask = flatMask(d, s.flat)
      return src.map((arr) => {
        const filtered: N[] = []
        for (let i = 0; i < n; i++) if (mask[i] && h.cls[i] === 0 && arr[i] != null) filtered.push(arr[i])
        return filtered
      })
    }
    if (!s.classes.length) return src
    return src.map((arr) => {
      const filtered: N[] = []
      for (let i = 0; i < n; i++) if (ofClass(s.classes, h.cls[i]) && arr[i] != null) filtered.push(arr[i])
      return filtered
    })
  }
  let scale: Scale | undefined
  if (pooled && !rows) {
    scale = { steps: [], lo: 0, hi: 1 }
  } else if (s.measure !== 'match') {
    let m = memo.get(d)
    if (!m) memo.set(d, (m = new Map()))
    scale = m.get(key)
    if (!scale) {
      if (m.size > 32) m.clear()
      m.set(key, (scale = makeScale(scopePool(pooled && rows ? rows.v : [values]), s.measure)))
    }
  } else scale = makeScale(scopePool([values]), 'match')

  const span = s.spans[s.measure]
  if (span) scale = { ...scale, steps: spread(span, s.measure) }

  const pool = new Uint8Array(n).fill(1)
  if (s.classes.length) for (let i = 0; i < n; i++) if (!ofClass(s.classes, h.cls[i])) pool[i] = 0
  if (s.flat) {
    const mask = flatMask(d, s.flat)
    for (let i = 0; i < n; i++) if (!mask[i] || h.cls[i] !== 0) pool[i] = 0
  }
  if (s.tenure === 'fh') {
    for (let i = 0; i < n; i++) if (pool[i] && !isFreehold(h.lease_end[i])) pool[i] = 0
  } else if (s.tenure === 'lh') {
    for (let i = 0; i < n; i++) if (pool[i] && !isLeasehold(h.lease_end[i])) pool[i] = 0
  }

  let own: [N, N] | undefined
  for (const [k, r] of Object.entries(s.ranges) as [RangeKey, [N, N]][]) {
    if (r[0] == null && r[1] == null) continue
    if (k === s.measure) { own = r; continue }
    const asSlice = k === 'area' && sliced
    const v = asSlice ? current(d, f, 'n', s) : k === 'n' && (yearIndex != null || (kind && s.year != null)) ? samples : current(d, f, k, s)
    const lo = asSlice ? 1 : (r[0] ?? -Infinity), hi = asSlice ? Infinity : (r[1] ?? Infinity)
    for (let i = 0; i < n; i++) if (pool[i]) { const x = v[i]; if (x == null || x < lo || x > hi) pool[i] = 0 }
  }
  const none = new Uint8Array(n)
  for (let i = 0; i < n; i++) if (pool[i] && values[i] == null) { pool[i] = 0; none[i] = own ? 0 : 1 }
  let shown = pool
  if (own) {
    shown = pool.slice()
    const lo = own[0] ?? -Infinity, hi = own[1] ?? Infinity
    for (let i = 0; i < n; i++) if (shown[i] && (values[i]! < lo || values[i]! > hi)) shown[i] = 0
  }
  return { state: s, values, samples, shown, pool, blank: none, scale, yearIndex }
}

/** Distance, match and lease do not rest on a number of transactions. */
export const needsSample = (m: Measure) => m !== 'station' && m !== 'match' && m !== 'lease'
export const isThin = (r: Result, i: number) => needsSample(r.state.measure) && (r.samples[i] ?? 0) < THIN

export function inView(d: Data, i: number, b: Bounds | null): boolean {
  if (d.homes.loc[i] === 2) return false
  const x = d.homes.lon[i], y = d.homes.lat[i]
  return !b || (x >= b.w && x <= b.e && y >= b.s && y <= b.n)
}

export const BARS = 42
export interface Summary {
  ranked: number[]
  median: N
  bars: { total: number; on: number }[]
  below: number
  above: number
  excluded: number
  leaseSplit: boolean
}
export function summarise(d: Data, r: Result, b: Bounds | null): Summary {
  const { values, samples, shown, pool, scale } = r
  const adequate: number[] = [], thin: number[] = []
  const bars = Array.from({ length: BARS }, () => ({ total: 0, on: 0 }))
  const checkThin = needsSample(r.state.measure)
  const isLease = r.state.measure === 'lease'
  const span = scale.hi - scale.lo || 1
  const { loc, lon, lat } = d.homes
  let leaseSplit = false
  if (isLease && scale.lo < 900) {
    for (let i = 0; i < values.length; i++) {
      if (pool[i] && values[i]! >= 900 && loc[i] !== 2 && (!b || (lon[i] >= b.w && lon[i] <= b.e && lat[i] >= b.s && lat[i] <= b.n))) {
        leaseSplit = true
        break
      }
    }
  }
  let below = 0, above = 0, excluded = 0
  for (let i = 0; i < values.length; i++) {
    if (loc[i] === 2 || (b && (lon[i] < b.w || lon[i] > b.e || lat[i] < b.s || lat[i] > b.n))) continue
    if (!pool[i]) { if (values[i] != null) excluded++; continue }
    const v = values[i]!
    let k: number
    if (leaseSplit) {
      if (v >= 900) { above++; k = BARS - 1 }
      else {
        if (v < scale.lo) below++
        k = Math.max(0, Math.min(BARS - 2, Math.floor(((v - scale.lo) / span) * (BARS - 1))))
      }
    } else {
      if (v < scale.lo) below++
      if (v > scale.hi) above++
      k = Math.max(0, Math.min(BARS - 1, Math.floor(((v - scale.lo) / span) * BARS)))
    }
    const bar = bars[k]
    bar.total++
    if (shown[i]) {
      bar.on++
      if (checkThin && (samples[i] ?? 0) < THIN) thin.push(i)
      else adequate.push(i)
    } else excluded++
  }
  const low = measureInfo(r.state.measure).lowFirst !== r.state.reverse
  const cmp = low ? (x: number, y: number) => values[x]! - values[y]! || x - y : (x: number, y: number) => values[y]! - values[x]! || x - y
  adequate.sort(cmp)
  if (thin.length) thin.sort(cmp)
  const ranked = thin.length ? adequate.concat(thin) : adequate
  const pairMid = (a: number, b: number) => (isLease && (a >= 900) !== (b >= 900) ? Math.min(a, b) : (a + b) / 2)
  let medVal: N = null
  if (ranked.length) {
    if (!thin.length) {
      const m = adequate.length >> 1
      medVal = adequate.length % 2 ? values[adequate[m]]! : pairMid(values[adequate[m - 1]]!, values[adequate[m]]!)
    } else {
      // Merge two already-sorted runs in O(N) to find the median without re-sorting.
      const total = ranked.length, target = total >> 1, needPair = total % 2 === 0
      let a = 0, t = 0, prev = 0, cur = 0
      const aLen = adequate.length, tLen = thin.length
      for (let stepIdx = 0; stepIdx <= target; stepIdx++) {
        prev = cur
        const av = a < aLen ? values[adequate[a]]! : null
        const tv = t < tLen ? values[thin[t]]! : null
        if (tv == null || (av != null && (low ? av <= tv : av >= tv))) { cur = av!; a++ }
        else { cur = tv; t++ }
      }
      medVal = needPair ? pairMid(prev, cur) : cur
    }
  }
  return { ranked, median: medVal, bars, below, above, excluded, leaseSplit }
}
export const median = (s: ArrayLike<number>) => {
  const m = s.length >> 1
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

export interface Cell { ring: [number, number][]; ids: number[] }
export interface Area { value: number; count: number; hdb: number }
const grids = new WeakMap<Homes, Map<number, Cell[]>>()
/** Fixed hexagons over all homes: about a kilometre across at island scale, halving with each zoom level. */
export function grid(d: Data, zoom: number): Cell[] {
  const level = Math.max(9, Math.min(12, Math.round(zoom)))
  let known = grids.get(d.homes)
  if (!known) grids.set(d.homes, (known = new Map()))
  const ready = known.get(level)
  if (ready) return ready
  const size = 0.0052 * 2 ** (11 - level), found = new Map<number, Cell>()
  const { lon, lat, loc } = d.homes
  for (let i = 0; i < lon.length; i++) {
    if (loc[i] === 2) continue
    const y = (lat[i] - 1.35) / size, rf = y / 1.5, qf = (lon[i] - 103.8) / size / 1.7320508 - rf / 2
    let q = Math.round(qf), t = Math.round(rf)
    const z = Math.round(-qf - rf), a = Math.abs(q - qf), b = Math.abs(t - rf), c = Math.abs(z + qf + rf)
    if (a > b && a > c) q = -t - z
    else if (b > c) t = -q - z
    const key = (q + 5000) * 10000 + t + 5000, cell = found.get(key)
    if (cell) { cell.ids.push(i); continue }
    const cx = 103.8 + (q + t / 2) * 1.7320508 * size, cy = 1.35 + t * 1.5 * size
    found.set(key, { ids: [i], ring: Array.from({ length: 7 }, (_, k) => [cx + 0.95 * size * Math.cos(RAD * (60 * k + 30)), cy + 0.95 * size * Math.sin(RAD * (60 * k + 30))]) })
  }
  const cells = [...found.values()]
  known.set(level, cells)
  return cells
}
/** What each hexagon shows now, or null when no home in it does. */
export function areas(d: Data, r: Result, zoom: number): (Area | null)[] {
  const cells = grid(d, zoom), { shown, values } = r, { cls } = d.homes
  let maxLen = 0
  for (let c = 0; c < cells.length; c++) if (cells[c].ids.length > maxLen) maxLen = cells[c].ids.length
  const buf = new Float64Array(maxLen)
  return cells.map(({ ids }) => {
    let count = 0, hdb = 0
    for (let k = 0; k < ids.length; k++) {
      const i = ids[k]
      if (!shown[i]) continue
      buf[count++] = values[i]!
      if (cls[i] === 0) hdb++
    }
    if (!count) return null
    const sub = buf.subarray(0, count).sort()
    const m = count >> 1
    const val = count % 2
      ? sub[m]
      : r.state.measure === 'lease' && sub[m - 1] < 900 && sub[m] >= 900
        ? sub[m - 1]
        : (sub[m - 1] + sub[m]) / 2
    return { value: val, count, hdb }
  })
}

export function activeSources(ctx: Context, measure?: Measure, classes: number[] = [], flat: string | null = null): SourceKey[] {
  const wantHdb = flat != null || classes.length === 0 || classes.includes(0)
  const wantPriv = flat == null && (classes.length === 0 || classes.some((c) => c !== 0))
  const out: SourceKey[] = []
  const wantSale = ctx === 'sale' || measure === 'yld'
  const wantRent = ctx === 'rent' || measure === 'yld'
  if (wantSale) {
    if (wantHdb) out.push('sale_hdb')
    if (wantPriv) out.push('sale_private')
  }
  if (wantRent) {
    if (wantHdb && measure !== 'rpsf') out.push('rent_hdb')
    if (wantPriv) out.push('rent_private')
  }
  return out.length ? out : ctx === 'sale' ? ['sale_hdb', 'sale_private'] : ['rent_hdb', 'rent_private']
}
export const activeContextSources = (ctx: Context) =>
  ctx === 'sale' ? (['sale_hdb', 'sale_private'] as const) : (['rent_hdb', 'rent_private'] as const)

const SOURCES: Record<SourceKey, readonly [string, string]> = {
  sale_hdb: ['HDB', 'hdb_resale'], sale_private: ['private', 'ura_sales'], rent_hdb: ['HDB', 'hdb_rentals'], rent_private: ['private', 'ura_rentals'],
}
/** Judges each active source on its own: one late or missing source must not hide behind the other. */
export function dataAge(
  m: Pick<Manifest, 'end_month' | 'expected_by'>,
  ctx: Context,
  today: string,
  measure?: Measure,
  classes: number[] = [],
  flat: string | null = null,
): { text: string; late: boolean; dataset: string } {
  const keys = activeSources(ctx, measure, classes, flat)
  const noun = measure === 'yld' ? 'Sales & rentals' : ctx === 'sale' ? 'Sales' : 'Rentals'
  const months = keys.map((k) => m.end_month[k]).filter((x): x is number => x != null)
  const unknown = keys.filter((k) => m.end_month[k] == null), late = keys.filter((k) => m.expected_by[k] != null && m.expected_by[k]! < today)
  const dataset = SOURCES[unknown[0] ?? late[0] ?? keys[0]][1]
  if (!months.length) return { text: `${noun}: data age unknown`, late: true, dataset }
  const labelOf = (k: SourceKey) => (measure === 'yld' ? `${SOURCES[k][0]} ${k.startsWith('sale') ? 'sales' : 'rentals'}` : SOURCES[k][0])
  const notes = [
    ...unknown.map((k) => `${labelOf(k)} age unknown`),
    ...(late.length === keys.length ? ['out of date'] : late.map((k) => `${labelOf(k)} out of date`)),
  ]
  return { text: [`${noun} to ${month(Math.min(...months))}`, ...notes].join(', '), late: notes.length > 0, dataset }
}

/** Deterministic nearby comparable homes within 1.5 km with same class and similar tenure/lease/area. */
export interface Comp { index: number; distanceM: number; score: number }
export function findComps(d: Data, i: number, s: State, limit = 4): Comp[] {
  const h = d.homes
  if (h.loc[i] === 2) return []
  const f = figures(d, s.flat, s.ctx, s.ranges.area), rent = s.ctx === 'rent'
  const valArr = rent ? f.rent : f.psf, nArr = rent ? f.rent_n : f.sale_n, areaArr = rent ? f.rent_area : f.sale_area
  const cls = h.cls[i], lat0 = h.lat[i], lon0 = h.lon[i], area0 = areaArr[i], lease0 = h.lease_end[i], fh0 = isFreehold(lease0)
  const out: Comp[] = []
  for (let j = 0; j < h.id.length; j++) {
    if (j === i || h.loc[j] === 2 || valArr[j] == null) continue
    if (cls === 0 ? h.cls[j] !== 0 : h.cls[j] === 0) continue
    if (cls !== 0 && cls !== 3 && h.cls[j] !== 3 && h.cls[j] !== cls) continue
    const dist = metres(lat0, lon0, h.lat[j], h.lon[j])
    if (dist > 1500) continue
    let score = dist / 1500
    const leaseJ = h.lease_end[j]
    if (lease0 != null && leaseJ != null) {
      if (fh0 !== isFreehold(leaseJ)) score += 0.6
      else if (!fh0) score += Math.min(1, Math.abs(leaseJ - lease0) / 40)
    }
    if (area0 && areaArr[j]) score += Math.min(1, Math.abs(areaArr[j]! - area0) / area0)
    if ((nArr[j] ?? 0) < THIN) score += 0.3
    out.push({ index: j, distanceM: dist, score })
  }
  return out.sort((a, b) => a.score - b.score || a.distanceM - b.distanceM || a.index - b.index).slice(0, limit)
}

/** Zero-download same-town/district peer median yearly series for a home. */
export interface PeerTrend { label: string; values: N[]; counts: N[]; peerCount: number }
export function peerTrend(d: Data, i: number, kind: 'psf' | 'rent', flat: string | null): PeerTrend | null {
  const h = d.homes, a = h.area[i]
  if (!a) return null
  const rows = yearly(d, kind, flat)
  if (!rows) return null
  const isHdb = h.cls[i] === 0
  const peers: number[] = []
  for (let j = 0; j < h.id.length; j++) if (h.loc[j] !== 2 && h.area[j] === a && (h.cls[j] === 0) === isHdb) peers.push(j)
  if (peers.length < 3) return null
  const values: N[] = [], counts: N[] = []
  for (const row of rows.v) {
    const vals: number[] = []
    for (const p of peers) { const v = row[p]; if (v != null) vals.push(v) }
    counts.push(vals.length)
    values.push(vals.length >= 3 ? median(Float64Array.from(vals).sort()) : null)
  }
  if (!values.some((v) => v != null)) return null
  return { label: `${a} ${isHdb ? 'HDB' : 'private'} median`, values, counts, peerCount: peers.length }
}

/** Side-by-side town / district summary built purely from loaded home_index + home_trends. */
export interface AreaSummary {
  name: string; total: number; hdb: number; priv: number
  psf: N; psfN: number; psfPerLeaseYr: N; psfPerLeaseYrN: number; price: N; priceN: number; chg: N; chgN: number
  rent: N; rentN: number; rpsf: N; rpsfN: number; yld: N; yldN: number
  area: N; areaN: number; stationM: N; stationN: number; leaseYears: N; leaseN: number; freeholdPct: N; tenureN: number
}
const med = (vals: number[]): N => (vals.length ? median(Float64Array.from(vals).sort()) : null)
export function allAreas(d: Data): string[] {
  const seen = new Set<string>()
  for (let i = 0; i < d.homes.id.length; i++) if (d.homes.loc[i] !== 2 && d.homes.area[i]) seen.add(d.homes.area[i])
  return [...seen].sort((a, b) => (a < b ? -1 : 1))
}
export function summariseArea(d: Data, areaName: string, s: State): AreaSummary {
  const h = d.homes, f = figures(d, s.flat, s.ctx, s.ranges.area), rent = s.ctx === 'rent'
  const sliced = isUnitSliced(d, s.ctx, s.ranges.area)
  const mask = s.flat ? flatMask(d, s.flat) : null
  const psf: number[] = [], psfYr: number[] = [], price: number[] = [], chg: number[] = [], rents: number[] = [], rpsf: number[] = [], yld: number[] = []
  const sizes: number[] = [], st: number[] = [], leases: number[] = []
  let total = 0, hdb = 0, priv = 0, knownTenure = 0, fh = 0
  for (let i = 0; i < h.id.length; i++) {
    if (h.loc[i] === 2 || h.area[i] !== areaName) continue
    if (mask && (!mask[i] || h.cls[i] !== 0)) continue
    if (sliced && !(rent ? f.rent_n[i] : f.sale_n[i])) continue
    total++
    if (h.cls[i] === 0) hdb++
    else priv++
    if (f.psf[i] != null) psf.push(f.psf[i]!)
    const py = psfPerLeaseYear(f.psf[i], h.lease_end[i], d.asOfYear)
    if (py != null) psfYr.push(py)
    if (f.price[i] != null) price.push(f.price[i]!)
    if (f.chg[i] != null) chg.push(f.chg[i]!)
    if (f.rent[i] != null) rents.push(f.rent[i]!)
    if (f.rent_psf[i] != null) rpsf.push(f.rent_psf[i]!)
    if (f.yld[i] != null) yld.push(f.yld[i]!)
    const sz = rent ? f.rent_area[i] : f.sale_area[i]
    if (sz != null) sizes.push(sz)
    if (h.station_m[i] != null) st.push(h.station_m[i]!)
    const le = h.lease_end[i]
    if (le != null) {
      knownTenure++
      if (isFreehold(le)) fh++
      else leases.push(Math.max(0, le - d.asOfYear))
    }
  }
  return {
    name: areaName, total, hdb, priv,
    psf: med(psf), psfN: psf.length, psfPerLeaseYr: med(psfYr), psfPerLeaseYrN: psfYr.length, price: med(price), priceN: price.length, chg: med(chg), chgN: chg.length,
    rent: med(rents), rentN: rents.length, rpsf: med(rpsf), rpsfN: rpsf.length, yld: med(yld), yldN: yld.length,
    area: med(sizes), areaN: sizes.length, stationM: med(st), stationN: st.length,
    leaseYears: med(leases), leaseN: leases.length, freeholdPct: knownTenure ? fh / knownTenure : null, tenureN: knownTenure,
  }
}
export function areaTrend(d: Data, areaName: string, kind: 'psf' | 'rent', flat: string | null): { values: N[]; counts: N[] } | null {
  const rows = yearly(d, kind, flat)
  if (!rows) return null
  const mask = flat ? flatMask(d, flat) : null
  const members: number[] = []
  for (let i = 0; i < d.homes.id.length; i++) {
    if (d.homes.loc[i] === 2 || d.homes.area[i] !== areaName) continue
    if (mask && (!mask[i] || d.homes.cls[i] !== 0)) continue
    members.push(i)
  }
  const values: N[] = [], counts: N[] = []
  for (const row of rows.v) {
    const vals: number[] = []
    for (const i of members) { const v = row[i]; if (v != null) vals.push(v) }
    counts.push(vals.length)
    values.push(vals.length ? median(Float64Array.from(vals).sort()) : null)
  }
  return { values, counts }
}
