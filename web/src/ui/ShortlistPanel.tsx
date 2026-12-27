import { useMemo, useState, useSyncExternalStore } from 'react'
import { decode, MAX_COMPARE } from '../core/address'
import { figures, isUnitSliced } from '../core/evidence'
import { area, CLASS_NAMES, count, distance, flatLabel, formatValue, leaseText } from '../core/format'
import { measureInfo } from '../core/measures'
import {
  buildResearchBrief,
  deleteSavedView,
  getShortlistSnapshot,
  MAX_NOTE_LEN,
  MAX_VIEW_NAME_LEN,
  removeShortlistHome,
  saveView,
  subscribeShortlist,
  updateShortlistNote,
  viewPatchFromSearch,
  type SavedView,
} from '../core/shortlist'
import type { TableSpec } from '../core/table'
import type { Range } from '../core/types'
import { useOpenHome } from './Explore'
import { useApp, useShown } from './hooks'
import { TableActions } from './TableTools'
import './panels.css'

function describeView(search: string): string {
  const s = decode(search)
  const parts = [s.ctx === 'rent' ? 'Rent' : 'Buy', measureInfo(s.measure).label]
  if (s.classes.length) parts.push(s.classes.map((c) => CLASS_NAMES[c]).join('/'))
  if (s.flat) parts.push(flatLabel(s.flat))
  if (s.tenure) parts.push(s.tenure === 'fh' ? 'Freehold' : 'Leasehold')
  const rangeCount = Object.keys(s.ranges).length
  if (rangeCount) parts.push(`${rangeCount} range ${rangeCount === 1 ? 'filter' : 'filters'}`)
  if (s.year != null) parts.push(`Year ${s.year}`)
  return parts.join(' · ')
}

const areaPhrase = ([lo, hi]: Range) =>
  lo != null && hi != null ? `${count(lo)} to ${area(hi)}` : lo != null ? `from ${area(lo)}` : `up to ${area(hi!)}`

