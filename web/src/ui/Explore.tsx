import { lazy, memo, Suspense, useEffect, useState } from 'react'
import { bucket, figures, inView, isThin, metres, needsSample, type Data, type Result } from '../core/evidence'
import { CLASS_NAMES, count, distance, formatValue, shortLease } from '../core/format'
import { measureDataset, measureInfo, MEASURES } from '../core/measures'
import type { Hit } from '../core/search'
import type { HomeIndex, State } from '../core/types'
import { colourOf, stepsFor } from '../map/palette'
import { Colours } from './Colours'
import { Chips, ClassToggles, Filters } from './Filters'
import { Histogram } from './Histogram'
import { ChunkBoundary, useApp, useShown } from './hooks'
import { SearchBox } from './SearchBox'

const Priorities = lazy(() => import('./Priorities'))
const TradeOffScatter = lazy(() => import('./TradeOffScatter'))

function PrioritiesHold() {
  const app = useApp()
  useEffect(() => app.hold('priorities'), [app])
  return <div className="ghost" />
}

export function useOpenHome() {
  const app = useApp()
  return (i: number, move: boolean) => {
    const { index, state } = app.shown.get()
    if (!index) return
    const h = index.homes
    const patch: Partial<State> = { home: h.id[i], page: 'map' }
    if (move && h.loc[i] !== 2) patch.view = { ...state.view, lat: h.lat[i], lon: h.lon[i], zoom: Math.max(15.4, state.view.zoom), pitch: state.view.pitch || 45 }
    app.update(patch, 'push')
  }
}

export function Explore() {
  const app = useApp(), shown = useShown(), open = useOpenHome()
  const { state, data, result, summary, phase, theme, index } = shown
  const info = measureInfo(state.measure)
  const [about, setAbout] = useState(false)
  const [scatter, setScatter] = useState(false)
  const choose = (hit: Hit) => {
    if (hit.kind === 'home') return open(hit.index, true)
    if (hit.kind === 'area' && hit.view) {
      app.update({ home: null, view: { ...state.view, ...hit.view, pitch: 0, bearing: 0 } }, 'push')
      return
    }
    const s = index!.stations[hit.index]
    app.update({ home: null, view: { ...state.view, lat: s.lat, lon: s.lon, zoom: 14.6 } }, 'push')
  }
  const dataset = measureDataset(state.measure, state.ctx, state.classes, state.flat)
  return (
    <>
      <div className="block sticky-head">
        <SearchBox global label="Search homes and stations" placeholder="Search a block, condo, town or station" onChoose={choose} />
        <div className="segments" role="group" aria-label="Sale or rent">
          {(['sale', 'rent'] as const).map((c) => <button key={c} type="button" aria-pressed={state.ctx === c} onClick={() => app.update({ ctx: c })}>{c === 'sale' ? 'Buy' : 'Rent'}</button>)}
        </div>
        <ClassToggles />
      </div>
      <div className="block">
        <div className="measures" role="group" aria-label="Colour homes by">
          {MEASURES[state.ctx].map((m) => <button key={m.key} type="button" aria-pressed={state.measure === m.key} onClick={() => app.update({ measure: m.key, reverse: false })}>{m.label}</button>)}
        </div>
        {state.measure === 'match' && (
          <ChunkBoundary id="priorities_ui" label="Priorities">
            <Suspense fallback={<PrioritiesHold />}><Priorities /></Suspense>
          </ChunkBoundary>
        )}
        <div className="row head">
          <h2>
            {info.label}
            {info.unit && <small>{info.unit}</small>}
            {state.year != null && info.yearly && <small> · {state.year}</small>}
          </h2>
          <button type="button" className="quiet" aria-expanded={about} onClick={() => setAbout(!about)}>How it works</button>
        </div>
        {about && <p className="note">{info.about} <button type="button" className="link" onClick={() => app.update({ page: 'catalog', dataset }, 'push')}>See the data</button></p>}
        {result && summary && <Histogram result={result} summary={summary} theme={theme} />}
        {result && summary && <Colours result={result} summary={summary} theme={theme} />}
        <Filters />
        <Chips />
        {summary && summary.ranked.length >= 3 && (
          <>
            <button type="button" className="quiet" aria-expanded={scatter} onClick={() => setScatter(!scatter)}>
              {scatter ? 'Hide trade-off chart' : 'Trade-off chart'}
            </button>
            {scatter && (
              <ChunkBoundary id="scatter_ui" label="Trade-off chart" onClose={() => setScatter(false)}>
                <Suspense fallback={<div className="ghost tall" />}><TradeOffScatter /></Suspense>
              </ChunkBoundary>
            )}
          </>
        )}
      </div>
      <div className="block row head">
        <h2 aria-live="polite">{summary ? `${count(summary.ranked.length)} in view` : phase === 'loading' ? 'Loading homes' : 'Homes'}
          {summary?.median != null && <small>median {formatValue(state.measure, summary.median)}</small>}</h2>
        {result && <button type="button" className="quiet" onClick={() => app.update({ reverse: !state.reverse })}>{info.lowFirst !== state.reverse ? 'Lowest first' : 'Highest first'}</button>}
      </div>
      {phase === 'loading' && !result && <ul className="homes" aria-hidden="true">{Array.from({ length: 8 }, (_, k) => <li key={k} className="ghost" />)}</ul>}
      {result && summary && index && data && (summary.ranked.length
        ? <HomeList data={data} result={result} ranked={summary.ranked} index={index} theme={theme} selected={shown.home} onOpen={open} />
        : <Nothing />)}
    </>
  )
}

