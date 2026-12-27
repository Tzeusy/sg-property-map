import { useRef, useState } from 'react'
import { savedPriorities } from '../core/app'
import { metres } from '../core/evidence'
import { useApp, useIntent, useShown } from './hooks'
import { SearchBox } from './SearchBox'

export const PRESETS: { label: string; weights: Record<string, number> }[] = [
  { label: 'MRT & food', weights: { train_station: 80, hawker_centre: 60, shopping_mall: 40 } },
  { label: 'Schools & parks', weights: { school: 80, park: 60, preschool: 60 } },
  { label: 'Balanced', weights: { train_station: 60, hawker_centre: 50, park: 50, value_for_money: 60, centrality: 40 } },
]

export function Priorities() {
  const app = useApp(), state = useIntent(), { data, index, linked, problems } = useShown()
  const [collapsed, setCollapsed] = useState(false)
  const placeInputs = useRef<(HTMLInputElement | null)[]>([])
  const dims = data?.signals?.dims ?? []
  const dimCodes = new Set(dims.map((d) => d.code))
  const set = (code: string, v: number) => {
    const weights = { ...state.weights }
    if (v > 0) weights[code] = v
    else delete weights[code]
    app.update({ weights })
  }
  const chosen = dims.filter((d) => state.weights[d.code] != null)
  const rest = dims.filter((d) => state.weights[d.code] == null)
  const activeCount = chosen.length + state.places.length
  const loader = app.loader()
  const signalsUnsupported = loader != null && !loader.has('home_signals')
  const signalsFailed = problems.some((p) => p.id === 'signals')
  const own = savedPriorities()
  const hasOwn = Object.keys(own.weights).length > 0 || own.places.length > 0

  const applyPreset = (raw: Record<string, number>) => {
    const weights: Record<string, number> = {}
    for (const [k, v] of Object.entries(raw)) if (dimCodes.has(k)) weights[k] = v
    if (Object.keys(weights).length) {
      setCollapsed(false)
      app.update({ weights })
    }
  }

  return (
    <section className="priorities" aria-label="Your priorities">
      {signalsUnsupported && (
        <p className="note">Place scores need a newer version of this page. <button type="button" className="link" onClick={() => location.reload()}>Reload</button></p>
      )}
      {!signalsUnsupported && signalsFailed && !data?.signals && (
        <p className="note" role="alert">Place scores could not be loaded. <button type="button" className="link" onClick={() => void app.need('signals')}>Try again</button></p>
      )}
      {!Object.keys(state.weights).length && !state.places.length && <p className="note">Add what matters to you. Homes are then scored out of 100.</p>}
      {state.sharedPlacesOmitted && <p className="note">This link leaves out a private place, so scores differ from the sender’s.</p>}
      {linked && (
        <div className="note">
          <p>These priorities came from a link. Your own are unchanged.</p>
          <div className="row">
            {hasOwn && <button type="button" onClick={() => app.settlePriorities('own')}>Use mine</button>}
            <button type="button" onClick={() => app.settlePriorities('link')}>Save these as mine</button>
          </div>
        </div>
      )}
      {activeCount > 0 && (
        <div className="row head priorities-bar">
          <button type="button" className="quiet" aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>
            {collapsed ? `Edit priorities (${activeCount})` : `Hide priorities (${activeCount})`}
          </button>
          <button type="button" className="quiet" onClick={() => app.update({ weights: {}, places: [] })}>Clear priorities</button>
        </div>
      )}
      {!collapsed && (
        <>
          {dims.length > 0 && (
            <div className="presets" role="group" aria-label="Priority presets">
              {PRESETS.filter((p) => Object.keys(p.weights).some((c) => dimCodes.has(c))).map((p) => (
                <button key={p.label} type="button" className="preset" onClick={() => applyPreset(p.weights)}>{p.label}</button>
              ))}
            </div>
          )}
          {activeCount > 0 && (
            <div className="priorities-list">
              {chosen.map((d) => (
                <div className="slider priority-row" key={d.code}>
                  <span>{d.name}</span>
                  <input type="range" aria-label={d.name} min="5" max="100" step="5" value={Math.max(5, state.weights[d.code])} onChange={(e) => set(d.code, Math.max(5, Number(e.target.value)))} />
                  <output>{state.weights[d.code]}</output>
                  <button type="button" className="quiet" aria-label={`Remove ${d.name}`} onClick={() => set(d.code, 0)}>×</button>
                </div>
              ))}
              {state.places.map((p, k) => (
                <div className="slider priority-row" key={`${p.name}:${p.lat}:${p.lon}`}>
                  <span>Near {p.name}</span>
                  <input
                    ref={(el) => { placeInputs.current[k] = el }}
                    type="range" aria-label={`Near ${p.name}`} min="5" max="100" step="5" value={Math.max(5, p.weight)}
                    onChange={(e) => app.update({ places: state.places.map((q, j) => (j === k ? { ...q, weight: Math.max(5, Number(e.target.value)) } : q)) })}
                  />
                  <output>{p.weight}</output>
                  <button type="button" className="quiet" aria-label={`Remove ${p.name}`} onClick={() => app.update({ places: state.places.filter((_, j) => j !== k) })}>×</button>
                </div>
              ))}
            </div>
          )}
          <div className="row">
            <select aria-label="Add a priority" value="" onChange={(e) => e.target.value && set(e.target.value, 50)}>
              <option value="">Add a priority</option>
              {rest.map((d) => <option key={d.code} value={d.code}>{d.name}</option>)}
            </select>
            {index && state.places.length < 10 && (
              <SearchBox
                label="Add a place" placeholder="Add a place"
                allow={(hit) => hit.kind === 'station' || (hit.kind === 'home' && index.homes.loc[hit.index] !== 2) || (hit.kind === 'area' && hit.view != null)}
                onChoose={(hit) => {
                  const at = hit.kind === 'station'
                    ? index.stations[hit.index]
                    : hit.kind === 'area' && hit.view
                      ? hit.view
                      : { lat: index.homes.lat[hit.index], lon: index.homes.lon[hit.index] }
                  const existing = state.places.findIndex((p) => p.name.toLowerCase() === hit.label.toLowerCase() || metres(p.lat, p.lon, at.lat, at.lon) < 50)
                  if (existing >= 0) {
                    placeInputs.current[existing]?.focus()
                    return
                  }
                  app.update({ places: [...state.places, { name: hit.label, lat: at.lat, lon: at.lon, weight: 50 }] })
                }}
              />
            )}
          </div>
          {state.places.length > 0 && <p className="note">Saved places use straight-line distance (not MRT travel time).</p>}
        </>
      )}
    </section>
  )
}
export default Priorities
