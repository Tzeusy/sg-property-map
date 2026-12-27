import { gzipSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'
import { evaluate, figures, findComps, isThin, isUnitSliced, summarise, summariseArea, type Data } from '../src/core/evidence'
import { openData, VERSIONS } from '../src/core/load'
import { buildResearchBrief } from '../src/core/shortlist'
import { areaMatches, sliceFigures } from '../src/core/unitSlice'
import type { HomeIndex, UnitTransactions } from '../src/core/types'
import { at, city, index, manifest, product, small, state } from './helpers'

interface RawUnitTx { w: 0 | 1; z: number; b: 0 | 1 | 2 | 3; a: number; t?: string }

function makeUnits(perHome: RawUnitTx[][]): UnitTransactions {
  const types = ['', ...[...new Set(perHome.flatMap((rows) => rows.map((r) => r.t ?? '')).filter(Boolean))].sort()]
  const typeIdx = new Map(types.map((t, k) => [t, k]))
  const off: number[] = [0], w: number[] = [], z: number[] = [], b: number[] = [], a: number[] = [], ti: number[] = []
  for (const rows of perHome) {
    for (const r of rows) {
      w.push(r.w)
      z.push(r.z)
      b.push(r.b)
      a.push(r.a)
      ti.push(typeIdx.get(r.t ?? '') ?? 0)
    }
    off.push(a.length)
  }
  return { version: 1, homes: perHome.length, types, off, w, z, b, a, ti }
}

describe('post-filter unit-slice medians, REQ-property-map-explorer-005 REQ-property-map-explorer-007', () => {
  it('keeps V-on-Shenton-like mixed condo visible under rent <= 5000 + area <= 750 using 1-bed medians', () => {
    // Home 0: V on Shenton pattern: 51 1-bed ($4,350 / 700 sqft), 94 2-bed ($6,000 / 1,023 sqft), 44 3-bed ($8,550 / 1,561 sqft).
    // Whole-building median is $6,000 / 1,023 sqft (filtered out without unit slicing!).
    // Home 1: Luxury-only condo with only 3-bedders ($8,000 / 1,500 sqft).
    const base = small(2, {
      cls: [1, 1],
      area: ['D01', 'D01'],
      rent: [6000, 8000],
      rent_psf: [5.87, 5.33],
      rent_area: [1023, 1500],
      rent_n: [189, 12],
      rent_w: [12, 12],
      station_m: [250, 200],
    })
    const rentUnits = makeUnits([
      [
        ...Array.from({ length: 51 }, () => ({ w: 1 as const, z: 700, b: 1 as const, a: 4350 })),
        ...Array.from({ length: 94 }, () => ({ w: 1 as const, z: 1023, b: 1 as const, a: 6000 })),
        ...Array.from({ length: 44 }, () => ({ w: 1 as const, z: 1561, b: 1 as const, a: 8550 })),
      ],
      Array.from({ length: 12 }, () => ({ w: 1 as const, z: 1500, b: 1 as const, a: 8000 })),
    ])
    const d: Data = { ...base, unitSlice: { rent: rentUnits, slice: sliceFigures } }

    // Without unit slicing (legacy building median): both condos are excluded!
    const legacy = evaluate(base, state({ ctx: 'rent', measure: 'rent', ranges: { rent: [null, 5000], area: [null, 750] } }))
    expect([...legacy.shown]).toEqual([0, 0])

    // With unit slicing: Home 0 passes with exact 1-bed medians ($4,350, $6.21/sqft, 700 sqft, n=51, w=12)!
    const slicedState = state({ ctx: 'rent', measure: 'rent', ranges: { rent: [null, 5000], area: [null, 750] } })
    const res = evaluate(d, slicedState)
    expect([...res.shown]).toEqual([1, 0])
    expect(res.values[0]).toBe(4350)
    expect(res.samples[0]).toBe(51)
    expect(isThin(res, 0)).toBe(false)

    const f = figures(d, null, 'rent', [null, 750])
    expect(f.rent[0]).toBe(4350)
    expect(f.rent_psf[0]).toBe(6.21) // Math.floor((4350/700)*100 + 0.5)/100
    expect(f.rent_area[0]).toBe(700)
    expect(f.rent_n[0]).toBe(51)
    expect(f.rent_w[0]).toBe(12)
    expect(f.rent[1]).toBeNull()
    expect(f.rent_n[1]).toBe(0)
    expect(isUnitSliced(d, 'rent', [null, 750])).toBe(true)
    // Repeated call returns memoized Figures instance.
    expect(figures(d, null, 'rent', [null, 750])).toBe(f)

    // by=rpsf also evaluates on post-filter 1-bedder rent_psf!
    const rpsfRes = evaluate(d, state({ ctx: 'rent', measure: 'rpsf', ranges: { rpsf: [6.0, 6.5], area: [null, 750] } }))
    expect([...rpsfRes.shown]).toEqual([1, 0])
    expect(rpsfRes.values[0]).toBe(6.21)

    // Non-price measure (station) still excludes Home 1 (no <=750 sqft units) while keeping Home 0.
    const stRes = evaluate(d, state({ ctx: 'rent', measure: 'station', ranges: { rent: [null, 5000], area: [null, 750] } }))
    expect([...stRes.shown]).toEqual([1, 0])
    expect(stRes.values[0]).toBe(250)

    // Histogram scale rescales to post-filter unit medians, and stays anchored when rent filter changes.
    const unslicedScale = evaluate(d, state({ ctx: 'rent', measure: 'rent' })).scale
    const slicedNoRentCut = evaluate(d, state({ ctx: 'rent', measure: 'rent', ranges: { area: [null, 750] } })).scale
    expect(slicedNoRentCut.hi).toBeLessThan(unslicedScale.hi)
    expect(res.scale).toBe(slicedNoRentCut)

    // summariseArea uses post-filter medians too.
    const areaSum = summariseArea(d, 'D01', slicedState)
    expect(areaSum.rent).toBe(4350)
    expect(areaSum.rpsf).toBe(6.21)
    expect(areaSum.area).toBe(700)
  })

  it('computes post-filter Sale medians (price, psf, psf_yr) for mixed condos', () => {
    // Mixed leasehold condo (lease_end=2106 -> 80 yrs left as of 2026):
    // 4 one-bedders at $1.1M / 550 sqft ($2,000 psf -> $25/yr) and 6 three-bedders at $2.8M / 1,300 sqft ($2,154 psf -> $26.925/yr).
    const base = small(1, {
      cls: [1],
      lease_end: [2106],
      price: [2_800_000],
      psf: [2154],
      sale_area: [1300],
      sale_n: [10],
      sale_w: [12],
    })
    const saleUnits = makeUnits([[
      ...Array.from({ length: 4 }, () => ({ w: 1 as const, z: 550, b: 0 as const, a: 1_100_000 })),
      ...Array.from({ length: 6 }, () => ({ w: 1 as const, z: 1300, b: 0 as const, a: 2_800_000 })),
    ]])
    const d: Data = { ...base, unitSlice: { sale: saleUnits, slice: sliceFigures } }

    const sPrice = state({ ctx: 'sale', measure: 'price', ranges: { price: [null, 1_200_000], area: [null, 650] } })
    const rPrice = evaluate(d, sPrice)
    expect([...rPrice.shown]).toEqual([1])
    expect(rPrice.values[0]).toBe(1_100_000)
    expect(rPrice.samples[0]).toBe(4)

    const rPsfYr = evaluate(d, state({ ctx: 'sale', measure: 'psf_yr', ranges: { price: [null, 1_200_000], area: [null, 650] } }))
    expect([...rPsfYr.shown]).toEqual([1])
    expect(rPsfYr.values[0]).toBeCloseTo(2000 / 80, 8)
    expect(summarise(d, rPsfYr, null).ranked).toEqual([0])
  })

  it('falls back from 12m to 36m when fewer than 3 matching units exist in 12m', () => {
    const base = small(2, {
      cls: [1, 1],
      rent: [7000, 7000],
      rent_area: [1200, 1200],
      rent_n: [12, 12],
      rent_w: [12, 12],
    })
    const rentUnits = makeUnits([
      // Home 0: 10 large deals in 12m + 2 small deals in 12m + 3 small deals in 13..36m => 5 matching deals in 36m!
      [
        ...Array.from({ length: 10 }, () => ({ w: 1 as const, z: 1200, b: 1 as const, a: 7000 })),
        { w: 1, z: 650, b: 1, a: 4200 },
        { w: 1, z: 650, b: 1, a: 4400 },
        { w: 0, z: 650, b: 1, a: 3600 },
        { w: 0, z: 650, b: 1, a: 3800 },
        { w: 0, z: 650, b: 1, a: 4000 },
      ],
      // Home 1: only 2 small deals in 12m and 0 in 13..36m => thin (n=2, w=36).
      [
        ...Array.from({ length: 10 }, () => ({ w: 1 as const, z: 1200, b: 1 as const, a: 7000 })),
        { w: 1, z: 650, b: 1, a: 4500 },
        { w: 1, z: 650, b: 1, a: 4700 },
      ],
    ])
    const d: Data = { ...base, unitSlice: { rent: rentUnits, slice: sliceFigures } }
    const f = figures(d, null, 'rent', [null, 750])
    expect(f.rent[0]).toBe(4000) // median of [3600, 3800, 4000, 4200, 4400]
    expect(f.rent_n[0]).toBe(5)
    expect(f.rent_w[0]).toBe(36)
    expect(f.rent[1]).toBe(4600)
    expect(f.rent_n[1]).toBe(2)
    expect(f.rent_w[1]).toBe(36)

    const res = evaluate(d, state({ ctx: 'rent', measure: 'rent', ranges: { area: [null, 750] } }))
    expect(isThin(res, 0)).toBe(false)
    expect(isThin(res, 1)).toBe(true)
    expect(summarise(d, res, null).ranked).toEqual([0, 1]) // adequate before thin
  })

  it('handles open-ended area bands (b=2 open-high, b=3 open-low) and missing areas (z=0) honestly', () => {
    // areaMatches unit assertions
    expect(areaMatches(0, 0, [null, 1000])).toBe(false)
    expect(areaMatches(null, 0, [null, 1000])).toBe(false)
    expect(areaMatches(3229, 2, [2000, null])).toBe(true)
    expect(areaMatches(3229, 2, [3229, null])).toBe(true)
    expect(areaMatches(3229, 2, [4000, null])).toBe(false)
    expect(areaMatches(3229, 2, [null, 5000])).toBe(false)
    expect(areaMatches(3229, 2, [2000, 5000])).toBe(false)
    expect(areaMatches(1076, 3, [null, 1200])).toBe(true)
    expect(areaMatches(1076, 3, [null, 1076])).toBe(true)
    expect(areaMatches(1076, 3, [null, 750])).toBe(false)
    expect(areaMatches(1076, 3, [500, null])).toBe(false)

    // End-to-end evaluation with open-high (b=2), open-low (b=3), and missing-area HDB rental (z=0).
    const base = small(3, {
      cls: [1, 1, 0],
      rent: [18000, 4200, 3100],
      rent_psf: [null, null, null],
      rent_area: [null, null, null],
      rent_n: [3, 3, 3],
      rent_w: [12, 12, 12],
    })
    const rentUnits = makeUnits([
      Array.from({ length: 3 }, () => ({ w: 1 as const, z: 3229, b: 2 as const, a: 18000 })),
      Array.from({ length: 3 }, () => ({ w: 1 as const, z: 1076, b: 3 as const, a: 4200 })),
      Array.from({ length: 3 }, () => ({ w: 1 as const, z: 0, b: 0 as const, a: 3100, t: '4 ROOM' })),
    ])
    const d: Data = { ...base, unitSlice: { rent: rentUnits, slice: sliceFigures } }

    // area >= 2000 (no max): includes open-high Home 0, excludes open-low Home 1 and missing-area HDB Home 2!
    const rMin = evaluate(d, state({ ctx: 'rent', measure: 'rent', ranges: { area: [2000, null] } }))
    expect([...rMin.shown]).toEqual([1, 0, 0])
    expect(rMin.values[0]).toBe(18000)
    // Open-high cannot produce a rent PSF, so by=rpsf leaves Home 0 blank/unshown (never fabricates PSF).
    const rMinPsf = evaluate(d, state({ ctx: 'rent', measure: 'rpsf', ranges: { area: [2000, null] } }))
    expect([...rMinPsf.shown]).toEqual([0, 0, 0])
    expect(rMinPsf.values[0]).toBeNull()

    // area <= 5000 (upper bound set): excludes open-high Home 0, includes open-low Home 1 (<=1,076 <= 5,000), excludes HDB Home 2.
    const rMax = evaluate(d, state({ ctx: 'rent', measure: 'rent', ranges: { area: [null, 5000] } }))
    expect([...rMax.shown]).toEqual([0, 1, 0])
    expect(rMax.values[1]).toBe(4200)
  })

  it('intersects HDB flat type with floor area in Sale mode and excludes HDB rentals without area', () => {
    const base = small(2, {
      cls: [0, 1],
      price: [650_000, 1_500_000],
      psf: [650, 1500],
      sale_area: [1000, 1000],
      sale_n: [6, 4],
      sale_w: [12, 12],
    })
    const saleUnits = makeUnits([
      [
        { w: 1, z: 980, b: 0, a: 580_000, t: '4 ROOM' },
        { w: 1, z: 990, b: 0, a: 600_000, t: '4 ROOM' },
        { w: 1, z: 1000, b: 0, a: 620_000, t: '4 ROOM' },
        { w: 1, z: 1200, b: 0, a: 780_000, t: '5 ROOM' },
      ],
      [
        { w: 1, z: 990, b: 0, a: 1_500_000 },
        { w: 1, z: 990, b: 0, a: 1_520_000 },
        { w: 1, z: 990, b: 0, a: 1_540_000 },
      ],
    ])
    const d: Data = {
      ...base,
      flats: {
        version: 1,
        types: ['4 ROOM', '5 ROOM'],
        by_type: {
          '4 ROOM': {
            homes: [0], psf: [606], price: [600_000], sale_n: [3], sale_w: [12], sale_area: [990],
            rent: [3200], rent_n: [3], rent_w: [12], chg: [null], yld: [null],
            years: { psf: [], psf_n: [], rent: [], rent_n: [] },
          },
          '5 ROOM': {
            homes: [0], psf: [650], price: [780_000], sale_n: [1], sale_w: [36], sale_area: [1200],
            rent: [null], rent_n: [0], rent_w: [0], chg: [null], yld: [null],
            years: { psf: [], psf_n: [], rent: [], rent_n: [] },
          },
        },
      },
      unitSlice: { sale: saleUnits, slice: sliceFigures },
    }
    const f4 = figures(d, '4 ROOM', 'sale', [950, 1050])
    expect(f4.price[0]).toBe(600_000)
    expect(f4.sale_n[0]).toBe(3)
    expect(f4.price[1]).toBeNull() // non-HDB excluded when flat is set
    const f5Small = figures(d, '5 ROOM', 'sale', [950, 1050])
    expect(f5Small.price[0]).toBeNull()
    expect(f5Small.sale_n[0]).toBe(0)
  })

  it('matches built synthetic city home_index figures and keeps MIXED CORNER ESTATE under small-unit sale filter', () => {
    const unitSale = product<UnitTransactions>('home_unit_sale')
    const unitRent = product<UnitTransactions>('home_unit_rent')
    const d: Data = { ...city, unitSlice: { sale: unitSale, rent: unitRent, slice: sliceFigures } }

    // MIXED CORNER ESTATE has 3 semi-detached sales (~1,800 sqft / ~$3.6M) + 2 condo sales (~900 sqft / ~$1.6M).
    const mixedIdx = at('mixed-corner-estate')
    expect(index.homes.sale_area[mixedIdx]!).toBeGreaterThan(1500)
    expect(index.homes.price[mixedIdx]!).toBeGreaterThan(2_500_000)

    const s = state({ ctx: 'sale', measure: 'price', ranges: { price: [null, 2_000_000], area: [null, 1000] } })
    const res = evaluate(d, s)
    expect(res.shown[mixedIdx]).toBe(1)
    expect(res.values[mixedIdx]!).toBeLessThan(2_000_000)
    expect(res.samples[mixedIdx]).toBe(2)

    // findComps works cleanly under unit-slice state.
    expect(Array.isArray(findComps(d, mixedIdx, s, 3))).toBe(true)

    // Parity: wide area range [1, 1_000_000] reproduces exact home_index values for every bounded-area home.
    const wideSale = figures(d, null, 'sale', [1, 1_000_000])
    for (let i = 0; i < index.homes.id.length; i++) {
      if (index.homes.sale_area[i] != null) {
        expect(wideSale.price[i]).toBe(index.homes.price[i])
        expect(wideSale.psf[i]).toBe(index.homes.psf[i])
        expect(wideSale.sale_area[i]).toBe(index.homes.sale_area[i])
        expect(wideSale.sale_n[i]).toBe(index.homes.sale_n[i])
        expect(wideSale.sale_w[i]).toBe(index.homes.sale_w[i])
      }
    }
    const wideRent = figures(d, null, 'rent', [1, 1_000_000])
    for (let i = 0; i < index.homes.id.length; i++) {
      if (index.homes.cls[i] !== 0 && index.homes.rent_area[i] != null) {
        expect(wideRent.rent[i]).toBe(index.homes.rent[i])
        expect(wideRent.rent_psf[i]).toBe(index.homes.rent_psf[i])
        expect(wideRent.rent_area[i]).toBe(index.homes.rent_area[i])
        expect(wideRent.rent_n[i]).toBe(index.homes.rent_n[i])
        expect(wideRent.rent_w[i]).toBe(index.homes.rent_w[i])
      }
    }
  })

  it('loads optional home_unit_sale/rent when declared, validates CSR shape, and falls back gracefully when absent', async () => {
    expect('home_unit_sale' in VERSIONS).toBe(false)
    expect('home_unit_rent' in VERSIONS).toBe(false)
    const reply = (body: unknown, zip = false) => new Response(zip ? gzipSync(JSON.stringify(body)) : JSON.stringify(body))

    // Legacy revision lacking both unit products returns null with zero extra fetches.
    const legacyProducts = { ...manifest.products }
    delete legacyProducts.home_unit_sale
    delete legacyProducts.home_unit_rent
    let fetches = 0
    const legacyLoader = await openData('http://x/', {}, (async (url: string) => {
      fetches++
      return url.endsWith('manifest.json') ? reply({ ...manifest, products: legacyProducts }) : reply({})
    }) as unknown as typeof fetch)
    expect(legacyLoader.has('home_unit_sale')).toBe(false)
    expect(legacyLoader.has('home_unit_rent')).toBe(false)
    expect(await legacyLoader.unitTransactions('sale')).toBeNull()
    expect(await legacyLoader.unitTransactions('rent')).toBeNull()
    expect(fetches).toBe(1)

    // Current revision loads and caches gzipped CSR payloads and rejects malformed arrays.
    const valid = makeUnits([[{ w: 1, z: 700, b: 1, a: 4350 }]])
    const extManifest = {
      ...manifest,
      products: {
        ...manifest.products,
        home_unit_rent: { path: 'home-unit-rent.json.gz', version: 1 },
        home_unit_sale: { path: 'home-unit-sale.json.gz', version: 1 },
      },
    }
    const loader = await openData('http://x/', {}, (async (url: string) => {
      if (url.endsWith('manifest.json')) return reply(extManifest)
      if (url.includes('home-unit-rent')) return reply(valid, true)
      if (url.includes('home-unit-sale')) return reply({ ...valid, a: [] }, true) // malformed length
      return reply({})
    }) as unknown as typeof fetch)
    expect(loader.has('home_unit_rent')).toBe(true)
    expect(await loader.unitTransactions('rent')).toEqual(valid)
    await expect(loader.unitTransactions('sale')).rejects.toThrow(/Malformed unit transactions/)
  })

  it('excludes 0-match homes from summariseArea counts and aggregates under active floor-area slicing', () => {
    const base = small(4, {
      cls: [1, 1, 0, 0],
      area: ['D01', 'D01', 'D01', 'Bishan'],
      lease_end: [2106, 0, 2076, 2080], // 80 yrs, Freehold, 50 yrs, 54 yrs
      station_m: [250, 900, 100, 300],
      rent: [6000, 8000, 3200, 3100],
      rent_psf: [5.87, 5.33, null, null],
      rent_area: [1023, 1500, null, null],
      rent_n: [189, 12, 6, 8],
      rent_w: [12, 12, 12, 12],
      price: [1_500_000, 2_800_000, 620_000, 700_000],
      psf: [2000, 2154, 620, 700],
      sale_area: [750, 1300, 1000, 1000],
      sale_n: [8, 6, 5, 5],
      sale_w: [12, 12, 12, 12],
      yld: [0.042, 0.02, 0.055, 0.05],
    })
    const rentUnits = makeUnits([
      [
        ...Array.from({ length: 51 }, () => ({ w: 1 as const, z: 700, b: 1 as const, a: 4350 })),
        ...Array.from({ length: 94 }, () => ({ w: 1 as const, z: 1023, b: 1 as const, a: 6000 })),
      ],
      Array.from({ length: 12 }, () => ({ w: 1 as const, z: 1500, b: 1 as const, a: 8000 })),
      Array.from({ length: 6 }, () => ({ w: 1 as const, z: 0, b: 0 as const, a: 3200, t: '4 ROOM' })),
      Array.from({ length: 8 }, () => ({ w: 1 as const, z: 0, b: 0 as const, a: 3100, t: '4 ROOM' })),
    ])
    const saleUnits = makeUnits([
      Array.from({ length: 4 }, () => ({ w: 1 as const, z: 550, b: 0 as const, a: 1_100_000 })),
      Array.from({ length: 6 }, () => ({ w: 1 as const, z: 1300, b: 0 as const, a: 2_800_000 })),
      Array.from({ length: 5 }, () => ({ w: 1 as const, z: 1000, b: 0 as const, a: 620_000, t: '4 ROOM' })),
      Array.from({ length: 5 }, () => ({ w: 1 as const, z: 1000, b: 0 as const, a: 700_000, t: '4 ROOM' })),
    ])
    const d: Data = { ...base, unitSlice: { rent: rentUnits, sale: saleUnits, slice: sliceFigures } }

    // Rent mode with area <= 750: in D01 only Home 0 matches; Home 1 (1,500 sqft) and Home 2 (HDB z=0) must be skipped.
    const d01Rent = summariseArea(d, 'D01', state({ ctx: 'rent', measure: 'rent', ranges: { area: [null, 750] } }))
    expect(d01Rent).toMatchObject({
      total: 1,
      hdb: 0,
      priv: 1,
      rent: 4350,
      rentN: 1,
      rpsf: 6.21,
      rpsfN: 1,
      area: 700,
      areaN: 1,
      stationM: 250,
      stationN: 1,
      leaseYears: 80,
      leaseN: 1,
      freeholdPct: 0,
      tenureN: 1,
      yld: 0.042,
      yldN: 1,
    })

    // HDB-only town in Rent mode with area <= 750 has 0 matching homes (must not aggregate HDB blocks with null rent).
    const bishanRent = summariseArea(d, 'Bishan', state({ ctx: 'rent', measure: 'rent', ranges: { area: [null, 750] } }))
    expect(bishanRent).toMatchObject({
      total: 0,
      hdb: 0,
      priv: 0,
      rent: null,
      rentN: 0,
      stationM: null,
      stationN: 0,
      leaseYears: null,
      leaseN: 0,
      freeholdPct: null,
      tenureN: 0,
      yld: null,
      yldN: 0,
    })

    // Sale mode with area <= 650: only Home 0 matches in D01.
    const d01Sale = summariseArea(d, 'D01', state({ ctx: 'sale', measure: 'psf', ranges: { area: [null, 650] } }))
    expect(d01Sale).toMatchObject({
      total: 1,
      hdb: 0,
      priv: 1,
      price: 1_100_000,
      psf: 2000,
      psfPerLeaseYr: 25,
      stationM: 250,
      freeholdPct: 0,
      tenureN: 1,
      yld: 0.042,
      yldN: 1,
    })
  })

  it('reflects active floor-area slice and whole-building caveats in buildResearchBrief', () => {
    const base = small(2, {
      cls: [1, 1],
      area: ['D01', 'D01'],
      lease_end: [2106, 0],
      rent: [6000, 8000],
      rent_psf: [5.87, 5.33],
      rent_area: [1023, 1500],
      rent_n: [189, 12],
      rent_w: [12, 12],
      price: [2_800_000, 3_500_000],
      psf: [2154, 2333],
      sale_area: [1300, 1500],
      sale_n: [10, 8],
      sale_w: [12, 12],
      chg: [0.04, 0.02],
      yld: [0.036, 0.028],
    })
    const rentUnits = makeUnits([
      [
        ...Array.from({ length: 51 }, () => ({ w: 1 as const, z: 700, b: 1 as const, a: 4350 })),
        ...Array.from({ length: 94 }, () => ({ w: 1 as const, z: 1023, b: 1 as const, a: 6000 })),
      ],
      Array.from({ length: 12 }, () => ({ w: 1 as const, z: 1500, b: 1 as const, a: 8000 })),
    ])
    const saleUnits = makeUnits([
      [
        ...Array.from({ length: 4 }, () => ({ w: 1 as const, z: 550, b: 0 as const, a: 1_100_000 })),
        ...Array.from({ length: 6 }, () => ({ w: 1 as const, z: 1300, b: 0 as const, a: 2_800_000 })),
      ],
      Array.from({ length: 8 }, () => ({ w: 1 as const, z: 1500, b: 0 as const, a: 3_500_000 })),
    ])
    const d: Data = { ...base, unitSlice: { rent: rentUnits, sale: saleUnits, slice: sliceFigures } }
    const idx: HomeIndex = { version: 1, end_month: index.end_month, stations: [], homes: base.homes }
    const items = [
      { id: 'h0', note: 'Check 1-bed stack', addedAt: '2026-07-21T00:00:00Z' },
      { id: 'h1', note: '', addedAt: '2026-07-21T00:00:00Z' },
    ]

    const rentSlicedMd = buildResearchBrief({ items, data: d, index: idx, manifest, ctx: 'rent', flat: null, areaRange: [null, 750], generatedAt: '2026-07-21' })
    expect(rentSlicedMd).toContain('- **View:** Rent · units up to 750 sqft')
    expect(rentSlicedMd).toContain('| h0 | Condo | D01 | 80 years of lease left | $4,350 | $6.21 | 3.6% | – | 51 rentals / 12m | Check 1-bed stack |')
    expect(rentSlicedMd).toContain('| h1 | Condo | D01 | Freehold | – | – | 2.8% | – | No recent deals | – |')
    expect(rentSlicedMd).toContain('Active floor-area slice (units up to 750 sqft): active-context medians and deal counts reflect matching units only; 12-month change and gross yield remain whole-building figures.')

    const rentUnslicedMd = buildResearchBrief({ items, data: d, index: idx, manifest, ctx: 'rent', flat: null, generatedAt: '2026-07-21' })
    expect(rentUnslicedMd).toContain('- **View:** Rent\n')
    expect(rentUnslicedMd).toContain('| h0 | Condo | D01 | 80 years of lease left | $6,000 | $5.87 | 3.6% | – | 189 rentals / 12m | Check 1-bed stack |')
    expect(rentUnslicedMd).not.toContain('Active floor-area slice')

    const saleSlicedMd = buildResearchBrief({ items, data: d, index: idx, manifest, ctx: 'sale', flat: null, areaRange: [500, 650], generatedAt: '2026-07-21' })
    expect(saleSlicedMd).toContain('- **View:** Buy (Sale) · units 500 to 650 sqft')
    expect(saleSlicedMd).toContain('| h0 | Condo | D01 | 80 years of lease left | $2,000 | $1.10M | +4.0% | 3.6% | – | 4 sales / 12m | Check 1-bed stack |')
    expect(saleSlicedMd).toContain('Active floor-area slice (units 500 to 650 sqft)')
  })
})
