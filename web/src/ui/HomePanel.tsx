import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { MAX_COMPARE } from '../core/address'
import { toggleCompare, type MapPin } from '../core/app'
import { buildYieldHistory, closestAmenities, homeRentSlice, type YieldHistory } from '../core/enrichment'
import { figures, findComps, isUnitSliced, matchParts, median, metres, peerTrend, psfPerLeaseYear, THIN, yearly } from '../core/evidence'
import { gatherLocateFacilities } from '../core/facilities'
import { area, CLASS_NAMES, count, distance, flatLabel, formatValue, leaseText, month, partialYear, shortLease, sizeBandText, startOf } from '../core/format'
import { measureInfo } from '../core/measures'
import { getShortlistSnapshot, MAX_NOTE_LEN, subscribeShortlist, toggleShortlistHome, updateShortlistNote } from '../core/shortlist'
import { isoMonth, type TableColumn, type TableSpec } from '../core/table'
import { areaMatches } from '../core/unitSlice'
import type { HomeRentSlices, HomeTransactions, N, NearbyAmenity, PrimarySchool, Range } from '../core/types'
import { useOpenHome } from './Explore'
import { setShortlistTabHint, useApp, useShown } from './hooks'
import { TableActions } from './TableTools'
import { Trend, type Series } from './Trend'
import './panels.css'

const SIZE_BASIS = ['exact', 'midpoint estimate', 'open-ended lower bound', 'open-ended upper bound'] as const

const windowText = (n: N, w: N, noun: string) => `median of ${count(n ?? 0)} ${noun}${n === 1 ? '' : 's'} in ${w ?? 12} months`
const areaPhrase = ([lo, hi]: Range) =>
  lo != null && hi != null ? `${count(lo)} to ${area(hi)}` : lo != null ? `from ${area(lo)}` : `up to ${area(hi!)}`

function yieldReason(cls: number, saleN: N, rentN: N, saleArea: N, rentArea: N, rentPsf: N): string {
  const sn = saleN ?? 0, rn = rentN ?? 0
  if (sn < 3 && rn < 3) return 'fewer than 3 sales & rentals'
  if (sn < 3) return 'fewer than 3 sales'
  if (rn < 3) return 'fewer than 3 rentals'
  if (cls !== 0) {
    if (saleArea && rentArea && Math.abs(rentArea / saleArea - 1) > 0.25) return 'sizes sold vs rented differ >25%'
    if (rentPsf == null) return 'rental areas open-ended'
    return 'not enough comparable data'
  }
  return 'no single flat type has 3+ sales & rentals'
}

interface FloorTier { label: string; psf: number; count: number }
function floorTiers(tx: HomeTransactions, rows: number[]): FloorTier[] {
  const tiers: Record<'low' | 'mid' | 'high', number[]> = { low: [], mid: [], high: [] }
  for (const k of rows) {
    const z = tx.z[k]
    if (!z || tx.b[k] >= 2) continue
    const m = /^(\d+)(?:\s*[-–]\s*(\d+))?/.exec(tx.f[k].trim())
    if (!m) continue
    const lo = Number(m[1]), hi = m[2] ? Number(m[2]) : lo, mid = (lo + hi) / 2
    const psf = tx.a[k] / z
    if (mid <= 6) tiers.low.push(psf)
    else if (mid <= 15) tiers.mid.push(psf)
    else tiers.high.push(psf)
  }
  const out: FloorTier[] = []
  for (const [label, vals] of [['Low (1–6)', tiers.low], ['Mid (7–15)', tiers.mid], ['High (16+)', tiers.high]] as const) {
    if (vals.length) out.push({ label, psf: median(Float64Array.from(vals).sort()), count: vals.length })
  }
  return out.length >= 2 ? out : []
}

function PinIcon() {
  return (
    <svg className="pin-ico" viewBox="0 0 12 16" aria-hidden="true" focusable="false">
      <path d="M6 0C2.7 0 0 2.7 0 6c0 4.2 6 10 6 10s6-5.8 6-10c0-3.3-2.7-6-6-6zm0 8.2A2.2 2.2 0 1 1 6 3.8a2.2 2.2 0 0 1 0 4.4z" fill="currentColor" />
    </svg>
  )
}