export function ShortlistPanel({ onOpenCompare }: { onOpenCompare: () => void }) {
  const app = useApp(), open = useOpenHome()
  const { data, index, state, revision } = useShown()
  const store = useSyncExternalStore(subscribeShortlist, getShortlistSnapshot)
  const [viewName, setViewName] = useState('')
  const [status, setStatus] = useState<{ text: string; warn?: boolean } | null>(null)

  const idMap = useMemo(
    () => (data ? new Map(data.homes.id.map((id, i) => [id, i])) : new Map<string, number>()),
    [data],
  )

  if (!data || !index) return null
  const h = data.homes, f = figures(data, state.flat, state.ctx, state.ranges.area), rent = state.ctx === 'rent'
  const areaRange = state.ranges.area, sliced = isUnitSliced(data, state.ctx, areaRange)
  const clearArea = () => { const ranges = { ...state.ranges }; delete ranges.area; app.update({ ranges }) }
  const resolvedIds = store.items.map((x) => x.id).filter((id) => idMap.has(id))
  const compareSlice = resolvedIds.slice(0, MAX_COMPARE)
  const manifest = app.loader()?.manifest ?? null

  const compareShortlist = () => {
    if (!compareSlice.length) return
    app.update({ compare: compareSlice, page: 'compare' }, 'push')
    onOpenCompare()
  }

  const downloadBrief = () => {
    if (!manifest) return
    const md = buildResearchBrief({ items: store.items, data, index, manifest, ctx: state.ctx, flat: state.flat, areaRange })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([md], { type: 'text/markdown;charset=utf-8' }))
    a.download = `sg-property-brief-${manifest.revision}.md`
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 10000)
    setStatus({ text: `Downloaded research brief (${store.items.length} shortlisted).` })
  }

  const onSaveView = (e: React.FormEvent) => {
    e.preventDefault()
    const res = saveView(state, viewName)
    if (!res.ok) {
      setStatus({ text: res.error ?? 'Could not save view.', warn: true })
      return
    }
    setViewName('')
    setStatus({ text: `Saved view “${res.view!.name}” locally (private places excluded).` })
  }

  const restoreView = (view: SavedView) => {
    app.update(viewPatchFromSearch(view.search), 'push')
  }

  const shortlistSpec: TableSpec | null = store.items.length > 0 ? {
    title: 'Shortlisted homes',
    subtitle: [`${count(store.items.length)} saved`, rent ? 'Rent' : 'Buy', state.flat ? `${flatLabel(state.flat)} flats` : '', sliced && areaRange ? `units ${areaPhrase(areaRange)}` : ''].filter(Boolean).join(' · '),
    filename: `shortlisted-homes-${rent ? 'rent' : 'sale'}`,
    source: 'Browser-local shortlist + HDB & URA property summaries',
    revision,
    note: 'Includes your browser-local private notes (stored locally only and never uploaded). Straight-line MRT distances are estimates; Freehold and 999-year leases are kept distinct from finite leasehold years.',
    columns: [
      { key: 'home', label: 'Home' },
      { key: 'type', label: 'Type', filterable: true },
      { key: 'area', label: 'Area', filterable: true },
      ...(rent
        ? [
            { key: 'rent', label: 'Monthly rent', numeric: true, summary: true, formatSummary: (v: number) => formatValue('rent', v) },
            { key: 'rpsf', label: 'Rent PSF (est.)', numeric: true, summary: true, formatSummary: (v: number) => formatValue('rpsf', v) },
          ]
        : [
            { key: 'psf', label: 'Price PSF', numeric: true, summary: true, formatSummary: (v: number) => formatValue('psf', v) },
            { key: 'price', label: 'Typical price', numeric: true, summary: true, formatSummary: (v: number) => formatValue('price', v) },
          ]),
      { key: 'lease_years', label: 'Lease years', numeric: true, formatSummary: (v: number) => `${Math.round(v)} yrs` },
      { key: 'mrt_station', label: 'Nearest MRT', filterable: true },
      { key: 'mrt_m', label: 'MRT distance (m)', numeric: true, summary: true, formatSummary: (v: number) => distance(v) },
      { key: 'note', label: 'Private note' },
    ],
    rows: store.items.map((item) => {
      const i = idMap.get(item.id)
      if (i == null) {
        return {
          id: item.id,
          cells: [`${item.id} (not in current revision)`, '–', '–', '–', '–', '–', '–', '–', item.note || '–'],
          raw: [item.id, null, null, null, null, null, null, null, item.note || null],
        }
      }
      const primaryVal = rent ? f.rent[i] : f.psf[i]
      const secondaryVal = rent ? f.rent_psf[i] : f.price[i]
      const leaseEnd = h.lease_end[i]
      const leaseDisplay = leaseText(leaseEnd, data.asOfYear) ?? '–'
      const leaseNum = leaseEnd != null && leaseEnd > 0 && leaseEnd < 9999 ? Math.max(0, leaseEnd - data.asOfYear) : null
      const leaseCsv = leaseNum != null ? leaseNum : (leaseText(leaseEnd, data.asOfYear) ?? null)
      const hasStation = h.loc[i] !== 2 && h.station[i] != null && h.station_m[i] != null
      const stationName = hasStation ? index.stations[h.station[i]!].name : null
      const stationDist = hasStation ? Math.round(h.station_m[i]!) : null
      const stationDistText = stationDist != null ? `${h.loc[i] === 1 ? 'about ' : ''}${distance(stationDist)}` : (h.loc[i] === 2 ? 'Not verified' : '–')
      return {
        id: item.id,
        cells: [
          h.name[i],
          CLASS_NAMES[h.cls[i]],
          h.area[i] || '–',
          formatValue(rent ? 'rent' : 'psf', primaryVal),
          formatValue(rent ? 'rpsf' : 'price', secondaryVal),
          leaseDisplay,
          stationName ?? (h.loc[i] === 2 ? 'Not verified' : '–'),
          stationDistText,
          item.note || '–',
        ],
        raw: [
          h.name[i],
          CLASS_NAMES[h.cls[i]],
          h.area[i] || null,
          primaryVal,
          secondaryVal,
          leaseNum,
          stationName,
          stationDist,
          item.note || null,
        ],
        csv: [undefined, undefined, undefined, undefined, undefined, leaseCsv],
      }
    }),
  } : null

  return (
    <section className="shortlist-panel" aria-label="Shortlist and saved views">
      {state.flat && (
        <p className="basis">
          Prices are for {flatLabel(state.flat)} flats only.{' '}
          <button type="button" className="link" onClick={() => app.update({ flat: null })}>Show all types</button>
        </p>
      )}
      {sliced && areaRange && (
        <p className="basis">
          Figures are for units {areaPhrase(areaRange)} only.{' '}
          <button type="button" className="link" onClick={clearArea}>Show all sizes</button>
        </p>
      )}
      <p className="note">
        Stored locally in this browser only. Your shortlist, private notes, and saved views are never uploaded or included in shared links.
      </p>
      {status && <p className={status.warn ? 'warn' : 'note'} role="status">{status.text}</p>}

      <div className="shortlist-section">
        <div className="row head">
          <h2>Shortlisted homes <small>{count(store.items.length)}</small></h2>
          {store.items.length > 0 && (
            <div className="shortlist-actions">
              <button type="button" disabled={!compareSlice.length} onClick={compareShortlist}>
                Compare up to {MAX_COMPARE}
              </button>
              <button type="button" disabled={!manifest} onClick={downloadBrief}>
                Download research brief (.md)
              </button>
              {shortlistSpec && <TableActions spec={shortlistSpec} />}
            </div>
          )}
        </div>
        {!store.items.length ? (
          <p className="note">No homes shortlisted yet. Open any home on the map and select Save to shortlist.</p>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">Home</th>
                  <th scope="col">{rent ? 'Monthly rent' : 'Price PSF'}</th>
                  <th scope="col">{rent ? 'Rent PSF (est.)' : 'Typical price'}</th>
                  <th scope="col">Lease</th>
                  <th scope="col">Nearest MRT</th>
                  <th scope="col">Private note</th>
                  <th scope="col">Remove</th>
                </tr>
              </thead>
              <tbody>
                {store.items.map((item) => {
                  const i = idMap.get(item.id)
                  if (i == null) {
                    return (
                      <tr key={item.id}>
                        <th scope="row"><code>{item.id}</code><small> (not in current revision)</small></th>
                        <td>–</td><td>–</td><td>–</td><td>–</td>
                        <td className="shortlist-note">
                          <input
                            type="text"
                            maxLength={MAX_NOTE_LEN}
                            aria-label={`Private note for ${item.id}`}
                            value={item.note}
                            placeholder="Add private note"
                            onChange={(e) => {
                              const r = updateShortlistNote(item.id, e.target.value)
                              if (!r.ok) setStatus({ text: r.error ?? 'Could not save note.', warn: true })
                            }}
                          />
                        </td>
                        <td>
                          <button
                            type="button" className="quiet" aria-label={`Remove ${item.id} from shortlist`}
                            onClick={() => {
                              const r = removeShortlistHome(item.id)
                              if (!r.ok) setStatus({ text: r.error ?? 'Could not remove item.', warn: true })
                            }}
                          >×</button>
                        </td>
                      </tr>
                    )
                  }
                  const st = h.loc[i] !== 2 && h.station[i] != null && h.station_m[i] != null
                    ? `${index.stations[h.station[i]!].name}, ${h.loc[i] === 1 ? 'about ' : ''}${distance(h.station_m[i]!)}`
                    : h.loc[i] === 2 ? 'Not verified' : '–'
                  return (
                    <tr key={item.id}>
                      <th scope="row">
                        <button type="button" className="link" onClick={() => open(i, true)}>{h.name[i]}</button>
                        <small> · {CLASS_NAMES[h.cls[i]]}{h.area[i] ? `, ${h.area[i]}` : ''}</small>
                      </th>
                      <td>{formatValue(rent ? 'rent' : 'psf', rent ? f.rent[i] : f.psf[i])}</td>
                      <td>{formatValue(rent ? 'rpsf' : 'price', rent ? f.rent_psf[i] : f.price[i])}</td>
                      <td>{leaseText(h.lease_end[i], data.asOfYear) ?? '–'}</td>
                      <td>{st}</td>
                      <td className="shortlist-note">
                        <input
                          type="text"
                          maxLength={MAX_NOTE_LEN}
                          aria-label={`Private note for ${h.name[i]}`}
                          value={item.note}
                          placeholder="Add private note"
                          onChange={(e) => {
                            const r = updateShortlistNote(item.id, e.target.value)
                            if (!r.ok) setStatus({ text: r.error ?? 'Could not save note.', warn: true })
                          }}
                        />
                      </td>
                      <td>
                        <button
                          type="button" className="quiet" aria-label={`Remove ${h.name[i]} from shortlist`}
                          onClick={() => {
                            const r = removeShortlistHome(item.id)
                            if (!r.ok) setStatus({ text: r.error ?? 'Could not remove item.', warn: true })
                          }}
                        >×</button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="shortlist-section">
        <h2>Saved views <small>{count(store.views.length)}</small></h2>
        <form className="view-form" onSubmit={onSaveView}>
          <input
            type="text"
            maxLength={MAX_VIEW_NAME_LEN}
            aria-label="Name for current map view"
            placeholder="Name current map view (e.g. D12 freehold under $2M)"
            value={viewName}
            onChange={(e) => setViewName(e.target.value)}
          />
          <button type="submit">Save current view</button>
        </form>
        {!store.views.length ? (
          <p className="note">Save your active filters, measure, and map position to return in one click. Private places are always stripped.</p>
        ) : (
          <ul className="saved-views">
            {store.views.map((view) => (
              <li key={view.id}>
                <div className="view-meta">
                  <strong>{view.name}</strong>
                  <small>{describeView(view.search)}</small>
                </div>
                <div className="row">
                  <button type="button" aria-label={`Restore view ${view.name}`} onClick={() => restoreView(view)}>Restore</button>
                  <button
                    type="button" className="quiet" aria-label={`Delete view ${view.name}`}
                    onClick={() => {
                      const r = deleteSavedView(view.id)
                      if (!r.ok) setStatus({ text: r.error ?? 'Could not delete view.', warn: true })
                    }}
                  >Delete</button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  )
}
