import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { decode, encode } from '../src/core/address'
import { contextChange } from '../src/core/app'
import { closestAmenities } from '../src/core/enrichment'
import { evaluate, isThin, needsSample, psfPerLeaseYear, summarise, summariseArea } from '../src/core/evidence'
import { formatValue } from '../src/core/format'
import { measureDataset } from '../src/core/measures'
import { parseAmount, showAmount } from '../src/ui/numbers'
// @ts-expect-error plain JavaScript tool library
import { formatPsfPerLeaseYr, isSafeDeepLink, openHomesData, psfPerLeaseYear as cliPsfPerLeaseYear } from '../tools/lib/home-data.mjs'
// @ts-expect-error plain JavaScript tool
import { compareHomes, homeDossier, runQuery, screenHomes, summarizeAreas } from '../tools/query.mjs'
import { at, city, index, small, state } from './helpers'

const CITY_DIR = join(import.meta.dirname, '../.out/city')

describe('psf_yr (Price per sq ft per remaining lease year), REQ-property-map-explorer-003 REQ-property-map-explorer-004', () => {
  it('computes exact PSF / remaining lease year and excludes freehold, 999-yr, unknown, expired, and missing PSF', () => {
    expect(psfPerLeaseYear(1600, 2106, 2026)).toBeCloseTo(20, 8)
    expect(psfPerLeaseYear(1600, 2027, 2026)).toBeCloseTo(1600, 8)
    expect(psfPerLeaseYear(1600, 0, 2026)).toBeNull()
    expect(psfPerLeaseYear(1600, 9999, 2026)).toBeNull()
    expect(psfPerLeaseYear(1600, 10000, 2026)).toBeNull()
    expect(psfPerLeaseYear(1600, null, 2026)).toBeNull()
    expect(psfPerLeaseYear(1600, 2026, 2026)).toBeNull()
    expect(psfPerLeaseYear(1600, 2020, 2026)).toBeNull()
    expect(psfPerLeaseYear(null, 2106, 2026)).toBeNull()

    const d = small(7, {
      psf: [1600, 1200, 2000, 1800, 1500, 1400, null],
      lease_end: [2106, 2086, 0, 9999, null, 2026, 2106],
      sale_n: [5, 2, 8, 8, 8, 8, 5],
    })
    const r = evaluate(d, state({ measure: 'psf_yr' }))
    expect(r.values).toEqual([20, 20, null, null, null, null, null])
    expect([...r.shown]).toEqual([1, 1, 0, 0, 0, 0, 0])
    expect([...r.blank]).toEqual([0, 0, 1, 1, 1, 1, 1])
    expect(needsSample('psf_yr')).toBe(true)
    expect(isThin(r, 0)).toBe(false)
    expect(isThin(r, 1)).toBe(true)
    expect(summarise(d, r, null).ranked).toEqual([0, 1])
    expect(evaluate(d, state({ measure: 'psf_yr', year: 2024 })).yearIndex).toBeNull()
  })

  it('respects HDB flat-type filter and ranks lowest PSF/lease yr first', () => {
    const t = city.flats!.by_type['4 ROOM']
    const r = evaluate(city, state({ measure: 'psf_yr', flat: '4 ROOM' }))
    const members = new Set(t.homes)
    index.homes.id.forEach((_, i) => {
      if (!members.has(i) || index.homes.cls[i] !== 0) {
        expect(r.shown[i]).toBe(0)
        expect(r.values[i]).toBeNull()
      }
    })
    t.homes.forEach((homeIdx, k) => {
      const expected = psfPerLeaseYear(t.psf[k], index.homes.lease_end[homeIdx], city.asOfYear)
      if (expected == null) expect(r.values[homeIdx]).toBeNull()
      else expect(r.values[homeIdx]).toBeCloseTo(expected, 8)
    })

    const d = small(3, { psf: [1800, 1200, 1000], lease_end: [2086, 2106, 2076], sale_n: [5, 5, 5] })
    // Values: 1800/60=30, 1200/80=15, 1000/50=20 => lowest first: 1, 2, 0
    expect(summarise(d, evaluate(d, state({ measure: 'psf_yr' })), null).ranked).toEqual([1, 2, 0])
    expect(summarise(d, evaluate(d, state({ measure: 'psf_yr', reverse: true })), null).ranked).toEqual([0, 2, 1])
  })

  it('formats values, parses decimal/currency ranges, round-trips URLs, and cleans up on context switch', () => {
    expect(formatValue('psf_yr', 28.5)).toBe('$28.5')
    expect(formatValue('psf_yr', 14.23)).toBe('$14.2')
    expect(formatValue('psf_yr', 99.94)).toBe('$99.9')
    expect(formatValue('psf_yr', 99.96)).toBe('$100')
    expect(formatValue('psf_yr', 112.4)).toBe('$112')
    expect(formatValue('psf_yr', 1250)).toBe('$1,250')
    expect(formatValue('psf_yr', null)).toBe('–')
    expect(formatValue('psf_yr', Infinity)).toBe('–')
    expect(formatPsfPerLeaseYr(99.94)).toBe('$99.9/yr')
    expect(formatPsfPerLeaseYr(99.96)).toBe('$100/yr')
    expect(formatPsfPerLeaseYr(Infinity)).toBe('–')
    expect(formatPsfPerLeaseYr(Number.NaN)).toBe('–')

    expect(parseAmount('15', 'psf_yr')).toBe(15)
    expect(parseAmount('25.5', 'psf_yr')).toBe(25.5)
    expect(parseAmount('$30', 'psf_yr')).toBe(30)
    expect(parseAmount('$25.5', 'psf_yr')).toBe(25.5)
    expect(parseAmount('15%', 'psf_yr')).toBeUndefined()
    expect(parseAmount('15 km', 'psf_yr')).toBeUndefined()
    expect(showAmount(25.5, 'psf_yr')).toBe('25.5')
    expect(showAmount(30, 'psf_yr')).toBe('30')
    expect(parseAmount(showAmount(25.5, 'psf_yr'), 'psf_yr')).toBeCloseTo(25.5, 6)

    const s = state({ ctx: 'sale', measure: 'psf_yr', ranges: { psf_yr: [10, 30] }, spans: { psf_yr: [12, 35] } })
    const q = encode(s)
    expect(q).toContain('by=psf_yr')
    expect(q).toContain('psf_yr=10~30')
    expect(decode(q)).toEqual(s)
    expect(decode('?for=rent&by=psf_yr').measure).toBe('rent')

    expect(contextChange(state({ measure: 'psf_yr', ranges: { psf_yr: [10, 30], station: [null, 500] } }), 'rent', {})).toEqual({
      measure: 'rent',
      ranges: { station: [null, 500] },
      reverse: false,
    })
  })

  it('computes area median psfPerLeaseYr across finite leasehold homes and maps measureDataset cleanly', () => {
    const d = small(5, {
      area: ['D12', 'D12', 'D12', 'D12', 'D12'],
      psf: [1600, 1800, 2200, 1500, 2000],
      lease_end: [2106, 2086, 0, 9999, 2106], // 20, 30, freehold, 999-yr, 25 (failed loc)
      loc: [0, 0, 0, 0, 2],
    })
    const sum = summariseArea(d, 'D12', state())
    expect(sum.psfPerLeaseYrN).toBe(2)
    expect(sum.psfPerLeaseYr).toBeCloseTo(25, 8)

    expect(measureDataset('psf_yr', 'sale', [1], null)).toBe('ura_sales')
    expect(measureDataset('psf_yr', 'sale', [0], null)).toBe('hdb_resale')
    expect(measureDataset('psf_yr', 'sale', [], '4 ROOM')).toBe('hdb_resale')
    expect(measureDataset('psf_yr', 'sale', [], null)).toBe('hdb_resale')
  })

  it('returns exact lat and lon for every closest nearby amenity', () => {
    const found = closestAmenities([
      { name: 'Near Hawker', kind: 'hawker', lat: 1.352, lon: 103.851 },
      { name: 'Junction Mall', kind: 'mall', lat: 1.351, lon: 103.852 },
      { name: 'Alpha Mart', kind: 'supermarket', lat: 1.350, lon: 103.853 },
      { name: 'Central Park', kind: 'park', lat: 1.353, lon: 103.849 },
    ], 1.350, 103.850, 2000)

    expect(found).toHaveLength(4)
    expect(found.map((a) => [a.kind, a.name, a.lat, a.lon])).toEqual([
      ['hawker', 'Near Hawker', 1.352, 103.851],
      ['mall', 'Junction Mall', 1.351, 103.852],
      ['supermarket', 'Alpha Mart', 1.350, 103.853],
      ['park', 'Central Park', 1.353, 103.849],
    ])
  })

  it('supports psf_yr across query.mjs screen, home, compare and areas', () => {
    const ds = openHomesData(CITY_DIR)
    const cedarIdx = at('cedar-heights')
    const expectedCedar = cliPsfPerLeaseYear(index.homes.psf[cedarIdx], index.homes.lease_end[cedarIdx], city.asOfYear)
    expect(expectedCedar).toBeCloseTo(1830 / 71, 6)

    const screened = screenHomes(ds, { sort: 'psf_yr', limit: 100 })
    expect(screened.rows.length).toBeGreaterThan(10)
    expect(screened.rows.every((r: { psf_per_lease_yr: number | null; lease_end: number | null }) =>
      r.psf_per_lease_yr != null && r.lease_end != null && r.lease_end > 0 && r.lease_end < 9999)).toBe(true)
    expect(screened.rows.some((r: { id: string }) => r.id === 'sample-garden-estate' || r.id === 'long-lease-lodge')).toBe(false)
    expect(screened.deep_link).toContain('by=psf_yr')
    expect(isSafeDeepLink(screened.deep_link)).toBe(true)
    expect(encode(decode(screened.deep_link))).toBe(screened.deep_link)

    // Adequate rows are sorted ascending by psf_per_lease_yr before thin rows.
    const adequate = screened.rows.filter((r: { thin: boolean }) => !r.thin)
    for (let k = 1; k < adequate.length; k++) {
      expect(adequate[k].psf_per_lease_yr).toBeGreaterThanOrEqual(adequate[k - 1].psf_per_lease_yr)
    }

    const cedar = homeDossier(ds, 'cedar-heights')
    expect(cedar.home.sale.psf_per_lease_yr).toBeCloseTo(Math.round((1830 / 71) * 100) / 100, 2)
    const fh = homeDossier(ds, 'sample-garden-estate')
    expect(fh.home.sale.psf_per_lease_yr).toBeNull()

    const cmp = compareHomes(ds, ['cedar-heights', 'sample-garden-estate'])
    expect(cmp.homes[0].psf_per_lease_yr).toBeCloseTo(Math.round((1830 / 71) * 100) / 100, 2)
    expect(cmp.homes[1].psf_per_lease_yr).toBeNull()

    const ar = summarizeAreas(ds, [], { all: true, sort: 'psf_yr', limit: 10 })
    expect(ar.rows.length).toBeGreaterThan(0)
    expect(ar.rows.every((r: { median_psf_per_lease_yr: number | null }) => r.median_psf_per_lease_yr != null)).toBe(true)

    const cli = runQuery(['screen', '--data', CITY_DIR, '--sort', 'psf_yr', '--limit', '5', '--format', 'table'])
    expect(cli.exitCode).toBe(0)
    expect(cli.output).toContain('PSF/yr')
    expect(cli.output).toContain('by=psf_yr')
  })
})
