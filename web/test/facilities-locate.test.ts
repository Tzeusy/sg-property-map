import { describe, expect, it } from 'vitest'
import { metres } from '../src/core/evidence'
import {
  AREA_MAX,
  areaFillOpacityAt,
  areaHexZoomFor,
  areaOutlineOpacityAt,
  areasAreInteractive,
  circleBounds,
  circleRing,
  facilityTipText,
  gatherLocateFacilities,
  mergeFacilities,
  normalizeAmenityKind,
  selectCoreFacilities,
} from '../src/core/facilities'
import type { NearbyAmenities, PrimarySchools } from '../src/core/types'
import { index, product } from './helpers'

describe('geodesic 1 km locate circle', () => {
  it('generates a closed 64-segment ring at accurate radius and tightly enclosing bounds', () => {
    const lat = 1.3351, lon = 103.8534, radiusM = 1000
    const ring = circleRing(lat, lon, radiusM)
    expect(ring).toHaveLength(65)
    expect(ring[0]).toEqual(ring[64])

    const distances = ring.slice(0, 64).map(([x, y]) => metres(lat, lon, y, x))
    for (const d of distances) {
      expect(d).toBeGreaterThan(990)
      expect(d).toBeLessThan(1010)
    }

    const [[w, s], [e, n]] = circleBounds(lat, lon, radiusM)
    expect(w).toBeLessThan(lon)
    expect(e).toBeGreaterThan(lon)
    expect(s).toBeLessThan(lat)
    expect(n).toBeGreaterThan(lat)
    for (const [x, y] of ring) {
      expect(x).toBeGreaterThanOrEqual(w - 1e-6)
      expect(x).toBeLessThanOrEqual(e + 1e-6)
      expect(y).toBeGreaterThanOrEqual(s - 1e-6)
      expect(y).toBeLessThanOrEqual(n + 1e-6)
    }
  })
})

describe('facility gathering, normalization, deduplication and tooltips', () => {
  it('normalizes known amenity kinds and rejects unknown kinds', () => {
    expect(normalizeAmenityKind('supermarket')).toBe('supermarket')
    expect(normalizeAmenityKind('hawker')).toBe('hawker')
    expect(normalizeAmenityKind('hawker_centre')).toBe('hawker')
    expect(normalizeAmenityKind('mall')).toBe('mall')
    expect(normalizeAmenityKind('shopping_mall')).toBe('mall')
    expect(normalizeAmenityKind('PARK')).toBe('park')
    expect(normalizeAmenityKind('clinic')).toBeNull()
  })

  it('gathers, deduplicates, formats and sorts all 6 facility classes within 1 km', () => {
    const lat0 = 1.350, lon0 = 103.850
    const items = gatherLocateFacilities(lat0, lon0, 1000, {
      stations: [
        { name: 'Bishan', lat: 1.351, lon: 103.8485, codes: ['NS17', 'CC15'], lines: ['NSL', 'CCL'] },
        { name: 'Far Station', lat: 1.370, lon: 103.850, codes: ['NS18'], lines: ['NSL'] },
        { name: 'Plain Stop', lat: 1.352, lon: 103.850, codes: [], lines: [] },
      ],
      schools: [
        { name: 'Near Primary', lat: 1.353, lon: 103.850 },
        { name: 'Far Primary', lat: 1.365, lon: 103.850 },
      ],
      amenities: [
        { name: 'FairPrice', kind: 'supermarket', lat: 1.3505, lon: 103.8505 },
        { name: 'FairPrice', kind: 'supermarket', lat: 1.3505, lon: 103.8505 }, // duplicate
        { name: 'Corner Hawker', kind: 'hawker_centre', lat: 1.3515, lon: 103.850 },
        { name: 'Junction 8', kind: 'shopping_mall', lat: 1.3508, lon: 103.8495 },
        { name: 'Bishan Park', kind: 'park', lat: 1.354, lon: 103.850 },
        { name: 'Unknown Clinic', kind: 'clinic', lat: 1.3501, lon: 103.8501 },
        { name: 'Bad Coord', kind: 'park', lat: Number.NaN, lon: 103.850 },
        { name: 'Far Park', kind: 'park', lat: 1.362, lon: 103.850 },
      ],
    })

    expect(items.map((x) => x.kind)).toEqual([
      'supermarket',
      'mall',
      'hawker',
      'station',
      'station',
      'primary_school',
      'park',
    ])
    expect(items[0]).toMatchObject({ kind: 'supermarket', name: 'FairPrice', detail: '80 m' })
    expect(items.find((x) => x.name === 'Bishan (NS17/CC15)')).toMatchObject({ kind: 'station' })
    expect(items.find((x) => x.name === 'Plain Stop')).toMatchObject({ kind: 'station' })
    expect(items.every((x) => typeof x.detail === 'string' && /\d/.test(x.detail))).toBe(true)
  })

  it('gathers real synthetic city facilities across classes around 110 Sample Lor 1', () => {
    const i = index.homes.id.indexOf('110-sample-lor-1')
    expect(i).toBeGreaterThanOrEqual(0)
    const am = product<NearbyAmenities>('nearby_amenities')
    const sc = product<PrimarySchools>('primary_schools')
    const found = gatherLocateFacilities(index.homes.lat[i], index.homes.lon[i], 1000, {
      stations: index.stations,
      schools: sc.schools,
      amenities: am.items,
    })
    expect(found).toHaveLength(6)
    expect(new Set(found.map((f) => f.kind))).toEqual(new Set(['station', 'primary_school', 'hawker', 'mall', 'supermarket']))
  })

  it('filters core toolbar categories, merges locate over global without duplicates, and formats tooltips', () => {
    const globalItems = selectCoreFacilities(
      ['supermarket', 'primary_school'],
      [
        { name: 'FairPrice', kind: 'supermarket', lat: 1.3505, lon: 103.8505 },
        { name: 'Other Park', kind: 'park', lat: 1.351, lon: 103.851 },
      ],
      [{ name: 'Catholic High', lat: 1.354, lon: 103.844 }],
    )
    expect(globalItems).toHaveLength(2)
    expect(selectCoreFacilities([], [{ name: 'FairPrice', kind: 'supermarket', lat: 1.35, lon: 103.85 }], null)).toEqual([])

    const locateItems = [
      { kind: 'supermarket' as const, name: 'FairPrice', lat: 1.3505, lon: 103.8505, detail: '230 m' },
      { kind: 'station' as const, name: 'Bishan (NS17)', lat: 1.351, lon: 103.848, detail: '340 m' },
    ]
    const merged = mergeFacilities(globalItems, locateItems)
    expect(merged).toHaveLength(3)
    // Global-only item stays first, locate items replace duplicate (keeping detail) and sit on top.
    expect(merged[0]).toMatchObject({ kind: 'primary_school', name: 'Catholic High' })
    expect(merged[1]).toMatchObject({ kind: 'supermarket', name: 'FairPrice', detail: '230 m' })
    expect(merged[2]).toMatchObject({ kind: 'station', name: 'Bishan (NS17)', detail: '340 m' })

    expect(facilityTipText('supermarket', 'FairPrice')).toBe('Supermarket · FairPrice')
    expect(facilityTipText('supermarket', 'FairPrice', '230 m')).toBe('Supermarket · FairPrice · 230 m')
  })
})

