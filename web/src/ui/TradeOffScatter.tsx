import { useEffect, useMemo, useState } from 'react'
import { figures, matchScores, psfPerLeaseYear, THIN } from '../core/evidence'
import { count, distance, formatValue, shortLease } from '../core/format'
import { measureInfo } from '../core/measures'
import { computeAdequateParetoFrontier } from '../core/pareto'
import { useOpenHome } from './Explore'
import { useApp, useShown } from './hooks'
import './panels.css'

interface ScatterPoint {
  id: string
  index: number
  name: string
  x: number
  y: number
  thin: boolean
  lease: string | null
}

const W = 296, H = 180, L = 48, R = 10, T = 14, B = 24
const MAX_NON_FRONTIER = 240

export default function TradeOffScatter() {
  const app = useApp(), open = useOpenHome()
  const { state, data, summary, home } = useShown()
  const [activeIdx, setActiveIdx] = useState<number | null>(null)
  const [showAllFrontier, setShowAllFrontier] = useState(false)

  const hasPriorities = useMemo(
    () => Object.values(state.weights).some((w) => w > 0) || state.places.some((p) => p.weight > 0),
    [state.weights, state.places],
  )
  const wantMatch = hasPriorities || state.measure === 'match'

  useEffect(() => {
    if (wantMatch && data && !data.signals && app.loader()?.has('home_signals')) {
      void app.need('signals')
    }
  }, [app, data, wantMatch])

  const model = useMemo(() => {
    if (!data || !summary || summary.ranked.length < 3) return null
    const h = data.homes, f = figures(data, state.flat, state.ctx, state.ranges.area), rent = state.ctx === 'rent'
    const xKey: 'rent' | 'price' | 'psf' | 'psf_yr' = rent ? 'rent' : state.measure === 'price' ? 'price' : state.measure === 'psf_yr' ? 'psf_yr' : 'psf'
    const xLabel = rent ? 'Monthly rent' : state.measure === 'price' ? 'Typical price' : state.measure === 'psf_yr' ? 'PSF / lease yr' : 'Price per sq ft'
    const xArr = rent ? f.rent : state.measure === 'price' ? f.price : f.psf
    const nArr = rent ? f.rent_n : f.sale_n

    const useMatch = Boolean(hasPriorities && data.signals)
    const scores = useMatch ? matchScores(data, state.weights, state.places) : null
    const yLabel = useMatch ? 'Your match (/100)' : 'Closeness to MRT'

    const pts: ScatterPoint[] = []
    for (const i of summary.ranked) {
      const xv = xKey === 'psf_yr' ? psfPerLeaseYear(f.psf[i], h.lease_end[i], data.asOfYear) : xArr[i]
      if (xv == null || !Number.isFinite(xv)) continue
      const yv = useMatch ? scores![i] : h.station_m[i] != null ? -h.station_m[i]! : null
      if (yv == null || !Number.isFinite(yv)) continue
      pts.push({
        id: h.id[i],
        index: i,
        name: h.name[i],
        x: xv,
        y: yv,
        thin: (nArr[i] ?? 0) < THIN,
        lease: shortLease(h.lease_end[i], data.asOfYear),
      })
    }
    if (pts.length < 3) return null

    const { frontier, usedThinFallback } = computeAdequateParetoFrontier(pts)
    const frontierSet = new Set(frontier.map((p) => p.index))
    const hasExcludedThin = !usedThinFallback && pts.some((p) => p.thin)
    const rest = pts.filter((p) => !frontierSet.has(p.index))
    let drawnRest = rest
    let sampled = false
    if (rest.length > MAX_NON_FRONTIER) {
      sampled = true
      const stride = rest.length / MAX_NON_FRONTIER
      drawnRest = Array.from({ length: MAX_NON_FRONTIER }, (_, k) => rest[Math.floor(k * stride)])
      if (home != null && !frontierSet.has(home) && !drawnRest.some((p) => p.index === home)) {
        const sel = rest.find((p) => p.index === home)
        if (sel) drawnRest.push(sel)
      }
    }

    let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity
    for (const p of pts) {
      if (p.x < xMin) xMin = p.x
      if (p.x > xMax) xMax = p.x
      if (p.y < yMin) yMin = p.y
      if (p.y > yMax) yMax = p.y
    }
    const xPad = ((xMax - xMin) || Math.abs(xMax) || 1) * 0.06
    const yPad = ((yMax - yMin) || Math.abs(yMax) || 1) * 0.08
    return {
      pts, frontier, frontierSet, drawnRest, sampled, hasExcludedThin,
      xKey, xLabel, useMatch, yLabel,
      xLo: xMin - xPad, xHi: xMax + xPad, yLo: yMin - yPad, yHi: yMax + yPad,
      xMin, xMax, yMin, yMax,
    }
  }, [data, summary, state.ctx, state.measure, state.flat, state.ranges.area, state.weights, state.places, hasPriorities, home])

  if (!model) {
    return (
      <section className="scatter" aria-label="Trade-off chart">
        <p className="note">Need at least 3 homes in view with both {state.ctx === 'rent' ? 'rent' : 'price'} and {hasPriorities ? 'match score' : 'station distance'} to plot trade-offs.</p>
      </section>
    )
  }

  const { pts, frontier, drawnRest, sampled, hasExcludedThin, xKey, xLabel, useMatch, yLabel, xLo, xHi, yLo, yHi, xMin, xMax, yMin, yMax } = model
  const sx = (v: number) => L + ((v - xLo) / ((xHi - xLo) || 1)) * (W - L - R)
  const sy = (v: number) => T + (1 - (v - yLo) / ((yHi - yLo) || 1)) * (H - T - B)
  const fmtX = (v: number) => `${formatValue(xKey, v)}${xKey === 'psf_yr' ? '/yr' : ''}`
  const fmtY = (v: number) => (useMatch ? `${Math.round(v)}/100` : `${distance(-v)} to MRT`)
  const fmtYTick = (v: number) => (useMatch ? `${Math.round(v)}` : distance(-v))

  const activePoint =
    (activeIdx != null ? pts.find((p) => p.index === activeIdx) : null)
    ?? (home != null ? pts.find((p) => p.index === home) : null)
    ?? frontier[0]
    ?? pts[0]

  const lineD = frontier.length >= 2
    ? frontier.map((p, k) => `${k === 0 ? 'M' : 'L'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join('')
    : ''

  const visibleFrontier = showAllFrontier ? frontier : frontier.slice(0, 6)
  const focusPoint = (p: ScatterPoint) => { setActiveIdx(p.index); app.hover.set(p.index) }

  return (
    <section className="scatter" aria-label="Trade-off chart">
      <div className="scatter-head">
        <span className="scatter-badge">{count(frontier.length)} sweet-spot {frontier.length === 1 ? 'home' : 'homes'} on Pareto frontier</span>
        <small>{count(pts.length)} plotted{sampled ? ` (${count(drawnRest.length + frontier.length)} drawn)` : ''}</small>
      </div>
      <p className="note">
        Top-left = lower {xKey === 'psf_yr' ? 'PSF / lease yr' : xLabel.toLowerCase()} &amp; {useMatch ? 'higher match' : 'closer MRT (straight line)'}.
        {state.year != null && measureInfo(state.measure).yearly && ' Uses latest 12m/36m figures.'}
        {hasExcludedThin && ` Hollow dots have <${THIN} ${state.ctx === 'rent' ? 'rentals' : 'sales'} and do not dominate the frontier.`}
      </p>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Trade-off scatter plot: ${xLabel} (lower is better) against ${yLabel} (higher is better). ${frontier.length} non-dominated sweet-spot homes out of ${pts.length}.`}
        onPointerLeave={() => { app.hover.set(null) }}
      >
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} className="axis" />
        <line x1={L} x2={L} y1={T} y2={H - B} className="axis" />
        <line x1={L} x2={W - R} y1={T} y2={T} className="axis" strokeDasharray="2 2" />
        <text x={L + 3} y={T + 9}>Better ↖</text>
        <text x={L - 4} y={T + 4} textAnchor="end">{fmtYTick(yMax)}</text>
        {yMax !== yMin && <text x={L - 4} y={H - B} textAnchor="end">{fmtYTick(yMin)}</text>}
        <text x={L} y={H - 6}>{formatValue(xKey, xMin)}</text>
        {xMax !== xMin && <text x={W - R} y={H - 6} textAnchor="end">{formatValue(xKey, xMax)}</text>}
        {lineD && <path d={lineD} className="frontier-line" />}
        {drawnRest.map((p) => (
          <circle
            key={p.id}
            cx={sx(p.x)}
            cy={sy(p.y)}
            r={activePoint.index === p.index ? 4.2 : 2.8}
            className={`dot${p.thin ? ' thin' : ''}${activePoint.index === p.index ? ' active' : ''}`}
            onPointerEnter={() => focusPoint(p)}
            onClick={() => open(p.index, true)}
          />
        ))}
        {frontier.map((p) => (
          <circle
            key={p.id}
            cx={sx(p.x)}
            cy={sy(p.y)}
            r={activePoint.index === p.index ? 5.5 : 4.2}
            className={`dot frontier${p.thin ? ' thin' : ''}${activePoint.index === p.index ? ' active' : ''}`}
            onPointerEnter={() => focusPoint(p)}
            onClick={() => open(p.index, true)}
          />
        ))}
      </svg>
      <div className="scatter-readout" aria-live="polite">
        <div>
          <strong>{activePoint.name}</strong>
          <span>
            {fmtX(activePoint.x)} · {fmtY(activePoint.y)}
            {activePoint.lease && ` · ${activePoint.lease}`}
            {activePoint.thin && ` · few ${state.ctx === 'rent' ? 'rentals' : 'sales'}`}
          </span>
        </div>
        <button type="button" onClick={() => open(activePoint.index, true)}>Inspect</button>
      </div>
      <ul className="scatter-frontier" aria-label="Pareto frontier homes">
        {visibleFrontier.map((p) => (
          <li key={p.id}>
            <button
              type="button" className="link"
              onPointerEnter={() => focusPoint(p)}
              onFocus={() => focusPoint(p)}
              onClick={() => open(p.index, true)}
            >
              {p.name}
            </button>
            <small>{fmtX(p.x)} · {fmtY(p.y)}{p.thin ? ` · few ${state.ctx === 'rent' ? 'rentals' : 'sales'}` : ''}</small>
          </li>
        ))}
      </ul>
      {frontier.length > 6 && (
        <button type="button" className="quiet" onClick={() => setShowAllFrontier(!showAllFrontier)}>
          {showAllFrontier ? 'Show fewer frontier homes' : `Show all ${frontier.length} frontier homes`}
        </button>
      )}
    </section>
  )
}