export function HomePanel({ i }: { i: number }) {
  const app = useApp(), open = useOpenHome(), { state, data, index, theme, compare, problems, revision } = useShown()
  const shortlist = useSyncExternalStore(subscribeShortlist, getShortlistSnapshot)
  const title = useRef<HTMLHeadingElement>(null)
  const [full, setFull] = useState(false)
  const [placesFull, setPlacesFull] = useState(false)
  const [located, setLocated] = useState(false)
  const [shortlistErr, setShortlistErr] = useState<string | null>(null)
  const [schools, setSchools] = useState<PrimarySchool[] | null>(null)
  const [amenities, setAmenities] = useState<NearbyAmenity[] | null>(null)
  const [schoolsDone, setSchoolsDone] = useState(false)
  const [amenitiesDone, setAmenitiesDone] = useState(false)
  const [rentSlices, setRentSlices] = useState<HomeRentSlices | null>(null)
  const [pinnedKey, setPinnedKey] = useState<string | null>(null)
  const pinnedRef = useRef<{ key: string; pin: MapPin } | null>(null)
  const clearPin = useCallback(() => {
    pinnedRef.current = null
    setPinnedKey(null)
    app.surface()?.setPin(null)
  }, [app])
  useEffect(() => title.current?.focus({ preventScroll: true }), [])
  useEffect(() => () => clearPin(), [clearPin, i])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return
      clearPin()
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [clearPin])
  const loader = app.loader()
  const hasNamedSchools = Boolean(loader?.has('primary_schools'))
  const hasAmenities = Boolean(loader?.has('nearby_amenities'))
  const hasRentSlices = Boolean(loader?.has('home_rent_slices'))
  const isRentCtx = state.ctx === 'rent'
  useEffect(() => {
    if (!hasNamedSchools || !loader || schools != null) return
    let live = true
    loader.primarySchools().then(
      (res) => { if (live) { setSchools(res.schools); setSchoolsDone(true) } },
      () => { if (live) setSchoolsDone(true) },
    )
    return () => { live = false }
  }, [hasNamedSchools, loader, located, schools])
  useEffect(() => {
    if (!hasAmenities || !loader || amenities != null) return
    let live = true
    loader.nearbyAmenities().then(
      (res) => { if (live) { if (res) setAmenities(res.items); setAmenitiesDone(true) } },
      () => { if (live) setAmenitiesDone(true) },
    )
    return () => { live = false }
  }, [hasAmenities, loader, located, amenities])
  useEffect(() => {
    if (!isRentCtx || !hasRentSlices || !loader) return
    let live = true
    loader.rentSlices().then((res) => { if (live && res) setRentSlices(res) }, () => undefined)
    return () => { live = false }
  }, [isRentCtx, hasRentSlices, loader])

  const locateItems = useMemo(() => {
    if (!located || !data || !index || data.homes.loc[i] === 2) return []
    return gatherLocateFacilities(data.homes.lat[i], data.homes.lon[i], 1000, {
      stations: index.stations,
      schools,
      amenities,
    })
  }, [located, data, index, i, schools, amenities])

  const surface = app.surface()
  useEffect(() => {
    if (!located || !data || data.homes.loc[i] === 2) {
      surface?.setLocate(null)
      return
    }
    surface?.setLocate({ lat: data.homes.lat[i], lon: data.homes.lon[i], radiusM: 1000, items: locateItems })
  }, [located, surface, data, i, locateItems])
  useEffect(() => () => { app.surface()?.setLocate(null) }, [app])

  const nearbySchools = useMemo(() => {
    if (!schools || !data || data.homes.loc[i] === 2) return null
    const lat0 = data.homes.lat[i], lon0 = data.homes.lon[i]
    const within1: { name: string; m: number; lat: number; lon: number }[] = []
    const within2: { name: string; m: number; lat: number; lon: number }[] = []
    for (const sc of schools) {
      const m = metres(lat0, lon0, sc.lat, sc.lon)
      if (m <= 1000) within1.push({ name: sc.name, m, lat: sc.lat, lon: sc.lon })
      else if (m <= 2000) within2.push({ name: sc.name, m, lat: sc.lat, lon: sc.lon })
    }
    within1.sort((a, b) => a.m - b.m || (a.name < b.name ? -1 : 1))
    within2.sort((a, b) => a.m - b.m || (a.name < b.name ? -1 : 1))
    return { within1, within2 }
  }, [schools, data, i])

  const nearby = useMemo(
    () => (amenities && data && data.homes.loc[i] !== 2 ? closestAmenities(amenities, data.homes.lat[i], data.homes.lon[i], 2000) : []),
    [amenities, data, i],
  )
  const rentSlice = useMemo(() => (rentSlices ? homeRentSlice(rentSlices, i) : null), [rentSlices, i])
  const yieldHistory = useMemo(() => (data ? buildYieldHistory(data, i, state.flat) : null), [data, i, state.flat])

  if (!data || !index) return null
  const h = data.homes, f = figures(data, state.flat, state.ctx, state.ranges.area), rent = state.ctx === 'rent', id = h.id[i], failed = h.loc[i] === 2
  const areaRange = state.ranges.area, sliced = isUnitSliced(data, state.ctx, areaRange)
  const sliceText = sliced && areaRange ? `units ${areaPhrase(areaRange)}, ` : ''
  const noun = rent ? 'rental' : 'sale'
  const n = rent ? f.rent_n[i] : f.sale_n[i], w = rent ? f.rent_w[i] : f.sale_w[i]
  const headKey = rent ? 'rent' : 'psf', head = rent ? f.rent[i] : f.psf[i]
  const lease = leaseText(h.lease_end[i], data.asOfYear)
  const trend = yearly(data, rent ? 'rent' : 'psf', state.flat)
  const peer = peerTrend(data, i, rent ? 'rent' : 'psf', state.flat)
  const market = `${rent ? 'rent' : 'sale'}_${h.cls[i] === 0 ? 'hdb' : 'private'}` as const
  const last = data.trends?.last_month[market] ?? null
  const endM = index.end_month[market]
  const srcLabel = h.cls[i] === 0 ? 'HDB' : 'URA'
  const compared = state.compare.includes(id)
  const shortlisted = shortlist.items.find((x) => x.id === id) ?? null
  const leaseShort = shortLease(h.lease_end[i], data.asOfYear)
  const leaseEndYear = h.lease_end[i] != null && h.lease_end[i]! > 0 && h.lease_end[i]! < 9999 ? h.lease_end[i]! : null
  const psfYr = psfPerLeaseYear(f.psf[i], h.lease_end[i], data.asOfYear)
  const psfYrLeft = leaseEndYear != null ? leaseEndYear - data.asOfYear : null
  const psfYrReason = h.lease_end[i] == null
    ? 'lease unknown'
    : h.lease_end[i] === 0
      ? 'freehold'
      : h.lease_end[i]! >= 9999
        ? '999-yr lease'
        : psfYrLeft != null && psfYrLeft < 1
          ? 'lease expired'
          : 'needs sale PSF'
  const homeOrigin: [number, number] | undefined = failed ? undefined : [h.lat[i], h.lon[i]]
  const previewPin = (pin: MapPin) => app.surface()?.setPin(pin, false)
  const leavePin = () => app.surface()?.setPin(pinnedRef.current?.pin ?? null, false)
  const togglePin = (key: string, pin: MapPin) => {
    if (pinnedRef.current?.key === key) {
      clearPin()
    } else {
      pinnedRef.current = { key, pin }
      setPinnedKey(key)
      app.surface()?.setPin(pin, true)
    }
  }
  const placeIdx = state.places.findIndex((p) => p.name.toLowerCase() === h.name[i].toLowerCase() || (!failed && metres(p.lat, p.lon, h.lat[i], h.lon[i]) < 50))
  const isSavedPlace = placeIdx >= 0
  const comps = findComps(data, i, state, 3)

  const togglePlace = () => {
    if (isSavedPlace) {
      setPlacesFull(false)
      app.update({ places: state.places.filter((_, idx) => idx !== placeIdx) })
      return
    }
    if (state.places.length >= 10) {
      setPlacesFull(true)
      return
    }
    setPlacesFull(false)
    app.update({ places: [...state.places, { name: h.name[i], lat: h.lat[i], lon: h.lon[i], weight: 50 }], measure: 'match' })
  }

  const trendsUnsupported = loader != null && !loader.has('home_trends')
  const trendsFailed = problems.some((p) => p.id === 'trends')
  const flatsFailed = Boolean(state.flat && problems.some((p) => p.id === 'flats'))

  const series: Series[] = trend ? [
    { name: h.name[i], values: trend.v.map((r) => r[i]), samples: trend.n.map((r) => r[i]), colour: theme === 'dark' ? '#72bfab' : '#2a7084' },
    ...(peer ? [{ name: peer.label, values: peer.values, samples: peer.counts, colour: theme === 'dark' ? '#9daaa6' : '#5a6863', dashed: true, countNoun: 'home' }] : []),
  ] : []

  const cn0 = f.chg_n0[i], cn1 = f.chg_n1[i], cmix = f.chg_mix[i]
  const chgMissingReason = cn0 != null && cn1 != null
    ? `needs 3+ sales each yr (${cn1} vs ${cn0})`
    : 'needs 3+ sales each 12m'
  const rpsfReason = state.flat || h.cls[i] === 0
    ? 'HDB rentals have no floor area'
    : (f.rent_n[i] ?? 0) > 0 ? 'rental areas open-ended' : null

  return (
    <section className="home" aria-label="Home details">
      <header>
        <h2 ref={title} tabIndex={-1}>{h.name[i]}</h2>
        <button type="button" className="quiet close" aria-label="Close home details" onClick={() => app.update({ home: null }, 'push')}>×</button>
        <p>{[CLASS_NAMES[h.cls[i]], h.alt[i], h.area[i], lease].filter(Boolean).join(', ')}</p>
      </header>
      <div className="block">
        {head != null
          ? <><p><strong className="headline">{formatValue(headKey, head)}</strong> <span className="unit">{rent ? 'a month' : 'per sq ft'}</span></p>
              <p className="basis">
                {state.flat ? `${flatLabel(state.flat)} flats, ` : ''}{sliceText}{windowText(n, w, noun)}
                {endM != null ? `, ending ${month(endM)}` : ''} · {srcLabel}
                {(n ?? 0) < 3 && <em> Few {noun}s, treat with care.</em>}
              </p></>
          : (n ?? 0) > 0
            ? <p className="basis"><b>{rent ? 'Monthly rent' : 'Price per sq ft'} unavailable (floor area missing).</b> {state.flat ? `${flatLabel(state.flat)} flats, ` : ''}{sliceText}{windowText(n, w, noun)}{endM != null ? `, ending ${month(endM)}` : ''} · {srcLabel}</p>
            : <p className="basis"><b>No {noun}s{sliced && areaRange ? ` for units ${areaPhrase(areaRange)}` : ''} in the latest 36 months.</b>{trend && last != null && trend.v.some((r) => r[i] != null) && ' Older ones are listed below.'}</p>}
        {state.year != null && measureInfo(state.measure).yearly && (
          <p className="note">Map is showing {state.year}; headline above is the latest {w ?? 12}-month figure.</p>
        )}
        {!state.flat && h.mixed[i] === 1 && head != null && <p className="note">Combines all flat types in the block.</p>}
        <dl className="facts">
          {rent
            ? <>
                <div><dt>Rent per sq ft</dt><dd>{formatValue('rpsf', f.rent_psf[i])}{f.rent_psf[i] != null ? <small>estimate</small> : rpsfReason && <small>{rpsfReason}</small>}</dd></div>
                <div><dt>Typical size</dt><dd>{f.rent_area[i] == null ? '–' : area(f.rent_area[i]!)}</dd></div>
                {!state.flat && rentSlice && (
                  <div>
                    <dt>12-month rent change</dt>
                    <dd>
                      {formatValue('chg', rentSlice.rentChange.chg)}
                      {rentSlice.rentChange.chg != null
                        ? <small>{sliced ? 'whole building · ' : ''}{rentSlice.rentChange.n1 > 0 && rentSlice.rentChange.n0 > 0 ? `${rentSlice.rentChange.n1} vs ${rentSlice.rentChange.n0} rentals` : ''}{rentSlice.rentChange.mix === 1 ? `${rentSlice.rentChange.n1 > 0 ? ' · ' : ''}sizes rented differ` : ''}</small>
                        : <small>needs 3+ rentals each yr ({rentSlice.rentChange.n1} vs {rentSlice.rentChange.n0})</small>}
                    </dd>
                  </div>
                )}
              </>
            : <>
                <div><dt>Typical price</dt><dd>{formatValue('price', f.price[i])}</dd></div>
                <div><dt>Typical size</dt><dd>{f.sale_area[i] == null ? '–' : area(f.sale_area[i]!)}</dd></div>
                <div>
                  <dt>12-month change</dt>
                  <dd>
                    {formatValue('chg', f.chg[i])}
                    {f.chg[i] != null
                      ? <small>{sliced ? 'whole building · ' : ''}{cn1 != null && cn0 != null && cn1 > 0 && cn0 > 0 ? `${cn1} vs ${cn0} sales` : ''}{cmix === 1 ? `${cn1 != null && cn1 > 0 ? ' · ' : ''}sizes sold differ` : ''}</small>
                      : <small>{chgMissingReason}</small>}
                  </dd>
                </div>
                <div>
                  <dt>PSF / lease yr</dt>
                  <dd>
                    {psfYr != null ? `${formatValue('psf_yr', psfYr)}/yr` : '–'}
                    {psfYr != null && psfYrLeft != null
                      ? <small>over {psfYrLeft} {psfYrLeft === 1 ? 'yr' : 'yrs'} left</small>
                      : <small>{psfYrReason}</small>}
                  </dd>
                </div>
              </>}
          <div>
            <dt>Gross yield</dt>
            <dd>
              {formatValue('yld', f.yld[i])}
              {f.yld[i] != null
                ? <small>{sliced ? 'whole building' : 'estimate'}</small>
                : (() => {
                    const yBase = sliced ? figures(data, state.flat) : f
                    return <small>{yieldReason(h.cls[i], yBase.sale_n[i], yBase.rent_n[i], yBase.sale_area[i], yBase.rent_area[i], yBase.rent_psf[i])}</small>
                  })()}
            </dd>
          </div>
          <div>
            <dt>Remaining lease</dt>
            <dd>
              {leaseShort ?? '–'}
              {leaseEndYear != null && <small>ends {leaseEndYear}</small>}
            </dd>
          </div>
        </dl>
        <div className="actions">
          <button
            type="button"
            aria-pressed={Boolean(shortlisted)}
            onClick={() => {
              const r = toggleShortlistHome(id)
              setShortlistErr(r.ok ? null : (r.error ?? 'Could not save shortlist.'))
            }}
          >
            {shortlisted ? 'Shortlisted' : 'Save to shortlist'}
          </button>
          {shortlist.items.length > 0 && (
            <button
              type="button"
              onClick={() => { setShortlistTabHint(true); app.update({ page: 'compare' }, 'push') }}
            >
              Shortlist ({shortlist.items.length})
            </button>
          )}
          <button type="button" aria-pressed={compared} onClick={() => { const r = toggleCompare(state, id); setFull(r.full); if (!r.full) app.update({ compare: r.compare }, 'push') }}>{compared ? 'In comparison' : 'Compare'}</button>
          {compare.length > 1 && <button type="button" onClick={() => { setShortlistTabHint(false); app.update({ page: 'compare' }, 'push') }}>View {compare.length} side by side</button>}
          {!failed && <button type="button" aria-pressed={isSavedPlace} onClick={togglePlace}>{isSavedPlace ? 'Scoring near here' : 'Score homes near here'}</button>}
        </div>
        {shortlisted && (
          <div className="note-box">
            <label htmlFor="home-private-note">Private note (local to this browser)</label>
            <input
              id="home-private-note"
              type="text"
              maxLength={MAX_NOTE_LEN}
              placeholder="Add a private note"
              value={shortlisted.note}
              onChange={(e) => {
                const r = updateShortlistNote(id, e.target.value)
                setShortlistErr(r.ok ? null : (r.error ?? 'Could not save note.'))
              }}
            />
          </div>
        )}
        {shortlistErr && <p className="warn" role="status">{shortlistErr}</p>}
        {full && <p className="note" role="status">You can compare four homes. Remove one first.</p>}
        {placesFull && <p className="note" role="status">You can save up to 10 places. Remove one in Priorities first.</p>}
      </div>
      {rent && h.cls[i] !== 0 && !state.flat && rentSlice && rentSlice.bedrooms.length > 0 && (() => {
        const bedroomSpec: TableSpec = {
          title: 'Private rentals by bedroom',
          subtitle: [h.name[i], CLASS_NAMES[h.cls[i]], h.area[i]].filter(Boolean).join(' · '),
          filename: `${h.name[i]}-rentals-by-bedroom`,
          source: 'URA Private Residential Rentals',
          revision,
          note: 'Medians over the latest 12 months (36 months if fewer than 3 rentals). Rent PSF is an estimate from URA floor-area bands.',
          columns: [
            { key: 'bedrooms', label: 'Bedrooms', filterable: true },
            { key: 'rent', label: 'Rent / mo', numeric: true, summary: true, formatSummary: (v) => formatValue('rent', v) },
            { key: 'rpsf', label: 'Rent PSF', numeric: true, summary: true, formatSummary: (v) => formatValue('rpsf', v) },
            { key: 'area', label: 'Size (sqft)', numeric: true, summary: true, formatSummary: (v) => area(v) },
            { key: 'deals', label: 'Deals', numeric: true },
            { key: 'window', label: 'Window (months)', filterable: true },
          ],
          rows: rentSlice.bedrooms.map((b) => ({
            id: b.bucket,
            cells: [
              b.label,
              formatValue('rent', b.rent),
              formatValue('rpsf', b.rpsf),
              b.area == null ? '–' : area(b.area),
              `${count(b.n)}${b.win === 36 ? ' (36m)' : ''}${b.n < THIN ? ' · few' : ''}`,
              `${b.win}m`,
            ],
            raw: [b.label, b.rent, b.rpsf, b.area, b.n, b.win],
          })),
        }
        return (
          <div className="block">
            <div className="row head table-head">
              <h3>Private rentals by bedroom</h3>
              <TableActions spec={bedroomSpec} />
            </div>
            <table className="tx-table">
              <thead>
                <tr>
                  <th>Bedrooms</th>
                  <th>Rent / mo</th>
                  <th>Rent PSF</th>
                  <th>Size</th>
                  <th>Deals</th>
                </tr>
              </thead>
              <tbody>
                {rentSlice.bedrooms.map((b) => (
                  <tr key={b.bucket}>
                    <td>{b.label}</td>
                    <td>{formatValue('rent', b.rent)}</td>
                    <td>{formatValue('rpsf', b.rpsf)}</td>
                    <td>{b.area == null ? '–' : area(b.area)}</td>
                    <td>{count(b.n)}{b.win === 36 ? ' (36m)' : ''}{b.n < THIN ? ' · few' : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note">Medians over the latest 12 months (36 months if fewer than 3 rentals). Rent PSF is an estimate from URA floor-area bands.</p>
          </div>
        )
      })()}
      <div className="block">
        <h3>{rent ? 'Monthly rent' : 'Price per sq ft'} by year</h3>
        {trendsUnsupported
          ? <p className="note">Yearly prices need a newer version of this page. <button type="button" className="link" onClick={() => location.reload()}>Reload</button></p>
          : trendsFailed
            ? <p className="note" role="alert">Yearly prices could not be loaded. <button type="button" className="link" onClick={() => void app.need('trends')}>Try again</button></p>
            : flatsFailed
              ? <p className="note" role="alert">Flat-type trends could not be loaded. <button type="button" className="link" onClick={() => void app.need('flats')}>Try again</button></p>
              : data.trends && trend
                ? <Trend years={data.trends.years} kind={rent ? 'rent' : 'psf'} partial={partialYear(last)} start={startOf(data.trends.first_month[market])} series={series} />
                : data.trends && state.flat && data.flats && !data.flats.by_type[state.flat]
                  ? <p className="note">No yearly figures for this flat type.</p>
                  : <div className="ghost tall" />}
        {yieldHistory && (
          <YieldHistoryBlock
            history={yieldHistory}
            theme={theme}
            homeName={h.name[i]}
            subtitle={[h.name[i], CLASS_NAMES[h.cls[i]], h.area[i], state.flat ? `${flatLabel(state.flat)} flats` : ''].filter(Boolean).join(' · ')}
            srcLabel={srcLabel}
            revision={revision}
          />
        )}
      </div>
      <Transactions key={i} i={i} name={h.name[i]} />
      {comps.length > 0 && (
        <div className="block">
          <div className="row head">
            <h3>Comparable homes nearby</h3>
            <button
              type="button" className="quiet"
              onClick={() => { setShortlistTabHint(false); app.update({ compare: [id, ...comps.slice(0, MAX_COMPARE - 1).map((c) => h.id[c.index])], page: 'compare' }, 'push') }}
            >
              Compare these
            </button>
          </div>
          <ul className="comps">
            {comps.map((c) => {
              const compDetail = `${distance(c.distanceM)} · ${formatValue(headKey, rent ? f.rent[c.index] : f.psf[c.index])}${rent ? '/mo' : '/sqft'}`
              const compPin: MapPin | null = h.loc[c.index] !== 2
                ? { lat: h.lat[c.index], lon: h.lon[c.index], label: h.name[c.index], detail: compDetail, from: homeOrigin }
                : null
              return (
                <li key={h.id[c.index]}>
                  <button
                    type="button" className="link"
                    onMouseEnter={compPin ? () => previewPin(compPin) : undefined}
                    onMouseLeave={compPin ? leavePin : undefined}
                    onFocus={compPin ? () => previewPin(compPin) : undefined}
                    onBlur={compPin ? leavePin : undefined}
                    onClick={() => { clearPin(); open(c.index, true) }}
                  >
                    {h.name[c.index]}
                  </button>
                  <small>{compDetail}</small>
                </li>
              )
            })}
          </ul>
        </div>
      )}
      <div className="block">
        {failed ? (
          <>
            <h3>Around it</h3>
            <p className="note">We could not verify where this home is, so it is not on the map and distances are not shown.</p>
            <Signals i={i} failed />
          </>
        ) : (
          <>
            <div className="row head">
              <h3>Around it</h3>
              <button
                type="button"
                className="quiet"
                aria-pressed={located}
                onClick={() => setLocated((v) => !v)}
              >
                {located ? 'Locating 1 km' : 'Locate'}
              </button>
            </div>
            {located && (
              <p className="note" role="status">
                {locateItems.length > 0
                  ? `Showing ${count(locateItems.length)} ${locateItems.length === 1 ? 'facility' : 'facilities'} within 1 km`
                  : 'No mapped facilities within 1 km'}
                {((hasNamedSchools && !schoolsDone) || (hasAmenities && !amenitiesDone)) ? ' (loading more…)' : ''}
              </p>
            )}
            {h.station[i] != null && (() => {
              const st = index.stations[h.station[i]!]
              const distText = `${h.loc[i] === 1 ? 'about ' : ''}${distance(h.station_m[i]!)}`
              const key = `station:${st.name}`
              const pin: MapPin = { lat: st.lat, lon: st.lon, label: `${st.name} station`, detail: distText, from: homeOrigin }
              return (
                <ul className="pin-list">
                  <li>
                    <button
                      type="button" className="pin-row" aria-pressed={pinnedKey === key}
                      title="Show on map; click to frame"
                      onMouseEnter={() => previewPin(pin)} onMouseLeave={leavePin}
                      onFocus={() => previewPin(pin)} onBlur={leavePin}
                      onClick={() => togglePin(key, pin)}
                    >
                      <span className="pin-name"><PinIcon />{st.name}{st.codes.length > 0 && ` (${st.codes.join('/')})`} station</span>
                      <span className="pin-val">{distText}</span>
                    </button>
                  </li>
                </ul>
              )
            })()}
            {(h.pri1[i] != null || h.pri2[i] != null) && (
              <dl className="lines">
                {h.pri1[i] != null && <div><dt>Primary schools within 1 km</dt><dd>{h.pri1[i]}</dd></div>}
                {h.pri2[i] != null && <div><dt>Primary schools 1 to 2 km</dt><dd>{h.pri2[i]}</dd></div>}
              </dl>
            )}
            {nearbySchools && (nearbySchools.within1.length > 0 || nearbySchools.within2.length > 0) && (
              <details onToggle={(e) => { if (!e.currentTarget.open && pinnedRef.current?.key.startsWith('school:')) clearPin() }}>
                <summary onClick={(e) => { if ((e.currentTarget.parentElement as HTMLDetailsElement | null)?.open && pinnedRef.current?.key.startsWith('school:')) clearPin() }}>Named primary schools ({nearbySchools.within1.length + nearbySchools.within2.length})</summary>
                <div className="schools-list">
                  {nearbySchools.within1.length > 0 && (
                    <>
                      <p className="note">Within 1 km</p>
                      <ul className="pin-list">
                        {nearbySchools.within1.map((sc) => {
                          const distText = distance(sc.m)
                          const key = `school:${sc.name}`
                          const pin: MapPin = { lat: sc.lat, lon: sc.lon, label: sc.name, detail: distText, from: homeOrigin }
                          return (
                            <li key={sc.name}>
                              <button
                                type="button" className="pin-row" aria-pressed={pinnedKey === key}
                                title="Show on map; click to frame"
                                onMouseEnter={() => previewPin(pin)} onMouseLeave={leavePin}
                                onFocus={() => previewPin(pin)} onBlur={leavePin}
                                onClick={() => togglePin(key, pin)}
                              >
                                <span className="pin-name"><PinIcon />{sc.name}</span>
                                <span className="pin-val">{distText}</span>
                              </button>
                            </li>
                          )
                        })}
                      </ul>
                    </>
                  )}
                  {nearbySchools.within2.length > 0 && (
                    <>
                      <p className="note">1 to 2 km</p>
                      <ul className="pin-list">
                        {nearbySchools.within2.map((sc) => {
                          const distText = distance(sc.m)
                          const key = `school:${sc.name}`
                          const pin: MapPin = { lat: sc.lat, lon: sc.lon, label: sc.name, detail: distText, from: homeOrigin }
                          return (
                            <li key={sc.name}>
                              <button
                                type="button" className="pin-row" aria-pressed={pinnedKey === key}
                                title="Show on map; click to frame"
                                onMouseEnter={() => previewPin(pin)} onMouseLeave={leavePin}
                                onFocus={() => previewPin(pin)} onBlur={leavePin}
                                onClick={() => togglePin(key, pin)}
                              >
                                <span className="pin-name"><PinIcon />{sc.name}</span>
                                <span className="pin-val">{distText}</span>
                              </button>
                            </li>
                          )
                        })}
                      </ul>
                    </>
                  )}
                </div>
              </details>
            )}
            <p className="note">Straight-line estimates{h.loc[i] === 1 ? ' from an approximate location' : ''}. Confirm school bands with OneMap before relying on them.</p>
            {nearby.length > 0 && (
              <>
                <h3>Around this home (straight-line distance)</h3>
                <ul className="pin-list">
                  {nearby.map((a) => {
                    const distText = `${h.loc[i] === 1 ? 'about ' : ''}${distance(a.distanceM)}`
                    const key = `amenity:${a.kind}:${a.name}`
                    const pin: MapPin = { lat: a.lat, lon: a.lon, label: `${a.label}: ${a.name}`, detail: distText, from: homeOrigin }
                    return (
                      <li key={a.kind}>
                        <button
                          type="button" className="pin-row" aria-pressed={pinnedKey === key}
                          title="Show on map; click to frame"
                          onMouseEnter={() => previewPin(pin)} onMouseLeave={leavePin}
                          onFocus={() => previewPin(pin)} onBlur={leavePin}
                          onClick={() => togglePin(key, pin)}
                        >
                          <span className="pin-name"><PinIcon />{a.label}: {a.name}</span>
                          <span className="pin-val">{distText}</span>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </>
            )}
            <Signals i={i} failed={false} />
          </>
        )}
      </div>
    </section>
  )
}

function Signals({ i, failed }: { i: number; failed: boolean }) {
  const app = useApp(), { data, state, problems } = useShown()
  const loader = app.loader()
  if (loader != null && !loader.has('home_signals')) {
    return <p className="note">Place scores need a newer version of this page. <button type="button" className="link" onClick={() => location.reload()}>Reload</button></p>
  }
  if (!data?.signals) {
    if (problems.some((p) => p.id === 'signals')) {
      return <p className="note" role="alert">Place scores could not be loaded. <button type="button" className="link" onClick={() => void app.need('signals')}>Try again</button></p>
    }
    return <div className="ghost tall" />
  }
  if (state.measure === 'match') {
    const parts = matchParts(data, i, state.weights, state.places)
    if (parts.length) {
      const hasScore = parts.some((p) => p.score != null)
      return (
        <>
          <h3>{hasScore ? `Why it scores ${formatValue('match', parts.reduce((a, p) => a + p.points, 0))}` : 'No match score: place signals unavailable'}</h3>
          <dl className="bars">
            {parts.sort((a, b) => b.points - a.points || b.weight - a.weight).map((p) => (
              <div key={p.key}>
                <dt>{p.name}<small>w:{p.weight}{p.score != null ? ` · ${Math.round(p.score)}/100` : ''}</small></dt>
                <dd><i style={{ width: `${p.score ?? 0}%` }} /></dd>
                <dd>{p.score == null ? 'no data' : `+${p.points.toFixed(0)}`}</dd>
              </div>
            ))}
          </dl>
        </>
      )
    }
  }
  const dims = data.signals.dims
    .map((d, k) => ({ d, s: data.signals!.scores[k][i] }))
    .filter((x): x is { d: typeof x.d; s: number } => x.s != null && (!failed || x.d.code === 'value_for_money'))
  if (!dims.length) return null
  return (
    <details>
      <summary>{failed ? 'Value score out of 100' : 'Place scores out of 100'}</summary>
      <dl className="bars">
        {dims.sort((a, b) => b.s - a.s).map(({ d, s }) => (
          <div key={d.code}>
            <dt>{d.name}{d.tip && <small>{d.tip}</small>}</dt>
            <dd><i style={{ width: `${s}%` }} /></dd>
            <dd>{s}</dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

function Transactions({ i, name }: { i: number; name: string }) {
  const app = useApp(), { state, data, revision } = useShown()
  const [tx, setTx] = useState<HomeTransactions | null>(null), [failed, setFailed] = useState(false), [limit, setLimit] = useState(8), [turn, setTurn] = useState(0)
  const [allSizes, setAllSizes] = useState(false)
  const areaRange = state.ranges.area
  const hasArea = Boolean(areaRange && (areaRange[0] != null || areaRange[1] != null))
  const areaKey = hasArea ? `${areaRange![0] ?? ''}~${areaRange![1] ?? ''}` : ''
  const [prevCtx, setPrevCtx] = useState(state.ctx)
  const [prevAreaKey, setPrevAreaKey] = useState(areaKey)
  if (state.ctx !== prevCtx) {
    setPrevCtx(state.ctx)
    setAllSizes(false)
    setLimit(8)
  }
  if (areaKey !== prevAreaKey) {
    setPrevAreaKey(areaKey)
    setAllSizes(false)
    setLimit(8)
  }
  useEffect(() => {
    let live = true
    app.loader()?.transactions(i).then(
      (t) => { if (live) { setTx(t); setFailed(false); app.problem('transactions', null) } },
      () => { if (live) { setFailed(true); app.problem('transactions', `Transactions for ${name} could not be loaded.`) } },
    )
    return () => { live = false; app.problem('transactions', null) }
  }, [app, i, name, turn])
  const kind = state.ctx === 'rent' ? 1 : 0, noun = kind ? 'rentals' : 'sales'
  const filterByArea = hasArea && !allSizes
  const rows = useMemo(() => {
    if (!tx) return []
    const base = tx.m.map((_, k) => k).filter((k) => tx.k[k] === kind && (!state.flat || tx.t[k] === state.flat))
    return filterByArea && areaRange ? base.filter((k) => areaMatches(tx.z[k], tx.b[k], areaRange)) : base
  }, [tx, kind, state.flat, filterByArea, areaRange])
  const mixedTypes = !kind && tx != null && new Set(rows.map((k) => tx.t[k]).filter(Boolean)).size > 1
  const tiers = !kind && tx ? floorTiers(tx, rows) : []
  const cls = data?.homes.cls[i] ?? 0
  const areaName = data?.homes.area[i] ?? ''

  const txSpec = useMemo<TableSpec | null>(() => {
    if (!tx || !rows.length) return null
    const hasFlatTypes = !kind && rows.some((k) => Boolean(tx.t[k]))
    const hasSizeBand = rows.some((k) => tx.b[k] > 0)
    const columns: TableColumn[] = [
      { key: 'month', label: 'Month' },
      { key: 'year', label: 'Year', filterable: true },
      ...(kind
        ? [{ key: 'unit', label: 'Unit', filterable: true }]
        : [
            { key: 'floor', label: 'Floor', filterable: true },
            ...(hasFlatTypes ? [{ key: 'flat_type', label: 'Flat type', filterable: true }] : []),
          ]),
      { key: 'size', label: 'Size (sqft)', numeric: true, summary: true, formatSummary: (v) => `${count(v)} sqft` },
      ...(hasSizeBand ? [{ key: 'size_basis', label: 'Size basis', filterable: true }] : []),
      { key: kind ? 'rent' : 'price', label: kind ? 'Rent' : 'Price', numeric: true, summary: true, formatSummary: (v) => `$${count(v)}` },
      { key: 'psf', label: 'PSF', numeric: true, summary: true, formatSummary: (v) => (kind ? `$${v.toFixed(2)}` : `$${count(v)}`) },
    ]
    const source = cls === 0
      ? (kind ? 'HDB Rental Statistics (data.gov.sg)' : 'HDB Resale Flat Prices (data.gov.sg)')
      : (kind ? 'URA Private Residential Rentals' : 'URA Private Residential Transactions')
    const note = hasSizeBand
      ? 'Private rental floor areas are reported by URA in bands. Midpoint estimates are labelled "about"; open-ended bands ("over" / "up to") leave PSF blank so ranges are never misrepresented as exact.'
      : kind && cls === 0
        ? 'HDB rental records do not include floor area, so Size (sqft) and PSF are blank.'
        : 'Individual transaction records for this home. Month exports as YYYY-MM and numeric columns export as raw numbers.'
    return {
      title: kind ? 'Rentals' : 'Sales',
      subtitle: [name, CLASS_NAMES[cls], areaName, state.flat ? `${flatLabel(state.flat)} flats` : '', filterByArea && areaRange ? `units ${areaPhrase(areaRange)}` : ''].filter(Boolean).join(' · '),
      filename: `${name}-${noun}${state.flat ? `-${state.flat}` : ''}`,
      source,
      revision,
      note,
      columns,
      defaultSort: { col: 0, down: true },
      rows: rows.map((k) => {
        const m = tx.m[k], z = tx.z[k], b = tx.b[k], a = tx.a[k]
        const yearNum = Math.floor(m / 12)
        const psfVal = z && b < 2 ? (kind ? Number((a / z).toFixed(2)) : Math.round(a / z)) : null
        const psfText = psfVal != null ? (kind ? `$${psfVal.toFixed(2)}` : `$${count(psfVal)}`) : '–'
        const unit = flatLabel(tx.t[k] || '')
        const floor = tx.f[k].toLowerCase()
        const basis = z == null ? null : (SIZE_BASIS[b] ?? 'exact')
        const cells: string[] = [month(m), String(yearNum)]
        const raw: (string | number | null)[] = [m, yearNum]
        if (kind) {
          cells.push(unit || '–')
          raw.push(unit || null)
        } else {
          cells.push(floor || '–')
          raw.push(floor || null)
          if (hasFlatTypes) {
            cells.push(unit || '–')
            raw.push(unit || null)
          }
        }
        cells.push(sizeBandText(z, b))
        raw.push(z)
        if (hasSizeBand) {
          cells.push(basis ?? '–')
          raw.push(basis)
        }
        cells.push(`$${count(a)}`, psfText)
        raw.push(a, psfVal)
        return {
          id: `${k}`,
          cells,
          raw,
          csv: [isoMonth(m)],
        }
      }),
    }
  }, [tx, rows, kind, name, cls, areaName, state.flat, filterByArea, areaRange, noun, revision])

  return (
    <div className="block">
      <div className="row head table-head">
        <h3>{kind ? 'Rentals' : 'Sales'} {tx && <small>{count(rows.length)}</small>}</h3>
        {txSpec && <TableActions spec={txSpec} />}
      </div>
      {hasArea && tx && (
        <p className="basis">
          {filterByArea
            ? <>Showing units {areaPhrase(areaRange!)} · <button type="button" className="link" onClick={() => setAllSizes(true)}>Show all sizes</button></>
            : <>Showing all unit sizes · <button type="button" className="link" onClick={() => setAllSizes(false)}>Filter to {areaPhrase(areaRange!)}</button></>}
        </p>
      )}
      {failed && <p className="note" role="alert">The {noun} could not be loaded. <button type="button" className="link" onClick={() => { setFailed(false); setTurn(turn + 1) }}>Try again</button></p>}
      {!tx && !failed && <div className="ghost tall" />}
      {tx && !rows.length && <p className="note">{filterByArea ? `No ${noun} matching units ${areaPhrase(areaRange!)}.` : `No ${noun} recorded.`}</p>}
      {tiers.length > 0 && (
        <p className="basis floor-tiers">
          Floor-tier PSF: {tiers.map((t) => `${t.label} $${count(t.psf)} (${t.count})`).join(' · ')}
        </p>
      )}
      {rows.length > 0 && (
        <table className="tx-table">
          <thead>
            <tr>
              <th>Month</th>
              <th>{kind ? 'Unit' : mixedTypes ? 'Floor / Type' : 'Floor'}</th>
              <th>Size (sqft)</th>
              <th>{kind ? 'Rent' : 'Price'}</th>
              <th>PSF</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, limit).map((k) => {
              const z = tx!.z[k], b = tx!.b[k], a = tx!.a[k]
              const psfText = z && b < 2 ? (kind ? `$${(a / z).toFixed(2)}` : `$${count(a / z)}`) : '–'
              const unitOrFloor = kind
                ? flatLabel(tx!.t[k] || '') || '–'
                : mixedTypes
                  ? [tx!.f[k].toLowerCase(), flatLabel(tx!.t[k] || '')].filter(Boolean).join(' · ') || '–'
                  : tx!.f[k].toLowerCase() || '–'
              return (
                <tr key={k}>
                  <td>{month(tx!.m[k])}</td>
                  <td>{unitOrFloor}</td>
                  <td>{sizeBandText(z, b)}</td>
                  <td>${count(a)}</td>
                  <td>{psfText}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
      {rows.length > limit && <button type="button" className="quiet" onClick={() => setLimit(limit + 50)}>Show more {noun}</button>}
    </div>
  )
}

function YieldHistoryBlock({
  history,
  theme,
  homeName,
  subtitle,
  srcLabel,
  revision,
}: {
  history: YieldHistory
  theme: 'light' | 'dark'
  homeName: string
  subtitle: string
  srcLabel: string
  revision: string | null
}) {
  const { rows, areaSqft, areaBasis, areaMismatchPct, mixedHdb } = history
  const W = 296, H = 82, L = 34, R = 8, T = 10, B = 18
  const allIdx = rows.flatMap((r) => [r.saleIndex, r.rentIndex])
  const hi = Math.max(100, ...allIdx), lo = Math.min(100, ...allIdx)
  const pad = ((hi - lo) || 10) * 0.15
  const sx = (k: number) => L + (rows.length <= 1 ? (W - L - R) / 2 : (k / (rows.length - 1)) * (W - L - R))
  const sy = (v: number) => T + (1 - (v - lo + pad) / (hi - lo + 2 * pad)) * (H - T - B)
  const pathOf = (vals: number[]) => vals.map((v, k) => `${k === 0 ? 'M' : 'L'}${sx(k).toFixed(1)},${sy(v).toFixed(1)}`).join('')
  const saleCol = theme === 'dark' ? '#72bfab' : '#2a7084'
  const rentCol = theme === 'dark' ? '#f5a37c' : '#9a3a12'
  const yieldNote = `Base 100 = ${rows[0].year}. ${
    areaSqft != null
      ? `Implied gross yield uses typical ${areaBasis === 'rent' ? 'rented' : 'sold'} size (${area(areaSqft)}); unit sizes sold vs rented in each year may differ.`
      : areaMismatchPct != null
        ? `Implied yield withheld: typical sold and rented sizes differ by about ${areaMismatchPct}%.`
        : mixedHdb
          ? 'Implied yield withheld because this block mixes flat types; choose an HDB flat type filter to compare matching sizes.'
          : 'Implied gross yield withheld because comparable floor area is unavailable (for example, open-ended rental bands).'
  }`
  const historySpec: TableSpec = {
    title: 'Sale vs rent history',
    subtitle: `${subtitle} · ${rows[0].year}–${rows.at(-1)!.year}`,
    filename: `${homeName}-sale-vs-rent-history`,
    source: `${srcLabel} yearly medians`,
    revision,
    note: yieldNote,
    defaultSort: { col: 0, down: false },
    columns: [
      { key: 'year', label: 'Year', numeric: true },
      { key: 'sale_psf', label: 'Sale PSF', numeric: true, summary: true, formatSummary: (v) => formatValue('psf', v) },
      { key: 'sale_idx', label: 'Sale idx', numeric: true },
      { key: 'rent_mo', label: 'Rent / mo', numeric: true, summary: true, formatSummary: (v) => formatValue('rent', v) },
      { key: 'rent_idx', label: 'Rent idx', numeric: true },
      { key: 'implied_yield', label: 'Implied yield (%)', numeric: true, summary: true, formatSummary: (v) => `${v.toFixed(1)}%` },
      { key: 'deals', label: 'Deals' },
      { key: 'sample', label: 'Sample basis', filterable: true },
    ],
    rows: rows.map((r) => {
      const yldPct = r.impliedYield != null ? Number((r.impliedYield * 100).toFixed(2)) : null
      const status = r.thin ? 'Thin (<3 deals)' : 'Adequate (3+ deals)'
      return {
        id: String(r.year),
        cells: [
          `${r.year}${r.thin ? ' · few' : ''}`,
          formatValue('psf', r.salePsf),
          String(Math.round(r.saleIndex)),
          formatValue('rent', r.rentMonthly),
          String(Math.round(r.rentIndex)),
          formatValue('yld', r.impliedYield),
          `${r.saleN} sales, ${r.rentN} rentals`,
          status,
        ],
        raw: [
          r.year,
          Math.round(r.salePsf),
          Number(r.saleIndex.toFixed(1)),
          Math.round(r.rentMonthly),
          Number(r.rentIndex.toFixed(1)),
          yldPct,
          `${r.saleN} sales, ${r.rentN} rentals`,
          status,
        ],
      }
    }),
  }
  return (
    <details className="yield-history">
      <summary>Sale vs rent history ({rows[0].year}–{rows.at(-1)!.year})</summary>
      <div className="yield-legend" aria-hidden="true">
        <span><i style={{ background: saleCol }} />Sale PSF (idx)</span>
        <span><i style={{ background: rentCol }} />Monthly rent (idx)</span>
      </div>
      <svg
        className="yield-spark"
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Indexed sale PSF versus monthly rent from ${rows[0].year} to ${rows.at(-1)!.year}, base 100 in ${rows[0].year}`}
      >
        <line x1={L} x2={W - R} y1={sy(100)} y2={sy(100)} className="gridline" />
        <text x={L - 4} y={sy(100) + 3} textAnchor="end">100</text>
        <path fill="none" stroke={saleCol} strokeWidth="2" strokeLinejoin="round" d={pathOf(rows.map((r) => r.saleIndex))} />
        <path fill="none" stroke={rentCol} strokeWidth="1.8" strokeDasharray="4 3" strokeLinejoin="round" d={pathOf(rows.map((r) => r.rentIndex))} />
        <text x={L} y={H - 3}>{rows[0].year}</text>
        <text x={W - R} y={H - 3} textAnchor="end">{rows.at(-1)!.year}</text>
      </svg>
      <div className="row head table-head">
        <span className="note">Yearly breakdown</span>
        <TableActions spec={historySpec} />
      </div>
      <table className="tx-table">
        <thead>
          <tr>
            <th>Year</th>
            <th>Sale PSF (idx)</th>
            <th>Rent/mo (idx)</th>
            <th>Implied yield</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.year}>
              <td>{r.year}{r.thin ? ' · few' : ''}</td>
              <td>{formatValue('psf', r.salePsf)} ({Math.round(r.saleIndex)})</td>
              <td>{formatValue('rent', r.rentMonthly)} ({Math.round(r.rentIndex)})</td>
              <td>{formatValue('yld', r.impliedYield)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {areaMismatchPct != null && (
        <p className="warn">Implied yield withheld: typical sold and rented sizes differ by about {areaMismatchPct}%.</p>
      )}
      {mixedHdb && (
        <p className="note">Implied yield withheld because this block mixes flat types; choose an HDB flat type filter to compare matching sizes.</p>
      )}
      <p className="note">
        Base 100 = {rows[0].year}.{' '}
        {areaSqft != null
          ? `Implied gross yield uses typical ${areaBasis === 'rent' ? 'rented' : 'sold'} size (${area(areaSqft)}); unit sizes sold vs rented in each year may differ.`
          : areaMismatchPct == null && !mixedHdb
            ? 'Implied gross yield withheld because comparable floor area is unavailable (for example, open-ended rental bands).'
            : 'Indexed sale PSF and monthly rent curves are shown above; unit sizes sold vs rented in each year may differ.'}
      </p>
    </details>
  )
}
export default HomePanel
