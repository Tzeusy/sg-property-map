import { useRef, useState, useSyncExternalStore } from 'react'
import { MAX_COMPARE } from '../core/address'
import { toggleCompare } from '../core/app'
import { allAreas, areaTrend, figures, isUnitSliced, matchScores, psfPerLeaseYear, summariseArea, yearly } from '../core/evidence'
import { area, CLASS_NAMES, count, distance, flatLabel, formatValue, leaseText, month, partialYear, startOf } from '../core/format'
import { areaDisplayName } from '../core/search'
import { getShortlistSnapshot, subscribeShortlist } from '../core/shortlist'
import type { TableSpec } from '../core/table'
import type { N, Range } from '../core/types'
import { useOpenHome } from './Explore'
import { takeShortlistTabHint, useApp, useShown } from './hooks'
import { SearchBox } from './SearchBox'
import { ShortlistPanel } from './ShortlistPanel'
import { TableActions } from './TableTools'
import { Trend } from './Trend'
import './panels.css'

/** Identity colours, checked for colour-blind separation in both themes; order follows the comparison. */
const LINES = { light: ['#2a78d6', '#eb6834', '#1baf7a', '#eda100'], dark: ['#3987e5', '#d95926', '#199e70', '#c98500'] }

const areaPhrase = ([lo, hi]: Range) =>
  lo != null && hi != null ? `${count(lo)} to ${area(hi)}` : lo != null ? `from ${area(lo)}` : `up to ${area(hi!)}`

