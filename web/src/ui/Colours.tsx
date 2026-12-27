import { useState } from 'react'
import { cleanSpan } from '../core/address'
import { fitSpan, tidy, type Result, type Summary } from '../core/evidence'
import { formatValue } from '../core/format'
import { LOOKS, type State } from '../core/types'
import { stepsFor, type Theme } from '../map/palette'
import { useApp, useIntent } from './hooks'

const NAMES: Record<State['look'], string> = { teal: 'Teal', heat: 'Heat', violet: 'Violet', spectrum: 'Spectrum', ryg: 'Red–Green' }

/** Changes how values are coloured, never which homes are shown. */
export function Colours({ result, summary, theme }: { result: Result; summary: Summary; theme: Theme }) {
  const app = useApp(), state = useIntent(), { measure } = state
  const [open, setOpen] = useState(false)
  // For one frame after a change of measure, the result still belongs to the old one.
  if (result.state.measure !== measure) return null
  const { scale } = result, change = measure === 'chg'
  const own = state.spans[measure], [lo, hi] = own ?? [scale.steps[0] ?? scale.lo, scale.steps.at(-1) ?? scale.hi]
  const min = Math.min(scale.lo, lo)
  const max = change ? Math.max(Math.abs(scale.lo), Math.abs(scale.hi), Math.abs(lo), Math.abs(hi)) : Math.max(scale.hi, hi)
  const step = ((change ? max : max - min) / 200) || 0.001
  const set = (span: [number, number] | null) => {
    const spans = { ...state.spans }
    if (span) spans[measure] = span
    else delete spans[measure]
    app.update({ spans })
  }
  const move = (a: number, b: number) => set(cleanSpan(measure, tidy(a), tidy(b)) ?? own ?? null)
  const fitted = open ? fitSpan(result, summary.ranked) : null
  const activeNotes = [own && 'custom range', state.flip && 'reversed'].filter(Boolean)
  const slider = (name: string, value: number, from: number, onMove: (v: number) => void) => (
    <label className="slider"><span>{name}</span>
      <input type="range" min={from} max={max} step={step} value={value} aria-valuetext={formatValue(measure, value)} onChange={(e) => onMove(Number(e.target.value))} />
      <output>{formatValue(measure, value)}</output>
    </label>
  )
  return (
    <details className="filters colours" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Colours{activeNotes.length > 0 && <small className="summary-tag"> · {activeNotes.join(', ')}</small>}</summary>
      <div className="grid">
        <div className="looks" role="group" aria-label="Colour palette">
          {LOOKS.map((look) => (
            <button key={look} type="button" aria-pressed={state.look === look} onClick={() => app.update({ look })}>
              <i aria-hidden="true" style={{ background: `linear-gradient(90deg, ${stepsFor({ measure, look, flip: state.flip }, theme).join()})` }} />{NAMES[look]}
            </button>
          ))}
        </div>
        <label className="check"><input type="checkbox" checked={state.flip} onChange={(e) => app.update({ flip: e.target.checked })} />Reverse colours</label>
        {scale.steps.length > 1 && (change
          ? slider('Strongest beyond', hi, step, (v) => move(-v, v))
          : <>{slider('First colour below', lo, min, (v) => move(Math.min(v, hi - step), hi))}{slider('Last colour from', hi, min, (v) => move(lo, Math.max(v, lo + step)))}</>)}
        <div className="row">
          <button type="button" disabled={!fitted} onClick={() => set(fitted)}>Fit to homes in view</button>
          {own && <button type="button" className="quiet" onClick={() => set(null)}>Reset range</button>}
        </div>
      </div>
    </details>
  )
}
