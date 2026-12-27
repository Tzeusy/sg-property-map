import type { Data, Figures } from './evidence'
import type { Context, N, Range, UnitTransactions } from './types'

const MIN_SAMPLE = 3
const cache = new WeakMap<Data, Map<string, Figures>>()

export function checkUnits(v: UnitTransactions): UnitTransactions {
  const n = v?.off?.length === v?.homes + 1 ? v.off[v.homes] : -1
  if (n < 0 || !Array.isArray(v.types) || [v.w, v.z, v.b, v.a, v.ti].some((c) => !Array.isArray(c) || c.length !== n))
    throw new Error('Malformed unit transactions product.')
  return v
}

const halfUp = (v: number, digits = 0): number => {
  const scale = digits ? 10 ** digits : 1
  const rounded = Math.floor(v * scale + 0.5)
  return digits ? rounded / scale : rounded
}

const medianOf = (vals: number[]): N => {
  const len = vals.length
  if (!len) return null
  vals.sort((a, b) => a - b)
  const mid = len >> 1
  return len & 1 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2
}

/**
 * Tests whether one transaction's floor area `(z, b)` satisfies an active floor-area range.
 * - Missing area (`z == null || z <= 0`, e.g. HDB rentals) never matches.
 * - `b === 2` (open-high `> z`, e.g. `>3,000 sqft`): matches only when no upper bound is set and `lo <= z`.
 * - `b === 3` (open-low `<= z`, e.g. `<=100 sqm`): matches only when no positive lower bound is set and `z <= hi`.
 * - `b === 0` (exact) and `b === 1` (midpoint band): matches when `lo <= z <= hi`.
 */
export function areaMatches(z: N, b: number, [lo, hi]: Range): boolean {
  if (z == null || z <= 0) return false
  if (b === 2) return hi == null && (lo == null || lo <= z)
  if (b === 3) return (lo == null || lo <= 0) && (hi == null || z <= hi)
  return (lo == null || z >= lo) && (hi == null || z <= hi)
}

/**
 * Recomputes per-home active-context medians (`sale` or `rent`) strictly from transactions
 * matching `areaRange` (and `flat` when an HDB flat type filter is active), applying the
 * same 12m -> 36m fallback (< 3 matching deals in 12m) and rounding rules as `home_index`.
 */
export function sliceFigures(
  d: Data,
  base: Figures,
  units: UnitTransactions,
  ctx: Context,
  areaRange: Range,
  flat: string | null,
): Figures {
  const h = d.homes
  const n = h.id.length
  if (units.homes !== n || units.off.length !== n + 1) return base

  let byKey = cache.get(d)
  if (!byKey) cache.set(d, (byKey = new Map()))
  const key = `${ctx}|${flat ?? ''}|${areaRange[0] ?? ''}|${areaRange[1] ?? ''}`
  const hit = byKey.get(key)
  if (hit) return hit

  const isRent = ctx === 'rent'
  const flatIdx = flat != null ? units.types.indexOf(flat) : -1
  const { off, w, z, b, a, ti } = units

  const amtOut: N[] = new Array<N>(n).fill(null)
  const psfOut: N[] = new Array<N>(n).fill(null)
  const areaOut: N[] = new Array<N>(n).fill(null)
  const countOut: N[] = new Array<N>(n).fill(0)
  const winOut: N[] = new Array<N>(n).fill(0)

  const m12: number[] = []
  const m36: number[] = []
  const amts: number[] = []
  const psfs: number[] = []
  const areas: number[] = []

  for (let i = 0; i < n; i++) {
    const start = off[i], end = off[i + 1]
    if (start === end) continue
    if (flat != null && (flatIdx < 0 || h.cls[i] !== 0)) continue

    m12.length = 0
    m36.length = 0
    for (let k = start; k < end; k++) {
      if (flat != null && ti[k] !== flatIdx) continue
      if (!areaMatches(z[k], b[k], areaRange)) continue
      m36.push(k)
      if (w[k] === 1) m12.push(k)
    }

    const chosen = m12.length >= MIN_SAMPLE ? m12 : m36
    const cnt = chosen.length
    if (!cnt) continue
    const win = m12.length >= MIN_SAMPLE ? 12 : 36

    amts.length = 0
    psfs.length = 0
    areas.length = 0
    const allowPsf = !isRent || h.cls[i] !== 0
    for (let j = 0; j < cnt; j++) {
      const k = chosen[j]
      const amt = a[k], sz = z[k], bk = b[k]
      amts.push(amt)
      if (sz > 0 && bk < 2) {
        areas.push(sz)
        if (allowPsf) psfs.push(amt / sz)
      }
    }

    const enoughPsf = psfs.length >= MIN_SAMPLE || psfs.length === cnt
    const enoughArea = areas.length >= MIN_SAMPLE || areas.length === cnt
    const medAmt = medianOf(amts)
    const medPsf = enoughPsf ? medianOf(psfs) : null
    const medArea = enoughArea ? medianOf(areas) : null

    amtOut[i] = medAmt != null ? halfUp(medAmt) : null
    psfOut[i] = medPsf != null ? halfUp(medPsf, isRent ? 2 : 0) : null
    areaOut[i] = medArea != null ? halfUp(medArea) : null
    countOut[i] = cnt
    winOut[i] = win
  }

  const out = isRent
    ? { ...base, rent: amtOut, rent_psf: psfOut, rent_area: areaOut, rent_n: countOut, rent_w: winOut }
    : { ...base, price: amtOut, psf: psfOut, sale_area: areaOut, sale_n: countOut, sale_w: winOut }
  if (byKey.size > 8) byKey.clear()
  byKey.set(key, out)
  return out
}
