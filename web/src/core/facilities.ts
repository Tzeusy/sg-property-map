import type { FacilityKind, FacilityPoint } from './app'
import { metres } from './evidence'
import { distance } from './format'
import type { NearbyAmenity, PrimarySchool, Station } from './types'

export type CoreFacilityKind = 'supermarket' | 'hawker' | 'mall' | 'park' | 'primary_school'

export const CORE_FACILITY_KINDS: readonly CoreFacilityKind[] = [
  'supermarket',
  'hawker',
  'mall',
  'park',
  'primary_school',
]

export const ALL_FACILITY_KINDS: readonly FacilityKind[] = [
  ...CORE_FACILITY_KINDS,
  'station',
]

export const FACILITY_META: Record<FacilityKind, { label: string; plural: string; colour: string }> = {
  supermarket: { label: 'Supermarket', plural: 'Supermarkets', colour: '#0f8a5f' },
  hawker: { label: 'Hawker centre', plural: 'Hawker centres', colour: '#c75b12' },
  mall: { label: 'Shopping mall', plural: 'Shopping malls', colour: '#6d4aff' },
  park: { label: 'Park', plural: 'Parks', colour: '#2d7d32' },
  primary_school: { label: 'Primary school', plural: 'Primary schools', colour: '#1d63b8' },
  station: { label: 'Station', plural: 'Stations', colour: '#335c67' },
}

const KIND_ORDER: Record<FacilityKind, number> = {
  station: 0,
  primary_school: 1,
  supermarket: 2,
  hawker: 3,
  mall: 4,
  park: 5,
}

const AMENITY_ALIAS: Record<string, Exclude<CoreFacilityKind, 'primary_school'>> = {
  supermarket: 'supermarket',
  hawker: 'hawker',
  hawker_centre: 'hawker',
  mall: 'mall',
  shopping_mall: 'mall',
  park: 'park',
}

export function normalizeAmenityKind(raw: string): Exclude<CoreFacilityKind, 'primary_school'> | null {
  return AMENITY_ALIAS[raw.trim().toLowerCase()] ?? null
}

/** Formats the hover tooltip headline for any map facility icon. */
export function facilityTipText(kind: FacilityKind, name: string, detail?: string): string {
  const label = FACILITY_META[kind]?.label ?? kind
  return detail ? `${label} · ${name} · ${detail}` : `${label} · ${name}`
}

/** Builds global map facility points for the checked Core Everyday Facility categories. */
export function selectCoreFacilities(
  active: readonly string[],
  amenities: readonly NearbyAmenity[] | null,
  schools: readonly PrimarySchool[] | null,
): FacilityPoint[] {
  if (!active.length) return []
  const want = new Set(active)
  const out: FacilityPoint[] = []
  if (amenities) {
    for (const a of amenities) {
      if (!Number.isFinite(a.lat) || !Number.isFinite(a.lon)) continue
      const kind = normalizeAmenityKind(a.kind)
      if (kind && want.has(kind)) out.push({ kind, name: a.name, lat: a.lat, lon: a.lon })
    }
  }
  if (schools && want.has('primary_school')) {
    for (const s of schools) {
      if (!Number.isFinite(s.lat) || !Number.isFinite(s.lon)) continue
      out.push({ kind: 'primary_school', name: s.name, lat: s.lat, lon: s.lon })
    }
  }
  return out
}

const pointKey = (f: Pick<FacilityPoint, 'kind' | 'name' | 'lat' | 'lon'>) =>
  `${f.kind}|${f.name.trim().toLowerCase()}|${f.lat.toFixed(4)},${f.lon.toFixed(4)}`

/**
 * Gathers every facility across all 6 classes within `radiusM` straight-line metres of `[lat, lon]`,
 * deduplicated and sorted by ascending straight-line distance.
 */
export function gatherLocateFacilities(
  lat: number,
  lon: number,
  radiusM: number,
  sources: {
    stations?: readonly Station[] | null
    schools?: readonly PrimarySchool[] | null
    amenities?: readonly NearbyAmenity[] | null
  },
): FacilityPoint[] {
  if (!Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(radiusM) || radiusM <= 0) return []
  const best = new Map<string, { item: FacilityPoint; m: number }>()
  const consider = (kind: FacilityKind, name: string, y: number, x: number) => {
    if (!name || !Number.isFinite(y) || !Number.isFinite(x)) return
    const m = metres(lat, lon, y, x)
    if (!Number.isFinite(m) || m > radiusM) return
    const item: FacilityPoint = { kind, name, lat: y, lon: x, detail: distance(m) }
    const key = pointKey(item)
    const prev = best.get(key)
    if (!prev || m < prev.m) best.set(key, { item, m })
  }
  for (const st of sources.stations ?? []) {
    const label = st.codes.length ? `${st.name} (${st.codes.join('/')})` : st.name
    consider('station', label, st.lat, st.lon)
  }
  for (const sc of sources.schools ?? []) {
    consider('primary_school', sc.name, sc.lat, sc.lon)
  }
  for (const am of sources.amenities ?? []) {
    const kind = normalizeAmenityKind(am.kind)
    if (kind) consider(kind, am.name, am.lat, am.lon)
  }
  return [...best.values()]
    .sort((a, b) => a.m - b.m || KIND_ORDER[a.item.kind] - KIND_ORDER[b.item.kind] || (a.item.name < b.item.name ? -1 : a.item.name > b.item.name ? 1 : 0))
    .map((x) => x.item)
}

