import type { Measure, N, RangeKey } from './types'

const group = (n: number) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',')

export const count = group
export const money = (v: number) =>
  v >= 999_500 ? `$${(v / 1e6).toFixed(2)}M` : v >= 1e5 ? `$${Math.round(v / 1e3)}k` : `$${group(v)}`
export const distance = (m: number) => (m >= 995 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m / 10) * 10} m`)
export const area = (v: number) => `${group(v)} sqft`

/** One formatter per quantity; every surface uses these, so a value never reads two ways. */
const FORMAT: Record<RangeKey, (v: number) => string> = {
  psf: (v) => `$${group(v)}`,
  price: money,
  rent: (v) => `$${group(v)}`,
  rpsf: (v) => `$${v.toFixed(2)}`,
  chg: (v) => {
    const p = Math.round(v * 1000) / 10
    return p === 0 ? '0.0%' : `${p > 0 ? '+' : '−'}${Math.abs(p).toFixed(1)}%`
  },
  yld: (v) => `${(v * 100).toFixed(1)}%`,
  station: distance,
  match: (v) => `${Math.round(v)}`,
  area,
  lease: (v) => (v >= 1000 ? 'Freehold' : v >= 999 ? '999-yr' : v >= 900 ? '999-yr / Freehold' : `${Math.round(v)} yrs`),
  psf_yr: (v) => `$${v >= 99.95 ? group(v) : v.toFixed(1)}`,
  n: group,
}
export const formatValue = (key: Measure | RangeKey, v: N | undefined) =>
  v == null || !Number.isFinite(v) ? '–' : FORMAT[key](v)

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
export const month = (m: number) => `${MONTHS[m % 12]} ${Math.floor(m / 12)}`
export const isoDate = (s: string) => {
  const [y, m, d] = s.split('-').map(Number)
  return `${d} ${MONTHS[m - 1]} ${y}`
}
export const dated = (d: string) => {
  if (/^\d{4}-\d{2}-\d{2}$/.test(d)) return isoDate(d)
  if (/^\d{4}-\d{2}$/.test(d)) {
    const [y, m] = d.split('-').map(Number)
    return `${MONTHS[m - 1]} ${y}`
  }
  return d
}
export const partialYear = (m: N): string | null =>
  m == null || m % 12 === 11 ? null : m % 12 === 0 ? 'Jan only' : `Jan–${month(m).slice(0, 3)}`
/** The first published year, when it does not begin in January. */
export const startOf = (m: N | undefined): { year: number; text: string } | null =>
  m == null || m % 12 === 0 ? null : { year: Math.floor(m / 12), text: `from ${month(m).slice(0, 3)}` }

export const megabytes = (b: number) => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`)

export const CLASS_NAMES = ['HDB', 'Condo', 'Landed', 'Mixed'] as const

/** lease_end: 0 freehold, 9999 for 999 years and longer, null unknown. */
export function leaseText(end: N, asOfYear: number): string | null {
  if (end == null) return null
  if (end === 0) return 'Freehold'
  if (end >= 9999) return '999-year lease'
  const left = Math.max(0, end - asOfYear)
  return `${left} ${left === 1 ? 'year' : 'years'} of lease left`
}
export function shortLease(end: N, asOfYear: number): string | null {
  if (end == null) return null
  if (end === 0) return 'Freehold'
  if (end >= 9999) return '999-yr'
  const left = Math.max(0, end - asOfYear)
  return `${left} ${left === 1 ? 'yr' : 'yrs'} left`
}
export const flatLabel = (t: string) => {
  const s = t.toLowerCase().replace(/^(\d) room$/, '$1-room')
  return s.charAt(0).toUpperCase() + s.slice(1)
}
const AREA_BANDS = ['', 'about ', 'over ', 'up to ']
/** Formats a transaction floor area with its URA band qualifier (0 exact, 1 midpoint, 2 open high, 3 open low <=100 sqm). */
export const sizeBandText = (z: N, b: number): string =>
  z == null ? '–' : `${AREA_BANDS[b] ?? ''}${count(z)}`
