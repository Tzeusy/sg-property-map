/**
 * Deterministic Pareto frontier computation for value-vs-quality trade-off analysis.
 * Convention: lower `x` is better (e.g., PSF, price, monthly rent) and higher `y` is better
 * (e.g., Your Match score, or negated MRT distance).
 */
export interface ParetoPoint {
  id: string
  index: number
  x: number
  y: number
}

/**
 * Returns all non-dominated points ordered by ascending `x` (and ascending `y`).
 * A point `p` is dominated iff another point `q` exists with `q.x <= p.x`, `q.y >= p.y`,
 * and at least one strict inequality (`q.x < p.x` or `q.y > p.y`).
 * Exact coordinate ties on the frontier are all preserved deterministically by `index`.
 */
export function computeParetoFrontier<T extends Pick<ParetoPoint, 'index' | 'x' | 'y'>>(points: readonly T[]): T[] {
  const valid = points.filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y))
  if (valid.length <= 1) return valid

  valid.sort((a, b) => a.x - b.x || b.y - a.y || a.index - b.index)

  const frontier: T[] = []
  let bestY = -Infinity
  for (let i = 0; i < valid.length;) {
    const gx = valid[i].x
    const groupMaxY = valid[i].y
    let j = i
    while (j < valid.length && valid[j].x === gx) j++
    if (groupMaxY > bestY) {
      for (let k = i; k < j && valid[k].y === groupMaxY; k++) frontier.push(valid[k])
      bestY = groupMaxY
    }
    i = j
  }
  return frontier
}

/**
 * Computes the Pareto frontier over adequately-sampled points (`!thin`) whenever any exist,
 * preventing single-transaction thin outliers from dominating and hiding well-evidenced homes.
 */
export function computeAdequateParetoFrontier<T extends Pick<ParetoPoint, 'index' | 'x' | 'y'> & { thin?: boolean }>(
  points: readonly T[],
): { frontier: T[]; usedThinFallback: boolean } {
  const adequate = points.filter((p) => !p.thin)
  if (adequate.length) return { frontier: computeParetoFrontier(adequate), usedThinFallback: false }
  return { frontier: computeParetoFrontier(points), usedThinFallback: points.some((p) => Boolean(p.thin)) }
}