/**
 * Merges global toolbar facilities and 1 km locate facilities without duplicates.
 * Locate items take precedence (preserving their `detail` distance) and appear last so they render on top.
 */
export function mergeFacilities(
  globalItems: readonly FacilityPoint[],
  locateItems: readonly FacilityPoint[],
): FacilityPoint[] {
  const seen = new Map<string, FacilityPoint>()
  for (const item of globalItems) {
    if (!Number.isFinite(item.lat) || !Number.isFinite(item.lon)) continue
    const key = pointKey(item)
    if (!seen.has(key)) seen.set(key, item)
  }
  const top: FacilityPoint[] = []
  const topSeen = new Set<string>()
  for (const item of locateItems) {
    if (!Number.isFinite(item.lat) || !Number.isFinite(item.lon)) continue
    const key = pointKey(item)
    seen.delete(key)
    if (!topSeen.has(key)) {
      topSeen.add(key)
      top.push(item)
    }
  }
  return [...seen.values(), ...top]
}

const EARTH_R = 6_371_008.8
const RAD = Math.PI / 180
const DEG = 180 / Math.PI

/** Generates a closed geodesic ring (`steps + 1` `[lon, lat]` coordinates) of radius `radiusM` metres. */
export function circleRing(lat: number, lon: number, radiusM: number, steps = 64): [number, number][] {
  const n = Math.max(8, Math.round(steps))
  const lat1 = lat * RAD
  const lon1 = lon * RAD
  const ang = radiusM / EARTH_R
  const sinLat1 = Math.sin(lat1), cosLat1 = Math.cos(lat1)
  const sinAng = Math.sin(ang), cosAng = Math.cos(ang)
  const ring: [number, number][] = []
  for (let k = 0; k < n; k++) {
    const brng = (2 * Math.PI * k) / n
    const lat2 = Math.asin(sinLat1 * cosAng + cosLat1 * sinAng * Math.cos(brng))
    const lon2 = lon1 + Math.atan2(Math.sin(brng) * sinAng * cosLat1, cosAng - sinLat1 * Math.sin(lat2))
    ring.push([lon2 * DEG, lat2 * DEG])
  }
  ring.push(ring[0])
  return ring
}

/** Returns `[[west, south], [east, north]]` bounding box for a circle of `radiusM` metres. */
export function circleBounds(lat: number, lon: number, radiusM: number): [[number, number], [number, number]] {
  const dLat = (radiusM / EARTH_R) * DEG
  const dLon = dLat / Math.max(0.01, Math.cos(lat * RAD))
  return [[lon - dLon, lat - dLat], [lon + dLon, lat + dLat]]
}

/** Zoom threshold above which macro hexes transition to individual homes and become non-interactive. */
export const AREA_MAX = 12.2

/** Hex cells are interactive only in macro hex mode (`z < AREA_MAX && !every`). */
export function areasAreInteractive(zoom: number, every: boolean): boolean {
  return zoom < AREA_MAX && !every
}

/** Hex grid zoom level to populate: matches zoom below `AREA_MAX` (when `!every`), fixed `z = 12` otherwise. */
export function areaHexZoomFor(zoom: number, every: boolean): number {
  return zoom < AREA_MAX && !every ? Math.max(9, Math.min(12, Math.round(zoom))) : 12
}

const lerp = (a: number, b: number, t: number) => a + (b - a) * Math.max(0, Math.min(1, t))

/** Evaluates the exact `areas` fill opacity curve at `(zoom, every, thin)`. */
export function areaFillOpacityAt(zoom: number, every: boolean, thin: boolean): number {
  const hi = thin ? 0.45 : 0.86
  const mid = thin ? 0.10 : 0.18
  const lo = thin ? 0.06 : 0.11
  if (every) {
    if (zoom <= 14.5) return mid
    if (zoom >= 16.0) return lo
    return lerp(mid, lo, (zoom - 14.5) / (16.0 - 14.5))
  }
  if (zoom <= 12.0) return hi
  if (zoom < 12.6) return lerp(hi, mid, (zoom - 12.0) / (12.6 - 12.0))
  if (zoom <= 14.5) return mid
  if (zoom < 16.0) return lerp(mid, lo, (zoom - 14.5) / (16.0 - 14.5))
  return lo
}

/** Evaluates the `areas-outline` line opacity curve (`minzoom: 12`, fading `0.14` at `z=12.4` -> `0.07` at `z=16`). */
export function areaOutlineOpacityAt(zoom: number): number {
  if (zoom < 12.0) return 0
  if (zoom <= 12.4) return lerp(0, 0.14, (zoom - 12.0) / (12.4 - 12.0))
  if (zoom >= 16.0) return 0.07
  return lerp(0.14, 0.07, (zoom - 12.4) / (16.0 - 12.4))
}
