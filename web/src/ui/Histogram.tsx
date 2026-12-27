import { useRef } from 'react'
import { BARS, bucket, type Result, type Scale, type Summary } from '../core/evidence'
import { count, formatValue } from '../core/format'
import { measureInfo } from '../core/measures'
import type { Range } from '../core/types'
import { colourOf, GROUND, stepsFor } from '../map/palette'
import { useApp, useIntent } from './hooks'
import { RangeInputs } from './RangeInputs'

/** Maps a drag [fa, fb] in [0, 1] across the histogram into a filter Range, or undefined if too short. */
export function histogramBrushRange(fa: number, fb: number, scale: Scale, freeholdBar: boolean): Range | null | undefined {
  const slack = 1 / 200
  if (Math.abs(fa - fb) < slack) return undefined
  const lo = Math.min(fa, fb), hi = Math.max(fa, fb), span = scale.hi - scale.lo
  if (freeholdBar) {
    const split = (BARS - 1) / BARS
    if (lo >= split - slack) return [900, null]
    const rLo = lo <= slack ? null : scale.lo + (lo / split) * span
    const rHi = hi >= split - slack ? null : scale.lo + (hi / split) * span
    return rLo == null && rHi == null ? null : [rLo, rHi]
  }
  const rLo = lo <= slack ? null : scale.lo + lo * span
  const rHi = hi >= 1 - slack ? null : scale.lo + hi * span
  return rLo == null && rHi == null ? null : [rLo, rHi]
}

export function Histogram({ result, summary, theme }: { result: Result; summary: Summary; theme: 'light' | 'dark' }) {
  const app = useApp(), intent = useIntent()
  const drag = useRef<number | null>(null)
  const { scale, state } = result
  const info = measureInfo(state.measure)
  const top = Math.max(1, ...summary.bars.map((b) => b.total))
  const colours = stepsFor(state, theme)
  const range = intent.ranges[state.measure]
  const freeholdBar = summary.leaseSplit
  const setRange = (r: Range | null) => {
    const ranges = { ...app.intent.get().ranges }
    if (r && (r[0] != null || r[1] != null)) ranges[state.measure] = r
    else delete ranges[state.measure]
    app.update({ ranges })
  }
  const fracAt = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    return Math.max(0, Math.min(1, (e.clientX - box.left) / box.width))
  }
  const select = (e: React.PointerEvent<SVGSVGElement>) => {
    if (drag.current == null) return
    const next = histogramBrushRange(drag.current, fracAt(e), scale, freeholdBar)
    if (next !== undefined) setRange(next)
  }
  const hiEnd = freeholdBar ? 'Freehold' : formatValue(state.measure, scale.hi)
  const spoken = `${info.label} of ${count(summary.ranked.length)} homes in view, from ${formatValue(state.measure, scale.lo)} to ${hiEnd}`
  return (
    <div className="histogram">
      <svg
        viewBox={`0 0 ${BARS * 6} 56`} preserveAspectRatio="none" role="img" aria-label={spoken}
        onPointerDown={(e) => { drag.current = fracAt(e); e.currentTarget.setPointerCapture(e.pointerId) }}
        onPointerMove={select}
        onPointerUp={(e) => { select(e); drag.current = null }} onPointerCancel={() => { drag.current = null }}
        onDoubleClick={() => setRange(null)}
      >
        <rect width={BARS * 6} height="56" fill="transparent" />
        {summary.bars.map((b, k) => {
          const v = freeholdBar
            ? (k === BARS - 1 ? 1000 : scale.lo + ((k + 0.5) / (BARS - 1)) * (scale.hi - scale.lo))
            : scale.lo + ((k + 0.5) / BARS) * (scale.hi - scale.lo)
          const full = b.total ? Math.max(2, (b.total / top) * 54) : 0, on = b.on ? Math.max(2, (b.on / top) * 54) : 0
          return (
            <g key={k}>
              <rect x={k * 6 + 0.6} width="4.8" y={56 - full} height={full} fill={GROUND[theme].none} />
              <rect x={k * 6 + 0.6} width="4.8" y={56 - on} height={on} fill={colourOf(bucket(scale, v), scale.steps.length + 1, colours)} />
            </g>
          )
        })}
      </svg>
      <div className="ends" aria-hidden="true">
        <span>{formatValue(state.measure, scale.lo)}{summary.below > 0 && ' or less'}</span>
        <span>{freeholdBar ? 'Freehold' : `${formatValue(state.measure, scale.hi)}${summary.above > 0 ? ' or more' : ''}`}</span>
      </div>
      <div className="row">
        <RangeInputs key={state.measure} name={info.label} field={state.measure} range={range} onChange={setRange} />
        {range && <button type="button" className="quiet" onClick={() => setRange(null)}>Clear range</button>}
      </div>
    </div>
  )
}
