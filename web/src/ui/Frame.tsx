import { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { canDraw } from '../core/webgl'
import { dataAge } from '../core/evidence'
import { islandView } from '../core/app'
import { partialYear, startOf } from '../core/format'
import { measureInfo } from '../core/measures'
import type { SourceKey } from '../core/types'
import { Explore } from './Explore'
import { ChunkBoundary, setShortlistTabHint, useApp, useIntent, useShown } from './hooks'

const HomePanel = lazy(() => import('./HomePanel'))
const Compare = lazy(() => import('./Compare'))
const Catalog = lazy(() => import('./Catalog'))
const FacilitiesMenu = lazy(() => import('./FacilitiesMenu'))
type Sheet = 'peek' | 'half' | 'full'

export function Frame() {
  const app = useApp(), { state, home, problems, phase, map, summary } = useShown()
  const [sheet, setSheet] = useState<Sheet>('half')
  const cycle = () => setSheet(sheet === 'half' ? 'full' : sheet === 'full' ? 'peek' : 'half')
  const list = useRef<HTMLDivElement>(null), place = useRef(0), restoring = useRef(false)
  // Opening a home moves the map and shortens the list. Its place comes back once the list is long enough again.
  useLayoutEffect(() => {
    if (home != null) { restoring.current = true; return }
    if (!restoring.current || !list.current) return
    list.current.scrollTop = place.current
    if (Math.abs(list.current.scrollTop - place.current) < 2) restoring.current = false
  }, [home, summary])
  // Opening a home needs room for it above the sheet.
  const [opened, setOpened] = useState(home)
  if (home !== opened) {
    setOpened(home)
    if (home != null) setSheet('half')
  }
  useEffect(() => app.surface()?.fit(), [app, sheet, home])
  // Closing a home returns focus to whatever opened the latest one.
  const origin = useRef<HTMLElement | null>(null), had = useRef(false)
  useEffect(() => {
    if (home != null) { had.current = true; return }
    if (!had.current) return
    had.current = false
    const from = origin.current, typing = from instanceof HTMLInputElement && matchMedia('(pointer: coarse)').matches
    ;(from?.isConnected && !typing ? from : list.current)?.focus({ preventScroll: true })
  }, [home])
  const letGo = () => { if (home == null) restoring.current = false }
  const onMap = state.page === 'map'
  return (
    <>
      <main className="frame" data-sheet={sheet} data-home={home != null || undefined} hidden={!onMap} onFocus={(e) => { if (!e.target.closest('.detail')) origin.current = e.target }}>
        <MapView />
        <div className="panel explore" role="region" aria-label="Explore homes" tabIndex={-1} ref={list} onPointerDown={letGo} onWheel={letGo} onScroll={(e) => { if (home == null && !restoring.current) place.current = e.currentTarget.scrollTop }}>
          <button type="button" className="handle" aria-label={`Panel height: ${sheet}`} onClick={cycle} />
          {phase === 'failed'
            ? <div className="empty" role="alert"><p>{problems[0]?.text}</p><button type="button" onClick={app.retry}>Try again</button></div>
            : <Explore />}
        </div>
        {home != null && phase === 'ready' && (
          <div className="panel detail" role="region" aria-label="Selected home">
            <button type="button" className="handle" aria-label={`Panel height: ${sheet}`} onClick={cycle} />
            <ChunkBoundary key={home} id="home_panel" label="Home details" onClose={() => app.update({ home: null }, 'push')}>
              <Suspense fallback={<Opening />}><HomePanel key={home} i={home} /></Suspense>
            </ChunkBoundary>
          </div>
        )}
        {map === 'unavailable' && <p className="no-map">This browser cannot draw the map because WebGL is off or missing. Search, prices and the data catalog still work.</p>}
        <div className="bottom"><YearControl /><Age /></div>
        <Tools />
        {phase === 'ready' && problems.length > 0 && <div className="problems" role="status">{problems.map((p) => <p key={p.id}>{p.text}</p>)}</div>}
      </main>
      {state.page !== 'map' && (
        <ChunkBoundary key={state.page} id={`page_${state.page}`} label={state.page === 'compare' ? 'Comparison' : 'Data catalog'} onClose={() => app.update({ page: 'map' }, 'push')} closeLabel="Back to map">
          <Suspense fallback={<Opening />}>
            {state.page === 'compare' && <Compare />}
            {state.page === 'catalog' && <Catalog />}
          </Suspense>
        </ChunkBoundary>
      )}
    </>
  )
}

function Opening() {
  const app = useApp()
  useEffect(() => app.hold('page'), [app])
  return <p className="loading">Loading</p>
}

function MapView() {
  const app = useApp(), box = useRef<HTMLDivElement>(null), started = useRef(false)
  const { data, state } = useShown()
  const ready = data != null
  const visible = state.page === 'map'
  useEffect(() => {
    // Prices come first: on a slow connection the map engine would compete with them.
    if (!ready || !visible || started.current || !box.current) return
    started.current = true
    if (!canDraw()) { app.mapStatus('unavailable'); return }
    app.mapStatus('loading')
    const container = box.current
    import('../map/engine')
      .then(({ createMap }) => app.attach(createMap(app, container, app.loader()!)))
      .catch((e: unknown) => { console.error(e); app.mapStatus('unavailable') })
  }, [app, ready, visible])
  return <div className="map" ref={box} role="region" aria-label="Map" />
}

function YearControl() {
  const app = useApp(), state = useIntent(), { data } = useShown()
  const supported = measureInfo(state.measure).yearly
  if (!supported) return <p className="year off">Past years: price per sq ft and monthly rent only.</p>
  const years = data?.trends?.years, sale = state.ctx === 'sale'
  if (!years) return <div className="year"><button type="button" className="quiet" onClick={() => void app.need('trends')} onPointerEnter={() => void app.need('trends')}>See past years</button></div>
  const t = data.trends!, k = state.year == null ? years.length : Math.max(0, years.indexOf(state.year))
  const wantHdb = state.flat != null || state.classes.length === 0 || state.classes.includes(0)
  const wantPriv = state.flat == null && (state.classes.length === 0 || state.classes.some((c) => c !== 0))
  const markets: [string, SourceKey][] = [
    ...(wantHdb ? [['HDB', sale ? 'sale_hdb' : 'rent_hdb'] as [string, SourceKey]] : []),
    ...(wantPriv ? [['private', sale ? 'sale_private' : 'rent_private'] as [string, SourceKey]] : []),
  ]
  const missing = state.year == null ? [] : markets.filter(([, mk]) => t.first_month[mk] != null && Math.floor(t.first_month[mk]! / 12) > state.year!).map(([who]) => who)
  const starts = state.year == null ? [] : markets.map(([who, mk]) => [who, startOf(t.first_month[mk])] as const).filter(([, s]) => s?.year === state.year).map(([who, s]) => `${who} ${s!.text}`)
  const lastMonths = state.year === years.at(-1) ? markets.map(([, mk]) => t.last_month[mk]).filter((m): m is number => m != null) : []
  const partial = lastMonths.length ? partialYear(Math.min(...lastMonths)) : null
  return (
    <div className="year">
      <b>{state.year ?? 'Latest'}{partial && <small> {partial}</small>}</b>
      <input type="range" aria-label="Year" aria-valuetext={state.year == null ? 'Latest' : String(state.year)} min="0" max={years.length} value={k} onChange={(e) => { const j = Number(e.target.value); app.update({ year: j >= years.length ? null : years[j] }) }} />
      {missing.length > 0 && <span className="note">{missing.join(' and ')} {sale ? 'sales' : 'rents'} not published for {state.year}</span>}
      {starts.length > 0 && <span className="note">{starts.join(', ')}</span>}
    </div>
  )
}

function Age() {
  const app = useApp(), { state, revision } = useShown()
  const m = app.loader()?.manifest
  if (!revision || !m) return null
  const age = dataAge(m, state.ctx, new Date().toISOString().slice(0, 10), state.measure, state.classes, state.flat)
  return <button type="button" className="age" data-late={age.late || undefined} onClick={() => app.update({ page: 'catalog', dataset: age.dataset }, 'push')}>{age.text}</button>
}

function Tools() {
  const app = useApp(), { theme, state, compare } = useShown()
  const [note, setNote] = useState<{ text: string; sticky?: boolean } | null>(null), [ask, setAsk] = useState(false)
  const [facOpen, setFacOpen] = useState(false), [facOn, setFacOn] = useState<string[]>([])
  const facBtn = useRef<HTMLButtonElement>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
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
  return (
    <nav className="tools" aria-label="Tools">
      <button type="button" onClick={() => { setShortlistTabHint(false); app.update({ page: 'compare' }, 'push') }}>{compare.length > 0 ? `Compare ${compare.length}` : 'Compare & saved'}</button>
      <button type="button" onClick={() => app.update({ page: 'catalog', dataset: null }, 'push')}>Data catalog</button>
      <button type="button" ref={facBtn} aria-expanded={facOpen} onClick={() => setFacOpen((v) => !v)}>{facOn.length > 0 ? `Facilities (${facOn.length})` : 'Facilities'}</button>
      <button type="button" onClick={() => (state.places.length ? setAsk(!ask) : void share(false))}>Share</button>
      <button type="button" onClick={() => app.update({ view: islandView() })}>Whole island</button>
      <button type="button" onClick={() => app.setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? 'Light' : 'Dark'}</button>
      {(facOpen || facOn.length > 0) && (
        <ChunkBoundary id="facilities_ui" label="Facilities" onClose={() => setFacOpen(false)}>
          <Suspense fallback={facOpen ? <div className="ask">Loading</div> : null}>
            <FacilitiesMenu open={facOpen} active={facOn} onChange={setFacOn} onClose={() => { setFacOpen(false); facBtn.current?.focus({ preventScroll: true }) }} />
          </Suspense>
        </ChunkBoundary>
      )}
      {ask && <div className="ask"><p>Include your saved places in the link?</p><button type="button" onClick={() => void share(false)}>Leave them out</button><button type="button" onClick={() => void share(true)}>Include them</button></div>}
      {note && (
        <div className="toast" role="status">
          <span>{note.text}</span>
          {note.sticky && <button type="button" className="quiet" aria-label="Dismiss link" onClick={() => setNote(null)}>×</button>}
        </div>
      )}
    </nav>
  )
}