function Nothing() {
  const app = useApp(), { state, data, result, bounds, summary } = useShown()
  if (!data || !result) return null
  const h = data.homes, v = state.view
  const rpsfHdb = state.measure === 'rpsf' && (state.flat != null || (state.classes.length === 1 && state.classes[0] === 0))
  if (rpsfHdb) {
    return (
      <div className="empty">
        <p>Rent per sq ft is only published for private homes; HDB rentals have no floor area.</p>
        <div className="row">
          <button type="button" onClick={() => app.update({ classes: [1, 2], flat: null })}>Switch to Private</button>
          <button type="button" onClick={() => app.update({ measure: 'rent' })}>Use Monthly rent</button>
        </div>
      </div>
    )
  }
  const hasAnyPriority = Object.keys(state.weights).length > 0 || state.places.length > 0
  const hasPositiveWeight = Object.values(state.weights).some((w) => w > 0) || state.places.some((p) => p.weight > 0)
  if (state.measure === 'match' && !hasPositiveWeight) {
    return <p className="empty">{hasAnyPriority ? 'All priorities have weight 0, so there is nothing to score.' : 'No priorities yet, so there is nothing to score.'}</p>
  }
  let best = -1, near = Infinity
  for (let i = 0; i < result.shown.length; i++) {
    if (!result.shown[i] || !inView(data, i, null)) continue
    const m = metres(v.lat, v.lon, h.lat[i], h.lon[i])
    if (m < near) { near = m; best = i }
  }
  const hasFilters = (summary?.excluded ?? 0) > 0 || state.tenure != null || state.flat != null || state.classes.length > 0 || Object.keys(state.ranges).length > 0
  return (
    <div className="empty">
      <p>{summary?.excluded ? `Your filters exclude all ${count(summary.excluded)} homes here.` : bounds ? 'No homes with this figure in view.' : 'No homes match.'}</p>
      {hasFilters && <button type="button" onClick={() => app.update({ ranges: {}, flat: null, classes: [], tenure: null })}>Clear filters</button>}
      {state.year != null && measureInfo(state.measure).yearly && <button type="button" onClick={() => app.update({ year: null })}>Return to Latest</button>}
      {best >= 0 && <button type="button" onClick={() => app.update({ view: { ...v, lat: h.lat[best], lon: h.lon[best], zoom: 14.6 } }, 'push')}>Go to the nearest match, {distance(near)} away</button>}
    </div>
  )
}

const PAGE = 60
const HomeList = memo(function HomeList({ data, result, ranked, index, theme, selected, onOpen }: { data: Data; result: Result; ranked: number[]; index: HomeIndex; theme: 'light' | 'dark'; selected: number | null; onOpen: (i: number, move: boolean) => void }) {
  const app = useApp(), [limit, setLimit] = useState(PAGE)
  const h = index.homes, { state, scale } = result, colours = stepsFor(state, theme)
  const listKey = `${state.ctx}/${state.measure}`
  const [prevKey, setPrevKey] = useState(listKey)
  if (listKey !== prevKey) {
    setPrevKey(listKey)
    setLimit(PAGE)
  }
  const f = figures(data, state.flat, state.ctx, state.ranges.area)
  const checkSample = result.yearIndex == null && needsSample(state.measure)
  const windows = state.ctx === 'rent' ? f.rent_w : f.sale_w
  return (
    <ul className="homes" aria-label="Homes in view">
      {ranked.slice(0, limit).map((i) => {
        const v = result.values[i]!, s = h.station[i]
        const lease = shortLease(h.lease_end[i], data.asOfYear)
        const stationText = s != null && h.station_m[i] != null ? `${h.loc[i] === 1 ? 'about ' : ''}${distance(h.station_m[i]!)} to ${index.stations[s].name}` : null
        const cues: string[] = []
        if (isThin(result, i)) cues.push(`few ${state.ctx === 'rent' ? 'rentals' : 'sales'}`)
        if (checkSample && windows[i] === 36) cues.push('36m')
        if (state.measure === 'chg' && f.chg_mix[i] === 1) cues.push('size mix')
        return (
          <li key={h.id[i]}>
            <button
              type="button" aria-current={i === selected || undefined} data-home={h.id[i]} onClick={() => onOpen(i, true)}
              onPointerEnter={() => app.hover.set(i)} onPointerLeave={() => app.hover.set(null)} onFocus={() => app.hover.set(i)} onBlur={() => app.hover.set(null)}
            >
              <i style={{ background: colourOf(bucket(scale, v), scale.steps.length + 1, colours) }} />
              <span className="name">{h.name[i]}<small>{[CLASS_NAMES[h.cls[i]], state.measure === 'lease' ? null : lease, stationText].filter(Boolean).join(' · ')}</small></span>
              <span className="value">{formatValue(state.measure, v)}{state.measure === 'psf_yr' ? '/yr' : ''}{cues.length > 0 && <small>{cues.join(' · ')}</small>}</span>
            </button>
          </li>
        )
      })}
      {ranked.length > limit && <li><button type="button" className="more" onClick={() => setLimit(limit + PAGE)}>Show {Math.min(PAGE, ranked.length - limit)} more</button></li>}
    </ul>
  )
})
