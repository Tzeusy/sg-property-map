import { useState } from 'react'
import { count, formatValue } from '../core/format'
import type { N } from '../core/types'

export interface Series {
  name: string
  values: N[]
  samples: N[]
  colour: string
  dashed?: boolean
  partial?: string | null
  start?: { year: number; text: string } | null
  countNoun?: string
}

const W = 320, H = 104, L = 46, R = 6, T = 10, B = 18
export function Trend({ years, series, kind, partial, start }: { years: number[]; series: Series[]; kind: 'psf' | 'rent'; partial: string | null; start?: { year: number; text: string } | null }) {
  const [at, setAt] = useState<number | null>(null)
  const resetKey = `${kind}:${years.join(',')}:${series.map((s) => s.name).join('|')}`
  const [prevKey, setPrevKey] = useState(resetKey)
  if (resetKey !== prevKey) {
    setPrevKey(resetKey)
    setAt(null)
  }

  const firstIdx = years.findIndex((_, j) => series.some((s) => s.values[j] != null))
  if (firstIdx < 0) return <p className="note">No yearly figures.</p>
  const trimYears = years.slice(firstIdx)
  const trimSeries = series.map((s) => ({ ...s, values: s.values.slice(firstIdx), samples: s.samples.slice(firstIdx) }))
  const all = trimSeries.flatMap((s) => s.values.filter((v): v is number => v != null))
  if (!all.length) return <p className="note">No yearly figures.</p>

  const hi = Math.max(...all), lo = Math.min(...all), pad = ((hi - lo) || Math.abs(hi) || 1) * 0.15
  const x = (idx: number) => L + (trimYears.length <= 1 ? (W - L - R) / 2 : (idx / (trimYears.length - 1)) * (W - L - R))
  const y = (v: number) => T + (1 - (v - lo + pad) / (hi - lo + 2 * pad)) * (H - T - B)
  const last = trimYears.findLastIndex((_, idx) => trimSeries.some((s) => s.values[idx] != null))
  const k = at != null && at < trimYears.length ? at : last
  const isFinal = k === trimYears.length - 1

  const scrub = (clientX: number, rect: DOMRect) => {
    if (trimYears.length <= 1) { setAt(0); return }
    const ratio = (clientX - rect.left - (L / W) * rect.width) / (((W - L - R) / W) * rect.width)
    setAt(Math.max(0, Math.min(trimYears.length - 1, Math.round(ratio * (trimYears.length - 1)))))
  }
  const onKey = (e: React.KeyboardEvent<SVGSVGElement>) => {
    if (e.key === 'ArrowLeft') { e.preventDefault(); setAt(Math.max(0, k - 1)) }
    else if (e.key === 'ArrowRight') { e.preventDefault(); setAt(Math.min(trimYears.length - 1, k + 1)) }
    else if (e.key === 'Home') { e.preventDefault(); setAt(0) }
    else if (e.key === 'End') { e.preventDefault(); setAt(trimYears.length - 1) }
  }

  const headPartial = isFinal && trimSeries.every((s) => (s.partial ?? partial) === (trimSeries[0].partial ?? partial)) ? (trimSeries[0].partial ?? partial) : null
  const headStart = trimSeries.every((s) => (s.start ?? start)?.year === (trimSeries[0].start ?? start)?.year) ? (trimSeries[0].start ?? start) : null
  const defaultNoun = kind === 'rent' ? 'rental' : 'sale'

  return (
    <figure className="trend">
      <figcaption aria-live={at != null ? 'polite' : 'off'}>
        <b>{trimYears[k]}{headPartial ? ` (${headPartial})` : headStart?.year === trimYears[k] ? ` (${headStart.text})` : ''}</b>
        {trimSeries.map((s) => {
          const sPartial = isFinal && !headPartial ? (s.partial ?? partial) : null
          const sStart = !headStart && (s.start ?? start)?.year === trimYears[k] ? (s.start ?? start)!.text : null
          const note = sPartial ?? sStart
          const noun = s.countNoun ?? defaultNoun
          const nVal = s.samples[k]
          return (
            <span key={s.name}>
              {trimSeries.length > 1 && <i style={{ background: s.colour }} />}
              {trimSeries.length > 1 && `${s.name} `}
              {s.values[k] == null ? 'no data' : `${formatValue(kind, s.values[k])}, ${count(nVal ?? 0)} ${noun}${nVal === 1 ? '' : 's'}`}
              {note && ` (${note})`}
            </span>
          )
        })}
      </figcaption>
      <svg
        viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0}
        aria-label={`Yearly ${kind === 'rent' ? 'monthly rent' : 'price per sq ft'}, use left and right arrows to inspect years. ${trimSeries.map((s) => `${s.name}: ${trimYears.map((yr, j) => (s.values[j] == null ? null : `${yr} ${formatValue(kind, s.values[j])}`)).filter(Boolean).join(', ')}`).join('. ')}`}
        onPointerDown={(e) => scrub(e.clientX, e.currentTarget.getBoundingClientRect())}
        onPointerMove={(e) => { if (e.pointerType !== 'touch' || e.buttons) scrub(e.clientX, e.currentTarget.getBoundingClientRect()) }}
        onPointerLeave={(e) => { if (e.pointerType !== 'touch') setAt(null) }}
        onKeyDown={onKey}
      >
        <line x1={L} x2={W - R} y1={y(hi)} y2={y(hi)} className="gridline" />
        <line x1={L} x2={W - R} y1={y(lo)} y2={y(lo)} className="gridline" />
        <text x={L - 4} y={y(hi) + 3} textAnchor="end">{formatValue(kind, hi)}</text>
        {hi !== lo && <text x={L - 4} y={y(lo) + 3} textAnchor="end">{formatValue(kind, lo)}</text>}
        <line x1={x(k)} x2={x(k)} y1={T} y2={H - B} className="cursor" />
        {trimSeries.map((s) => {
          const hasPartial = Boolean(s.partial ?? partial)
          const solidEnd = hasPartial ? trimYears.length - 2 : trimYears.length - 1
          const mainD = s.values.map((v, j) => (v == null || j > solidEnd ? '' : `${j > 0 && s.values[j - 1] != null ? 'L' : 'M'}${x(j).toFixed(1)},${y(v).toFixed(1)}`)).join('')
          const lastIdx = trimYears.length - 1
          const tailD = hasPartial && lastIdx > 0 && s.values[lastIdx] != null && s.values[lastIdx - 1] != null
            ? `M${x(lastIdx - 1).toFixed(1)},${y(s.values[lastIdx - 1]!).toFixed(1)}L${x(lastIdx).toFixed(1)},${y(s.values[lastIdx]!).toFixed(1)}`
            : ''
          return (
            <g key={s.name}>
              {mainD && <path fill="none" stroke={s.colour} strokeWidth={s.dashed ? 1.5 : 2} strokeDasharray={s.dashed ? '4 3' : undefined} strokeLinejoin="round" d={mainD} />}
              {tailD && <path fill="none" stroke={s.colour} strokeWidth={s.dashed ? 1.5 : 2} strokeDasharray="4 3" strokeLinejoin="round" d={tailD} />}
              {s.values.map((v, j) => {
                if (v == null) return null
                const thin = s.countNoun !== 'home' && (s.samples[j] ?? 0) < 3
                const isolated = s.values[j - 1] == null && s.values[j + 1] == null
                if (j !== k && !isolated && !thin) return null
                return (
                  <circle
                    key={j} cx={x(j)} cy={y(v)} r={j === k ? 4 : thin ? 3 : 3.5}
                    fill={thin ? 'var(--panel)' : s.colour}
                    stroke={thin ? s.colour : 'var(--panel)'}
                    strokeWidth="2"
                  />
                )
              })}
            </g>
          )
        })}
        <text x={L} y={H - 3}>{trimYears[0]}</text>
        {trimYears.length > 1 && <text x={W - R} y={H - 3} textAnchor="end">{trimYears.at(-1)}</text>}
      </svg>
    </figure>
  )
}
