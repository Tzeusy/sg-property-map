import { useEffect, useMemo, useRef, useState } from 'react'
import {
  CORE_FACILITY_KINDS,
  FACILITY_META,
  normalizeAmenityKind,
  selectCoreFacilities,
  type CoreFacilityKind,
} from '../core/facilities'
import { count } from '../core/format'
import type { Loader } from '../core/load'
import type { NearbyAmenity, PrimarySchool } from '../core/types'
import { useApp, useShown } from './hooks'
import './panels.css'

const amenitiesCache = new WeakMap<Loader, NearbyAmenity[]>()
const schoolsCache = new WeakMap<Loader, PrimarySchool[]>()

interface Props {
  open: boolean
  active: string[]
  onChange: (next: string[]) => void
  onClose: () => void
}

export default function FacilitiesMenu({ open, active, onChange, onClose }: Props) {
  const app = useApp(), { map } = useShown()
  const loader = app.loader()
  const box = useRef<HTMLDivElement>(null)
  const hasAmenities = Boolean(loader?.has('nearby_amenities'))
  const hasSchools = Boolean(loader?.has('primary_schools'))
  const [prevLoader, setPrevLoader] = useState(loader)
  const [amenities, setAmenities] = useState<NearbyAmenity[] | null>(() => (loader ? amenitiesCache.get(loader) ?? null : null))
  const [schools, setSchools] = useState<PrimarySchool[] | null>(() => (loader ? schoolsCache.get(loader) ?? null : null))
  const [loadingAmenities, setLoadingAmenities] = useState(false)
  const [loadingSchools, setLoadingSchools] = useState(false)
  const [amenitiesError, setAmenitiesError] = useState<string | null>(null)
  const [schoolsError, setSchoolsError] = useState<string | null>(null)
  const [amenitiesTry, setAmenitiesTry] = useState(0)
  const [schoolsTry, setSchoolsTry] = useState(0)

  if (loader !== prevLoader) {
    setPrevLoader(loader)
    setAmenities(loader ? amenitiesCache.get(loader) ?? null : null)
    setSchools(loader ? schoolsCache.get(loader) ?? null : null)
    setAmenitiesError(null)
    setSchoolsError(null)
  }

  useEffect(() => {
    if (!open) return
    box.current?.focus({ preventScroll: true })
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault()
        onClose()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  const wantAmenities = active.some((k) => k !== 'primary_school')
  const wantSchools = active.includes('primary_school')

  useEffect(() => {
    if (!wantAmenities || !hasAmenities || !loader || amenities != null) return
    let live = true
    setLoadingAmenities(true)
    loader.nearbyAmenities().then(
      (res) => {
        const items = res?.items ?? []
        amenitiesCache.set(loader, items)
        if (live) { setAmenities(items); setLoadingAmenities(false); setAmenitiesError(null) }
      },
      () => { if (live) { setLoadingAmenities(false); setAmenitiesError('Nearby facilities could not be loaded.') } },
    )
    return () => { live = false; setLoadingAmenities(false) }
  }, [wantAmenities, hasAmenities, loader, amenities, amenitiesTry])

  useEffect(() => {
    if (!wantSchools || !hasSchools || !loader || schools != null) return
    let live = true
    setLoadingSchools(true)
    loader.primarySchools().then(
      (res) => {
        schoolsCache.set(loader, res.schools)
        if (live) { setSchools(res.schools); setLoadingSchools(false); setSchoolsError(null) }
      },
      () => { if (live) { setLoadingSchools(false); setSchoolsError('Primary schools could not be loaded.') } },
    )
    return () => { live = false; setLoadingSchools(false) }
  }, [wantSchools, hasSchools, loader, schools, schoolsTry])

  const points = useMemo(() => selectCoreFacilities(active, amenities, schools), [active, amenities, schools])
  useEffect(() => {
    app.surface()?.setFacilities(points)
  }, [app, map, points])

  const counts = useMemo(() => {
    const out: Partial<Record<CoreFacilityKind, number>> = {}
    if (amenities) {
      out.supermarket = 0; out.hawker = 0; out.mall = 0; out.park = 0
      for (const a of amenities) {
        const k = normalizeAmenityKind(a.kind)
        if (k) out[k] = (out[k] ?? 0) + 1
      }
    }
    if (schools) out.primary_school = schools.length
    return out
  }, [amenities, schools])

  const toggle = (kind: CoreFacilityKind) => {
    const turningOn = !active.includes(kind)
    if (turningOn) {
      if (kind === 'primary_school' && schoolsError) { setSchoolsError(null); setSchoolsTry((n) => n + 1) }
      if (kind !== 'primary_school' && amenitiesError) { setAmenitiesError(null); setAmenitiesTry((n) => n + 1) }
    } else {
      const next = active.filter((k) => k !== kind)
      if (kind === 'primary_school') setSchoolsError(null)
      else if (!next.some((k) => k !== 'primary_school')) setAmenitiesError(null)
    }
    onChange(turningOn ? [...active, kind] : active.filter((k) => k !== kind))
  }

  const retryAmenities = () => { setAmenitiesError(null); setAmenitiesTry((n) => n + 1) }
  const retrySchools = () => { setSchoolsError(null); setSchoolsTry((n) => n + 1) }

  if (!open) return null

  const loading = loadingAmenities || loadingSchools

  return (
    <div className="fac-menu" role="region" aria-label="Facilities on map" tabIndex={-1} ref={box}>
      <div className="fac-head">
        <h3>Facilities</h3>
        <button type="button" className="quiet" aria-label="Close facilities menu" onClick={onClose}>×</button>
      </div>
      <div className="fac-list">
        {CORE_FACILITY_KINDS.map((kind) => {
          const meta = FACILITY_META[kind]
          const available = kind === 'primary_school' ? hasSchools : hasAmenities
          const n = counts[kind]
          const on = active.includes(kind)
          return (
            <label key={kind} className="check fac-row">
              <input
                type="checkbox"
                checked={on}
                disabled={!available}
                onChange={() => toggle(kind)}
              />
              <i className="fac-dot" style={{ background: meta.colour }} aria-hidden="true" />
              <span>{meta.plural}{n != null ? ` (${count(n)})` : ''}</span>
            </label>
          )
        })}
      </div>
      {loading && <p className="note" role="status">Loading facility locations…</p>}
      {amenitiesError && (
        <p className="warn" role="status">
          {amenitiesError} <button type="button" className="link" onClick={retryAmenities}>Retry facilities</button>
        </p>
      )}
      {schoolsError && (
        <p className="warn" role="status">
          {schoolsError} <button type="button" className="link" onClick={retrySchools}>Retry schools</button>
        </p>
      )}
      {(!hasAmenities || !hasSchools) && (
        <p className="note">
          {!hasAmenities && !hasSchools
            ? 'Facility locations are not included in this data build.'
            : !hasAmenities
              ? 'Supermarket, hawker, mall and park locations are not included in this data build.'
              : 'Primary school locations are not included in this data build.'}
        </p>
      )}
      {active.length > 0 && (
        <div className="fac-foot">
          <span className="note">{count(points.length)} on map</span>
          <button type="button" className="quiet" onClick={() => { setAmenitiesError(null); setSchoolsError(null); onChange([]) }}>Clear all</button>
        </div>
      )}
    </div>
  )
}
