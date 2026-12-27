import { figures, metres, THIN, yearly, type Data } from './evidence'
import type { HomeRentSlices, N, NearbyAmenity } from './types'

export type AmenityKind = 'hawker' | 'mall' | 'supermarket' | 'park'

export const AMENITY_KINDS: readonly [AmenityKind, string][] = [
  ['hawker', 'Hawker centre'],
  ['mall', 'Shopping mall'],
  ['supermarket', 'Supermarket'],
  ['park', 'Park'],
]

const KIND_ALIAS: Record<string, AmenityKind> = {
  hawker: 'hawker',
  hawker_centre: 'hawker',
  mall: 'mall',
  shopping_mall: 'mall',
  supermarket: 'supermarket',
  park: 'park',
}

export interface ClosestAmenity {
  kind: AmenityKind
  label: string
  name: string
  distanceM: number
  lat: number
  lon: number
}

/** Finds the single closest named hawker, mall, supermarket, and park within `maxM` metres (straight line). */
export function closestAmenities(
  items: readonly NearbyAmenity[],
  lat: number,
  lon: number,
  maxM = 2000,
): ClosestAmenity[] {
  const best = new Map<AmenityKind, { name: string; distanceM: number; lat: number; lon: number }>()
  for (const item of items) {
    const kind = KIND_ALIAS[item.kind.toLowerCase()]
    if (!kind) continue
    const d = metres(lat, lon, item.lat, item.lon)
    if (!Number.isFinite(d) || d > maxM) continue
    const prev = best.get(kind)
    if (!prev || d < prev.distanceM || (d === prev.distanceM && item.name < prev.name)) {
      best.set(kind, { name: item.name, distanceM: d, lat: item.lat, lon: item.lon })
    }
  }
  const out: ClosestAmenity[] = []
  for (const [kind, label] of AMENITY_KINDS) {
    const found = best.get(kind)
    if (found) out.push({ kind, label, name: found.name, distanceM: found.distanceM, lat: found.lat, lon: found.lon })
  }
  return out
}

export interface BedroomRentRow {
  bucket: '1' | '2' | '3' | '4+'
  label: string
  rent: N
  rpsf: N
  n: number
  win: number
  area: N
}

export interface HomeRentSliceView {
  rentChange: { chg: N; n0: number; n1: number; mix: number }
  bedrooms: BedroomRentRow[]
}

const BEDROOM_ORDER = ['1', '2', '3', '4+'] as const
const sliceLookupCache = new WeakMap<HomeRentSlices, Map<string, Map<number, number>>>()

function slicePos(slices: HomeRentSlices, bucket: '1' | '2' | '3' | '4+', homeIdx: number): number | undefined {
  let byBucket = sliceLookupCache.get(slices)
  if (!byBucket) sliceLookupCache.set(slices, (byBucket = new Map()))
  let map = byBucket.get(bucket)
  if (!map) {
    map = new Map()
    const row = slices.bedrooms[bucket]
    if (row?.i) for (let k = 0; k < row.i.length; k++) map.set(row.i[k], k)
    byBucket.set(bucket, map)
  }
  return map.get(homeIdx)
}

/** Extracts 12-month rent change and private bedroom rental medians for one home from `home_rent_slices`. */
export function homeRentSlice(slices: HomeRentSlices, homeIdx: number): HomeRentSliceView {
  const rc = slices.rent_change
  const rentChange = {
    chg: rc.rchg[homeIdx] ?? null,
    n0: rc.rchg_n0?.[homeIdx] ?? 0,
    n1: rc.rchg_n1?.[homeIdx] ?? 0,
    mix: rc.rchg_mix?.[homeIdx] ?? 0,
  }
  const bedrooms: BedroomRentRow[] = []
  for (const bucket of BEDROOM_ORDER) {
    const slice = slices.bedrooms[bucket]
    if (!slice) continue
    const k = slicePos(slices, bucket, homeIdx)
    if (k === undefined) continue
    const rent = slice.rent?.[k] ?? null
    const n = slice.n?.[k] ?? 0
    if (rent == null && n <= 0) continue
    bedrooms.push({
      bucket,
      label: `${bucket}-bed`,
      rent,
      rpsf: slice.rpsf?.[k] ?? null,
      n,
      win: slice.win?.[k] ?? 12,
      area: slice.area?.[k] ?? null,
    })
  }
  return { rentChange, bedrooms }
}