describe('very faint deep-zoom hex heatmap behaviour', () => {
  it('keeps areas interactive only below AREA_MAX when every is false', () => {
    expect(areasAreInteractive(11.0, false)).toBe(true)
    expect(areasAreInteractive(AREA_MAX - 0.01, false)).toBe(true)
    expect(areasAreInteractive(AREA_MAX, false)).toBe(false)
    expect(areasAreInteractive(13.5, false)).toBe(false)
    expect(areasAreInteractive(16.0, false)).toBe(false)
    expect(areasAreInteractive(10.5, true)).toBe(false)
    expect(areasAreInteractive(11.8, true)).toBe(false)
  })

  it('locks deep-zoom and every-mode hex grid to z=12 so zooming 12->18 never rebuilds hexes', () => {
    expect(areaHexZoomFor(10.2, false)).toBe(10)
    expect(areaHexZoomFor(11.4, false)).toBe(11)
    expect(areaHexZoomFor(11.9, false)).toBe(12)
    expect(areaHexZoomFor(12.2, false)).toBe(12)
    expect(areaHexZoomFor(14.5, false)).toBe(12)
    expect(areaHexZoomFor(18.0, false)).toBe(12)
    expect(areaHexZoomFor(10.0, true)).toBe(12)
    expect(areaHexZoomFor(11.0, true)).toBe(12)
  })

  it('fades fill and outline opacity smoothly into a faint backdrop at deep zoom and every mode', () => {
    expect(areaFillOpacityAt(11.5, false, false)).toBeCloseTo(0.86, 5)
    expect(areaFillOpacityAt(11.5, false, true)).toBeCloseTo(0.45, 5)
    expect(areaFillOpacityAt(12.3, false, false)).toBeCloseTo(0.52, 5)
    expect(areaFillOpacityAt(12.6, false, false)).toBeCloseTo(0.18, 5)
    expect(areaFillOpacityAt(12.6, false, true)).toBeCloseTo(0.10, 5)
    expect(areaFillOpacityAt(14.5, false, false)).toBeCloseTo(0.18, 5)
    expect(areaFillOpacityAt(15.25, false, false)).toBeCloseTo(0.145, 5)
    expect(areaFillOpacityAt(16.0, false, false)).toBeCloseTo(0.11, 5)
    expect(areaFillOpacityAt(16.0, false, true)).toBeCloseTo(0.06, 5)
    expect(areaFillOpacityAt(18.0, false, false)).toBeCloseTo(0.11, 5)

    // Island zoom with `Show every home` uses faint opacity instead of hiding the layer.
    expect(areaFillOpacityAt(11.0, true, false)).toBeCloseTo(0.18, 5)
    expect(areaFillOpacityAt(11.0, true, true)).toBeCloseTo(0.10, 5)
    expect(areaFillOpacityAt(16.5, true, false)).toBeCloseTo(0.11, 5)

    expect(areaOutlineOpacityAt(11.5)).toBe(0)
    expect(areaOutlineOpacityAt(12.0)).toBe(0)
    expect(areaOutlineOpacityAt(12.4)).toBeCloseTo(0.14, 5)
    expect(areaOutlineOpacityAt(16.0)).toBeCloseTo(0.07, 5)
    expect(areaOutlineOpacityAt(18.0)).toBeCloseTo(0.07, 5)
  })
})