export default function Compare() {
  const app = useApp(), open = useOpenHome(), { compare, data, index, state, theme, phase, problems, revision } = useShown()
  const shortlist = useSyncExternalStore(subscribeShortlist, getShortlistSnapshot)
  const [tab, setTab] = useState<'homes' | 'areas' | 'shortlist'>(() => (takeShortlistTabHint() ? 'shortlist' : 'homes'))
  const [selectedAreas, setSelectedAreas] = useState<string[] | null>(null)
  const [note, setNote] = useState<{ text: string; sticky?: boolean } | null>(null), [ask, setAsk] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  const back = () => app.update({ page: 'map' }, 'push')
  if (!data || !index) return <main className="page"><p>{phase === 'failed' ? 'Prices are unavailable.' : 'Loading homes'}</p></main>

  const h = data.homes, f = figures(data, state.flat, state.ctx, state.ranges.area), rent = state.ctx === 'rent', loc = (i: number) => h.loc[i] !== 2
  const areaRange = state.ranges.area, sliced = isUnitSliced(data, state.ctx, areaRange)
  const clearArea = () => { const ranges = { ...state.ranges }; delete ranges.area; app.update({ ranges }) }
  const n = rent ? f.rent_n : f.sale_n, w = rent ? f.rent_w : f.sale_w
  const match = Object.keys(state.weights).length || state.places.length ? matchScores(data, state.weights, state.places) : null
  const show = (key: 'psf' | 'price' | 'rent' | 'rpsf' | 'chg' | 'yld', v: N[]) => (i: number) => formatValue(key, v[i])
  const endMonthOf = (i: number) => index.end_month[`${rent ? 'rent' : 'sale'}_${h.cls[i] === 0 ? 'hdb' : 'private'}` as const]
  const missingIds = state.compare.filter((id) => !compare.some((i) => h.id[i] === id))

  const share = async (withPlaces: boolean) => {
    const link = app.link(withPlaces)
    setAsk(false)
    clearTimeout(timer.current)
    try {
      await navigator.clipboard.writeText(link)
      setNote({ text: 'Link copied' })
      timer.current = setTimeout(() => setNote(null), 6000)
    } catch {
      setNote({ text: link, sticky: true })
    }
  }

  const rows: [string, (i: number) => string][] = [
    ...(rent
      ? [['Monthly rent', show('rent', f.rent)], ['Rent per sq ft, estimate', show('rpsf', f.rent_psf)]]
      : [
          ['Price per sq ft', show('psf', f.psf)],
          ['PSF per lease year', (i: number) => {
            const py = psfPerLeaseYear(f.psf[i], h.lease_end[i], data.asOfYear)
            return py == null ? '–' : `${formatValue('psf_yr', py)}/yr`
          }],
          ['Typical price', show('price', f.price)],
          [sliced ? '12-month change (whole building)' : '12-month change', show('chg', f.chg)],
        ]) as [string, (i: number) => string][],
    ['Based on', (i) => {
      if (!n[i]) return '–'
      const em = endMonthOf(i)
      return `${count(n[i]!)} ${rent ? 'rentals' : 'sales'}${em != null ? ` to ${month(em)}` : ''}, ${w[i]} months`
    }],
    ['Typical size', (i) => { const a = (rent ? f.rent_area : f.sale_area)[i]; return a == null ? '–' : area(a) }],
    [sliced ? 'Gross yield, estimate (whole building)' : 'Gross yield, estimate', show('yld', f.yld)],
    ...(match ? [['Your match', (i: number) => formatValue('match', match[i])] as [string, (i: number) => string]] : []),
    ['Type', (i) => CLASS_NAMES[h.cls[i]]],
    ['Area', (i) => h.area[i] || '–'],
    ['Tenure', (i) => leaseText(h.lease_end[i], data.asOfYear) ?? '–'],
    ['Location', (i) => ['Confirmed', 'Approximate', 'Not verified'][h.loc[i]]],
    ['Nearest station, straight line', (i) => {
      if (!loc(i) || h.station[i] == null) return '–'
      const st = index.stations[h.station[i]!]
      return `${st.name}${st.codes.length ? ` (${st.codes.join('/')})` : ''}, ${h.loc[i] === 1 ? 'about ' : ''}${distance(h.station_m[i]!)}`
    }],
    ['Primary schools within 1 km', (i) => (loc(i) && h.pri1[i] != null ? String(h.pri1[i]) : '–')],
    ['Primary schools 1 to 2 km', (i) => (loc(i) && h.pri2[i] != null ? String(h.pri2[i]) : '–')],
  ]
  const periods = new Set(compare.map((i) => w[i]).filter(Boolean))
  const trend = yearly(data, rent ? 'rent' : 'psf', state.flat)
  const trendsFailed = problems.some((p) => p.id === 'trends')

  // Area comparison state: defaults to unique areas of compared homes (or first 2 available areas).
  const availableAreas = allAreas(data)
  const activeAreas = selectedAreas ?? [...new Set(compare.map((i) => h.area[i]).filter(Boolean))].slice(0, MAX_COMPARE)
  const addArea = (name: string) => {
    if (!name || activeAreas.includes(name) || activeAreas.length >= MAX_COMPARE) return
    setSelectedAreas([...activeAreas, name])
  }
  const removeArea = (name: string) => setSelectedAreas(activeAreas.filter((a) => a !== name))
  const areaSummaries = activeAreas.map((a) => summariseArea(data, a, state))
  const areaMetric = (formatted: string, sampleN: number) =>
    formatted === '–' ? '–' : `${formatted}${sampleN > 0 && sampleN < 3 ? ` (${sampleN} ${sampleN === 1 ? 'home' : 'homes'})` : ''}`
  const areaRows: [string, (a: (typeof areaSummaries)[number]) => string][] = [
    ['Homes', (a) => `${count(a.total)} (${count(a.hdb)} HDB, ${count(a.priv)} private)`],
    ...(rent
      ? ([
          ['Median monthly rent', (a) => areaMetric(formatValue('rent', a.rent), a.rentN)],
          ['Median rent per sq ft (private)', (a) => areaMetric(formatValue('rpsf', a.rpsf), a.rpsfN)],
        ] as [string, (a: (typeof areaSummaries)[number]) => string][])
      : ([
          ['Median price per sq ft', (a) => areaMetric(formatValue('psf', a.psf), a.psfN)],
          ['Median PSF / lease year', (a) => areaMetric(a.psfPerLeaseYr == null ? '–' : `${formatValue('psf_yr', a.psfPerLeaseYr)}/yr`, a.psfPerLeaseYrN)],
          ['Median typical price', (a) => areaMetric(formatValue('price', a.price), a.priceN)],
          [sliced ? 'Median 12-month change (whole building)' : 'Median 12-month change', (a) => areaMetric(formatValue('chg', a.chg), a.chgN)],
        ] as [string, (a: (typeof areaSummaries)[number]) => string][])),
    [sliced ? 'Median gross yield (whole building)' : 'Median gross yield', (a) => areaMetric(formatValue('yld', a.yld), a.yldN)],
    ['Median typical size', (a) => areaMetric(a.area == null ? '–' : area(a.area), a.areaN)],
    ['Median station distance', (a) => areaMetric(formatValue('station', a.stationM), a.stationN)],
    ['Median lease left (leasehold)', (a) => areaMetric(formatValue('lease', a.leaseYears), a.leaseN)],
    ['Freehold / 999-yr share', (a) => areaMetric(a.freeholdPct == null ? '–' : `${Math.round(a.freeholdPct * 100)}%`, a.tenureN)],
  ]

  const homesCompareSpec: TableSpec | null = compare.length > 0 ? {
    title: 'Homes comparison',
    subtitle: [compare.map((i) => h.name[i]).join(' vs '), rent ? 'Rent' : 'Buy', state.flat ? `${flatLabel(state.flat)} flats` : '', sliced && areaRange ? `units ${areaPhrase(areaRange)}` : ''].filter(Boolean).join(' · '),
    filename: `homes-compare-${rent ? 'rent' : 'sale'}`,
    source: 'HDB & URA transaction summaries, OneMap / LTA / MOE',
    revision,
    note: periods.size > 1
      ? 'Warning: compared homes cover different sample periods; check "Based on" before comparing. Distances are straight-line estimates.'
      : 'Medians over the latest 12 months (36 months if fewer than 3 deals). Distances are straight-line estimates.',
    columns: [
      { key: 'metric', label: 'Metric' },
      ...compare.map((i) => ({ key: h.id[i], label: h.name[i] })),
    ],
    rows: rows.map(([label, value]) => {
      const vals = compare.map((i) => value(i))
      return {
        id: label,
        cells: [label, ...vals],
        raw: [label, ...vals.map((v) => (v === '–' ? null : v))],
      }
    }),
  } : null

  const signalsCompareSpec: TableSpec | null = compare.length > 0 && data.signals ? {
    title: 'Place signals',
    subtitle: `${compare.map((i) => h.name[i]).join(' vs ')} · scores out of 100`,
    filename: 'compare-place-signals',
    source: 'Derived proximity and amenity place signals (0–100)',
    revision,
    note: 'Scores out of 100 across Singapore homes; higher indicates stronger relative access. Straight-line estimates.',
    columns: [
      { key: 'signal', label: 'Signal' },
      ...compare.map((i) => ({
        key: h.id[i],
        label: h.name[i],
        numeric: true,
        summary: true,
        formatSummary: (v: number) => `${Math.round(v)}/100`,
      })),
    ],
    rows: data.signals.dims.map((d, k) => {
      const scores = compare.map((i) => data.signals!.scores[k][i] ?? null)
      return {
        id: d.code,
        cells: [d.tip ? `${d.name} — ${d.tip}` : d.name, ...scores.map((s) => (s == null ? '–' : String(s)))],
        raw: [d.name, ...scores],
      }
    }),
  } : null

  const areasCompareSpec: TableSpec | null = areaSummaries.length > 0 ? {
    title: 'Areas comparison',
    subtitle: [activeAreas.map(areaDisplayName).join(' vs '), rent ? 'Rent' : 'Buy', state.flat ? `${flatLabel(state.flat)} flats` : '', sliced && areaRange ? `units ${areaPhrase(areaRange)}` : ''].filter(Boolean).join(' · '),
    filename: `areas-compare-${rent ? 'rent' : 'sale'}`,
    source: 'HDB & URA area medians',
    revision,
    note: 'Area figures are medians across matching homes in each town or postal district. Sample counts under 3 are noted.',
    columns: [
      { key: 'metric', label: 'Metric' },
      ...areaSummaries.map((a) => ({ key: a.name, label: areaDisplayName(a.name) })),
    ],
    rows: areaRows.map(([label, fn]) => {
      const vals = areaSummaries.map(fn)
      return {
        id: label,
        cells: [label, ...vals],
        raw: [label, ...vals.map((v) => (v === '–' ? null : v))],
      }
    }),
  } : null

  const savedCount = shortlist.items.length + shortlist.views.length
  const switchTab = (next: 'homes' | 'areas' | 'shortlist') => { setTab(next); if (next !== 'homes') { setAsk(false); setNote(null) } }

  return (
    <main className="page compare">
      <header className="compare-bar">
        <button type="button" onClick={back}>Back to map</button>
        <h1>Compare</h1>
        <div className="segments compact" role="group" aria-label="Compare mode">
          <button type="button" aria-pressed={tab === 'homes'} onClick={() => switchTab('homes')}>Homes</button>
          <button type="button" aria-pressed={tab === 'areas'} onClick={() => switchTab('areas')}>Areas</button>
          <button type="button" aria-pressed={tab === 'shortlist'} onClick={() => switchTab('shortlist')}>
            Shortlist &amp; views{savedCount > 0 ? ` (${savedCount})` : ''}
          </button>
        </div>
        <div className="segments compact" role="group" aria-label="Sale or rent">
          {(['sale', 'rent'] as const).map((c) => <button key={c} type="button" aria-pressed={state.ctx === c} onClick={() => app.update({ ctx: c })}>{c === 'sale' ? 'Buy' : 'Rent'}</button>)}
        </div>
        {tab === 'homes' && <button type="button" onClick={() => (state.places.length ? setAsk(!ask) : void share(false))}>Share</button>}
      </header>
      {ask && <div className="ask"><p>Include your saved places in the link?</p><button type="button" onClick={() => void share(false)}>Leave them out</button><button type="button" onClick={() => void share(true)}>Include them</button></div>}
      {note && (
        <div className="toast" role="status">
          <span>{note.text}</span>
          {note.sticky && <button type="button" className="quiet" aria-label="Dismiss link" onClick={() => setNote(null)}>×</button>}
        </div>
      )}

      {tab === 'homes' && (
        <>
          {state.compare.length < MAX_COMPARE && (
            <div className="compare-add">
              <SearchBox
                label="Add a home to compare" placeholder="Add a home to compare"
                allow={(hit) => hit.kind === 'home' && !state.compare.includes(index.homes.id[hit.index])}
                onChoose={(hit) => {
                  const r = toggleCompare(state, index.homes.id[hit.index])
                  if (!r.full) app.update({ compare: r.compare }, 'push')
                }}
              />
            </div>
          )}
          {missingIds.length > 0 && (
            <p className="warn" role="status">
              Not found in the current data: {missingIds.join(', ')}.{' '}
              <button type="button" className="link" onClick={() => app.update({ compare: state.compare.filter((id) => !missingIds.includes(id)) })}>Remove missing</button>
            </p>
          )}
          {compare.length < 2 && <p>{compare.length ? 'Add one more home to compare.' : 'No homes chosen yet.'} Search above or open a home on the map and choose Compare.</p>}
          {compare.length > 0 && (
            <>
              {state.flat && <p className="basis">Prices are for {flatLabel(state.flat)} flats only. <button type="button" className="link" onClick={() => app.update({ flat: null })}>Show all types</button></p>}
              {sliced && areaRange && <p className="basis">Figures are for units {areaPhrase(areaRange)} only. <button type="button" className="link" onClick={clearArea}>Show all sizes</button></p>}
              {periods.size > 1 && <p className="warn">These figures cover different periods. Check “Based on” before comparing.</p>}
              {homesCompareSpec && (
                <div className="row head table-head compare-table-head">
                  <span className="note">{count(compare.length)} {compare.length === 1 ? 'home' : 'homes'} compared</span>
                  <TableActions spec={homesCompareSpec} />
                </div>
              )}
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <td />
                      {compare.map((i, k) => (
                        <th key={h.id[i]} scope="col">
                          <i style={{ background: LINES[theme][k] }} />
                          <button type="button" className="link" onClick={() => open(i, true)}>{h.name[i]}</button>
                          <button type="button" className="quiet" aria-label={`Remove ${h.name[i]}`} onClick={() => app.update({ compare: state.compare.filter((x) => x !== h.id[i]) })}>×</button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map(([label, value]) => <tr key={label}><th scope="row">{label}</th>{compare.map((i) => <td key={h.id[i]}>{value(i)}</td>)}</tr>)}
                  </tbody>
                </table>
              </div>
              {trend && data.trends ? (
                <section className="wide">
                  <h2>{rent ? 'Monthly rent' : 'Price per sq ft'} by year</h2>
                  <Trend
                    years={data.trends.years}
                    kind={rent ? 'rent' : 'psf'}
                    partial={null}
                    series={compare.map((i, k) => {
                      const market = `${rent ? 'rent' : 'sale'}_${h.cls[i] === 0 ? 'hdb' : 'private'}` as const
                      return {
                        name: h.name[i],
                        values: trend.v.map((r) => r[i]),
                        samples: trend.n.map((r) => r[i]),
                        colour: LINES[theme][k],
                        partial: partialYear(data.trends!.last_month[market]),
                        start: startOf(data.trends!.first_month[market]),
                      }
                    })}
                  />
                </section>
              ) : trendsFailed && (
                <p className="note" role="alert">Yearly prices could not be loaded. <button type="button" className="link" onClick={() => void app.need('trends')}>Try again</button></p>
              )}
              {data.signals && (
                <details className="compare-signals">
                  <summary>Place signals ({data.signals.dims.length})</summary>
                  {signalsCompareSpec && (
                    <div className="row head table-head compare-table-head">
                      <span className="note">Scores out of 100</span>
                      <TableActions spec={signalsCompareSpec} />
                    </div>
                  )}
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          <td />
                          {compare.map((i, k) => <th key={h.id[i]} scope="col"><i style={{ background: LINES[theme][k] }} />{h.name[i]}</th>)}
                        </tr>
                      </thead>
                      <tbody>
                        {data.signals.dims.map((d, k) => (
                          <tr key={d.code} className="signal">
                            <th scope="row">{d.name}, out of 100{d.tip && <small>{d.tip}</small>}</th>
                            {compare.map((i) => <td key={h.id[i]}>{data.signals!.scores[k][i] ?? '–'}</td>)}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
            </>
          )}
        </>
      )}

      {tab === 'areas' && (
        <section aria-label="Compare areas" className="areas-compare">
          {state.flat && <p className="basis">Figures are for {flatLabel(state.flat)} flats only. <button type="button" className="link" onClick={() => app.update({ flat: null })}>Show all types</button></p>}
          {sliced && areaRange && <p className="basis">Figures are for units {areaPhrase(areaRange)} only. <button type="button" className="link" onClick={clearArea}>Show all sizes</button></p>}
          {activeAreas.length < MAX_COMPARE && (
            <div className="compare-add row">
              <select aria-label="Add an area to compare" value="" onChange={(e) => addArea(e.target.value)}>
                <option value="">Add a town or district (up to {MAX_COMPARE})</option>
                {availableAreas.filter((a) => !activeAreas.includes(a)).map((a) => <option key={a} value={a}>{areaDisplayName(a)}</option>)}
              </select>
            </div>
          )}
          {activeAreas.length === 0 && <p className="note">Choose up to four Singapore towns or postal districts to compare medians side by side.</p>}
          {activeAreas.length > 0 && (
            <>
              {areasCompareSpec && (
                <div className="row head table-head compare-table-head">
                  <span className="note">{count(areaSummaries.length)} {areaSummaries.length === 1 ? 'area' : 'areas'} compared</span>
                  <TableActions spec={areasCompareSpec} />
                </div>
              )}
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <td />
                      {areaSummaries.map((a, k) => (
                        <th key={a.name} scope="col">
                          <i style={{ background: LINES[theme][k] }} />
                          <span>{areaDisplayName(a.name)}</span>
                          <button type="button" className="quiet" aria-label={`Remove ${a.name}`} onClick={() => removeArea(a.name)}>×</button>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {areaRows.map(([label, fn]) => (
                      <tr key={label}>
                        <th scope="row">{label}</th>
                        {areaSummaries.map((a) => <td key={a.name}>{fn(a)}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data.trends ? (
                <section className="wide">
                  <h2>Area median {rent ? 'monthly rent' : 'price per sq ft'} by year</h2>
                  <Trend
                    years={data.trends.years}
                    kind={rent ? 'rent' : 'psf'}
                    partial={null}
                    series={activeAreas.flatMap((name, k) => {
                      const t = areaTrend(data, name, rent ? 'rent' : 'psf', state.flat)
                      return t ? [{ name, values: t.values, samples: t.counts, colour: LINES[theme][k], countNoun: 'home' }] : []
                    })}
                  />
                </section>
              ) : trendsFailed && (
                <p className="note" role="alert">Yearly prices could not be loaded. <button type="button" className="link" onClick={() => void app.need('trends')}>Try again</button></p>
              )}
            </>
          )}
        </section>
      )}

      {tab === 'shortlist' && <ShortlistPanel onOpenCompare={() => switchTab('homes')} />}
    </main>
  )
}
