import type { RangeKey } from '../core/types'

const PERCENT = new Set<RangeKey>(['chg', 'yld'])
const MONEY = new Set<RangeKey>(['psf', 'price', 'rent', 'rpsf', 'psf_yr'])
const K_M = new Set<RangeKey>(['psf', 'price', 'rent', 'area', 'n'])

/** Accepts what people type: 850000, 850k, $1.2m, 4%, 1.2 km. Rejects inapplicable unit suffixes. */
export function parseAmount(raw: string, key: RangeKey): number | null | undefined {
  let s = raw.trim().toLowerCase().replace(/,/g, '').replace(/−/g, '-')
  if (!s) return null
  if (s.startsWith('$')) {
    if (!MONEY.has(key)) return undefined
    s = s.slice(1).trim()
  }
  s = s.replace(/\s+/g, '')
  if (s.endsWith('%')) {
    if (!PERCENT.has(key)) return undefined
    s = s.slice(0, -1)
  } else if (s.endsWith('sqft')) {
    if (key !== 'area') return undefined
    s = s.slice(0, -4)
  } else if (s.endsWith('yrs') || s.endsWith('yr') || s.endsWith('years')) {
    if (key !== 'lease') return undefined
    s = s.replace(/(years|yrs|yr)$/, '')
  }
  const m = /^(-?\d*\.?\d+)(km|k|m)?$/.exec(s)
  if (!m) return undefined
  let v = Number(m[1])
  if (!Number.isFinite(v)) return undefined
  const unit = m[2]
  if (unit) {
    if (key === 'station') {
      if (unit === 'km' || unit === 'k') v *= 1000
      else if (unit !== 'm') return undefined
    } else if (unit === 'km') {
      return undefined
    } else if (unit === 'k') {
      if (!K_M.has(key)) return undefined
      v *= 1e3
    } else if (unit === 'm') {
      if (key !== 'price' && key !== 'psf' && key !== 'rent' && key !== 'n') return undefined
      v *= 1e6
    }
  }
  return PERCENT.has(key) ? v / 100 : v
}

export const showAmount = (v: number | null, key: RangeKey): string => {
  if (v == null) return ''
  if (PERCENT.has(key)) return `${Number((v * 100).toFixed(1))}%`
  if (key === 'price' && v >= 1e6) return `${Number((v / 1e6).toFixed(3))}m`
  if (key === 'price' && v >= 1e3) return `${Number((v / 1e3).toFixed(1))}k`
  return String(Number(v.toFixed(key === 'rpsf' || key === 'psf_yr' ? 2 : 0)))
}