export interface YieldHistoryRow {
  year: number
  salePsf: number
  saleN: number
  rentMonthly: number
  rentN: number
  saleIndex: number
  rentIndex: number
  impliedYield: N
  thin: boolean
}

export interface YieldHistory {
  rows: YieldHistoryRow[]
  areaSqft: N
  areaBasis: 'sale' | 'rent' | null
  areaMismatchPct: N
  mixedHdb: boolean
}

/**
 * Builds overlapping multi-year Sale PSF vs Monthly Rent growth (indexed to 100 in the first
 * overlapping year) and implied annual gross yield % from loaded `home_trends`.
 * Matches `rules.py::private_yield` / `home_index.yld` by using `rent_area` for private homes
 * (withholding yield on open-ended rental bands or >25% size mismatch) and `sale_area` for
 * single-type or flat-filtered HDB blocks (withholding yield on mixed-flat HDB blocks).
 * Returns `null` if fewer than 2 overlapping years have both positive sale PSF and rent.
 */
export function buildYieldHistory(data: Data, homeIdx: number, flat: string | null): YieldHistory | null {
  if (!data.trends) return null
  const psfSeries = yearly(data, 'psf', flat)
  const rentSeries = yearly(data, 'rent', flat)
  if (!psfSeries || !rentSeries) return null

  const years = data.trends.years
  const f = figures(data, flat), h = data.homes
  const isHdb = h.cls[homeIdx] === 0
  const saleArea = f.sale_area[homeIdx]
  const rentArea = f.rent_area[homeIdx]
  const mixedHdb = isHdb && !flat && h.mixed[homeIdx] === 1

  let areaMismatchPct: N = null
  if (!isHdb && saleArea && rentArea && saleArea > 0 && rentArea > 0) {
    const diff = Math.abs(rentArea / saleArea - 1)
    if (diff > 0.25) areaMismatchPct = Math.round(diff * 100)
  }

  let areaSqft: N = null
  let areaBasis: YieldHistory['areaBasis'] = null
  if (isHdb) {
    if (!mixedHdb && saleArea && saleArea > 0) {
      areaSqft = saleArea
      areaBasis = 'sale'
    }
  } else if (rentArea && rentArea > 0 && areaMismatchPct == null) {
    areaSqft = rentArea
    areaBasis = 'rent'
  }

  const raw: { year: number; salePsf: number; saleN: number; rentMonthly: number; rentN: number }[] = []
  for (let y = 0; y < years.length; y++) {
    const p = psfSeries.v[y]?.[homeIdx]
    const r = rentSeries.v[y]?.[homeIdx]
    if (p == null || r == null || p <= 0 || r <= 0) continue
    raw.push({
      year: years[y],
      salePsf: p,
      saleN: psfSeries.n[y]?.[homeIdx] ?? 0,
      rentMonthly: r,
      rentN: rentSeries.n[y]?.[homeIdx] ?? 0,
    })
  }
  if (raw.length < 2) return null

  const baseSale = raw[0].salePsf
  const baseRent = raw[0].rentMonthly
  const rows: YieldHistoryRow[] = raw.map((row) => ({
    ...row,
    saleIndex: (row.salePsf / baseSale) * 100,
    rentIndex: (row.rentMonthly / baseRent) * 100,
    impliedYield: areaSqft ? (12 * row.rentMonthly) / (row.salePsf * areaSqft) : null,
    thin: row.saleN < THIN || row.rentN < THIN,
  }))

  return {
    rows,
    areaSqft,
    areaBasis,
    areaMismatchPct,
    mixedHdb,
  }
}
