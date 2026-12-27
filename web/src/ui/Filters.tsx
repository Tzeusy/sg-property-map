import { CLASS_NAMES, flatLabel, formatValue } from '../core/format'
import { measureInfo } from '../core/measures'
import type { Range, RangeKey, State, Tenure } from '../core/types'
import { useApp, useIntent, useShown } from './hooks'
import { RangeInputs } from './RangeInputs'

const LABELS: Partial<Record<RangeKey, string>> = { area: 'Floor area (sq ft)', lease: 'Lease left (years)', n: 'Transactions in period', station: 'Distance to station (m)' }
export const rangeLabel = (k: RangeKey) => LABELS[k] ?? measureInfo(k as State['measure']).label

export function ClassToggles() {
  const app = useApp(), { state } = useShown()
  const flip = (k: number) => {
    const classes = state.classes.includes(k) ? state.classes.filter((x) => x !== k) : [...state.classes, k].sort()
    const clearFlat = state.flat != null && (k !== 0 || !classes.includes(0))
    app.update({ classes, ...(clearFlat ? { flat: null } : {}) })
  }
  return (
    <div className="toggles" role="group" aria-label="Home type">
      {[0, 1, 2].map((k) => <button key={k} type="button" aria-pressed={state.classes.includes(k)} onClick={() => flip(k)}>{CLASS_NAMES[k]}</button>)}
    </div>
  )
}

export function Filters() {
  const app = useApp(), state = useIntent()
  const loader = app.loader()
  const keys: RangeKey[] = [state.ctx === 'rent' ? 'rent' : 'price', 'station', 'area', 'lease', 'n']
  const set = (k: RangeKey, r: Range | null) => {
    const ranges = { ...state.ranges }
    if (r && (r[0] != null || r[1] != null)) ranges[k] = r
    else delete ranges[k]
    app.update({ ranges })
  }
  return (
    <details className="filters" onToggle={(e) => { if (e.currentTarget.open && loader?.has('home_flat_types')) void app.need('flats') }}>
      <summary>Filters</summary>
      <div className="grid">
        {loader?.has('home_flat_types') && <FlatSelect />}
        <label className="field"><span>Tenure</span>
          <select value={state.tenure ?? ''} onChange={(e) => app.update({ tenure: (e.target.value || null) as Tenure | null })}>
            <option value="">All tenures</option>
            <option value="fh">Freehold / 999-yr</option>
            <option value="lh">Leasehold (99-yr)</option>
          </select>
        </label>
        {keys.map((k) => (
          <div className="field" key={k}><span>{rangeLabel(k)}</span><RangeInputs name={rangeLabel(k)} field={k} range={state.ranges[k]} onChange={(r) => set(k, r)} /></div>
        ))}
        <label className="check"><input type="checkbox" checked={state.every} onChange={(e) => app.update({ every: e.target.checked })} />Every home at any zoom</label>
      </div>
    </details>
  )
}
function FlatSelect() {
  const app = useApp(), state = useIntent(), { data } = useShown()
  return (
    <label className="field"><span>HDB flat type</span>
      <select value={state.flat ?? ''} onChange={(e) => app.update({ flat: e.target.value || null, ...(e.target.value ? { classes: [0] } : {}) })}>
        <option value="">All types</option>
        {(data?.flats?.types ?? (state.flat ? [state.flat] : [])).map((t) => <option key={t} value={t}>{flatLabel(t)}</option>)}
      </select>
    </label>
  )
}

export function Chips() {
  const app = useApp(), { state } = useShown()
  const chips: { key: string; text: string; drop: Partial<State> }[] = []
  if (state.year != null && measureInfo(state.measure).yearly) chips.push({ key: 'year', text: `Year ${state.year}`, drop: { year: null } })
  if (state.flat) chips.push({ key: 'flat', text: flatLabel(state.flat), drop: { flat: null } })
  if (state.tenure) chips.push({ key: 'tenure', text: state.tenure === 'fh' ? 'Freehold / 999-yr' : 'Leasehold', drop: { tenure: null } })
  for (const [k, r] of Object.entries(state.ranges) as [RangeKey, Range][]) {
    if (r[0] == null && r[1] == null) continue
    const lo = r[0] == null ? null : formatValue(k, r[0]), hi = r[1] == null ? null : formatValue(k, r[1])
    if (lo == null && hi == null) continue
    const ranges = { ...state.ranges }
    delete ranges[k]
    chips.push({ key: k, text: `${rangeLabel(k).replace(/ \(.*\)/, '')} ${lo && hi ? `${lo} to ${hi}` : lo ? `from ${lo}` : `up to ${hi}`}`, drop: { ranges } })
  }
  if (!chips.length) return null
  return (
    <div className="chips" role="group" aria-label="Active filters">
      {chips.map((c) => <button key={c.key} type="button" aria-label={`Remove filter: ${c.text}`} onClick={() => app.update(c.drop)}>{c.text}<span aria-hidden="true">×</span></button>)}
      {chips.length > 1 && <button type="button" className="quiet" onClick={() => app.update({ ranges: {}, flat: null, tenure: null, year: null })}>Clear all</button>}
    </div>
  )
}
