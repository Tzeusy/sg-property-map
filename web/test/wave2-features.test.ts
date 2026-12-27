import { gzipSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'
import { decode, encode } from '../src/core/address'
import { buildYieldHistory, closestAmenities, homeRentSlice } from '../src/core/enrichment'
import { formatValue } from '../src/core/format'
import { openData, VERSIONS } from '../src/core/load'
import { computeAdequateParetoFrontier, computeParetoFrontier, type ParetoPoint } from '../src/core/pareto'
import {
  buildResearchBrief,
  deleteSavedView,
  loadShortlist,
  MAX_NOTE_LEN,
  removeShortlistHome,
  sanitizeViewSearch,
  saveView,
  SHORTLIST_KEY,
  toggleShortlistHome,
  updateShortlistNote,
  viewPatchFromSearch,
  type StorageLike,
} from '../src/core/shortlist'
import { setShortlistTabHint, takeShortlistTabHint } from '../src/ui/hooks'
import { PRESETS } from '../src/ui/Priorities'
import { at, city, index, manifest, small, state } from './helpers'

function memStorage(initial: Record<string, string> = {}): StorageLike & { dump: () => Record<string, string> } {
  const map = new Map(Object.entries(initial))
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => { map.set(k, v) },
    dump: () => Object.fromEntries(map),
  }
}

describe('Move M2: remaining lease formatting and URL round-trip', () => {
  it('formats finite lease years, 999-yr and freehold distinctly and round-trips ?by=lease', () => {
    expect(formatValue('lease', 72)).toBe('72 yrs')
    expect(formatValue('lease', 900)).toBe('999-yr / Freehold')
    expect(formatValue('lease', 999)).toBe('999-yr')
    expect(formatValue('lease', 1000)).toBe('Freehold')
    expect(formatValue('lease', null)).toBe('–')

    const s = state({ ctx: 'sale', measure: 'lease', ranges: { lease: [60, null] } })
    const q = encode(s)
    expect(q).toContain('by=lease')
    expect(decode(q)).toEqual(s)
    // Rent mode does not offer lease measure, so ?for=rent&by=lease safely falls back to rent.
    expect(decode('?for=rent&by=lease').measure).toBe('rent')
  })
})

describe('Move C1: computeParetoFrontier', () => {
  function bruteForceFrontier(points: readonly ParetoPoint[]): ParetoPoint[] {
    const valid = points.filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y))
    const out = valid.filter((p) => !valid.some((q) => q.x <= p.x && q.y >= p.y && (q.x < p.x || q.y > p.y)))
    return out.sort((a, b) => a.x - b.x || b.y - a.y || a.index - b.index)
  }

  it('finds exact non-dominated sweet-spot homes ordered by ascending x', () => {
    const pts: ParetoPoint[] = [
      { id: 'a', index: 0, x: 1200, y: 70 }, // frontier
      { id: 'b', index: 1, x: 1400, y: 65 }, // dominated by a
      { id: 'c', index: 2, x: 1500, y: 85 }, // frontier
      { id: 'd', index: 3, x: 1500, y: 80 }, // dominated by c (same x, lower y)
      { id: 'e', index: 4, x: 1600, y: 85 }, // dominated by c (higher x, same y)
      { id: 'f', index: 5, x: 1800, y: 95 }, // frontier
      { id: 'g', index: 6, x: 2000, y: 90 }, // dominated by f
    ]
    expect(computeParetoFrontier(pts).map((p) => p.id)).toEqual(['a', 'c', 'f'])
  })

  it('preserves exact coordinate ties on the frontier and filters non-finite inputs', () => {
    const pts: ParetoPoint[] = [
      { id: 'tie-2', index: 8, x: 1000, y: 80 },
      { id: 'tie-1', index: 2, x: 1000, y: 80 },
      { id: 'worse-same-x', index: 3, x: 1000, y: 75 },
      { id: 'nan-x', index: 4, x: Number.NaN, y: 99 },
      { id: 'inf-y', index: 5, x: 500, y: Number.POSITIVE_INFINITY },
      { id: 'next', index: 6, x: 1300, y: 92 },
    ]
    expect(computeParetoFrontier(pts).map((p) => p.id)).toEqual(['tie-1', 'tie-2', 'next'])
    expect(computeParetoFrontier([])).toEqual([])
    expect(computeParetoFrontier([{ id: 'solo', index: 0, x: 900, y: 50 }]).map((p) => p.id)).toEqual(['solo'])
  })

  it('matches O(N^2) brute-force dominance oracle across 400 deterministic pseudo-random points', () => {
    let seed = 0x51a7c0de
    const rand = () => {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
      return seed / 0x100000000
    }
    const pts: ParetoPoint[] = Array.from({ length: 400 }, (_, i) => ({
      id: `h-${i}`,
      index: i,
      // Quantize to integers so ties on X and Y occur naturally.
      x: 500 + Math.floor(rand() * 120) * 15,
      y: Math.floor(rand() * 80),
    }))
    expect(computeParetoFrontier(pts)).toEqual(bruteForceFrontier(pts))
  })

  it('prevents thin-sample outliers from erasing adequate homes on the Pareto frontier', () => {
    const pts = [
      { id: 'thin-outlier', index: 0, x: 500, y: 99, thin: true },   // single-deal outlier
      { id: 'adequate-a', index: 1, x: 1000, y: 70, thin: false },
      { id: 'adequate-b', index: 2, x: 1200, y: 85, thin: false },
      { id: 'dominated', index: 3, x: 1400, y: 80, thin: false },
    ]
    const res = computeAdequateParetoFrontier(pts)
    expect(res.usedThinFallback).toBe(false)
    expect(res.frontier.map((p) => p.id)).toEqual(['adequate-a', 'adequate-b'])

    // Falls back to thin points only when zero adequately-sampled homes exist.
    const allThin = computeAdequateParetoFrontier([
      { id: 't1', index: 0, x: 800, y: 60, thin: true },
      { id: 't2', index: 1, x: 900, y: 50, thin: true },
    ])
    expect(allThin.usedThinFallback).toBe(true)
    expect(allThin.frontier.map((p) => p.id)).toEqual(['t1'])
  })
})

describe('Move M4: browser-local shortlist, saved views, privacy & Markdown brief', () => {
  it('round-trips shortlisted homes, private notes and saved views through localStorage', () => {
    const storage = memStorage()
    const t1 = toggleShortlistHome('cedar-heights', { storage, now: '2026-07-21T00:00:00Z' })
    expect(t1.ok).toBe(true)
    expect(t1.saved).toBe(true)

    const noteRes = updateShortlistNote('cedar-heights', 'South-facing stack, check afternoon sun', { storage })
    expect(noteRes.ok).toBe(true)

    const saved = saveView(
      state({
        ctx: 'sale',
        measure: 'lease',
        classes: [1],
        ranges: { price: [null, 2_000_000] },
        places: [{ name: 'Secret Work', lat: 1.33, lon: 103.85, weight: 80 }],
        page: 'compare',
      }),
      'Condos under $2M',
      { storage, now: '2026-07-21T01:00:00Z', id: 'v-1' },
    )
    expect(saved.ok).toBe(true)
    expect(saved.view!.search).not.toContain('places=')
    expect(saved.view!.search).not.toContain('Secret')
    expect(saved.view!.search).not.toContain('private=1')
    expect(saved.view!.search).not.toContain('page=compare')
    expect(saved.view!.search).toContain('by=lease')
    expect(saved.view!.search).toContain('price=~2000000')

    const reloaded = loadShortlist(storage)
    expect(reloaded.version).toBe(1)
    expect(reloaded.items).toEqual([{ id: 'cedar-heights', note: 'South-facing stack, check afternoon sun', addedAt: '2026-07-21T00:00:00Z' }])
    expect(reloaded.views).toHaveLength(1)
    expect(reloaded.views[0].name).toBe('Condos under $2M')

    expect(deleteSavedView('v-1', { storage }).data.views).toEqual([])
    expect(removeShortlistHome('cedar-heights', { storage }).data.items).toEqual([])
    expect(loadShortlist(storage).items).toEqual([])
  })

  it('recovers cleanly from corrupt/wrong-version storage and strips private places from stored views', () => {
    expect(loadShortlist(memStorage({ [SHORTLIST_KEY]: '{not-json' }))).toEqual({ version: 1, items: [], views: [] })
    expect(loadShortlist(memStorage({ [SHORTLIST_KEY]: JSON.stringify({ version: 99, items: [{ id: 'cedar-heights' }] }) }))).toEqual({ version: 1, items: [], views: [] })

    const tainted = memStorage({
      [SHORTLIST_KEY]: JSON.stringify({
        version: 1,
        items: [
          { id: 'cedar-heights', note: 'x'.repeat(MAX_NOTE_LEN + 50), addedAt: '2026-07-21' },
          { id: 'cedar-heights', note: 'dup', addedAt: '2026-07-21' },
          { id: '<script>alert(1)</script>', note: 'bad id' },
        ],
        views: [
          { id: 'v1', name: 'Leak test', search: '?by=match&places=Home~1_33~103_85~70&page=catalog', savedAt: '2026-07-21' },
          { id: 'v2', name: '   ', search: '' },
        ],
      }),
    })
    const cleaned = loadShortlist(tainted)
    expect(cleaned.items).toHaveLength(1)
    expect(cleaned.items[0].note).toHaveLength(MAX_NOTE_LEN)
    expect(cleaned.views).toHaveLength(1)
    expect(cleaned.views[0].search).not.toContain('places=')
    expect(cleaned.views[0].search).not.toContain('page=catalog')
    expect(sanitizeViewSearch('?by=psf&places=Mum~1_31~103_8~50')).toBe('')
  })

  it('fails visibly when storage throws or is unavailable', () => {
    const throwing: StorageLike = {
      getItem: () => { throw new Error('SecurityError') },
      setItem: () => { throw new Error('QuotaExceededError') },
    }
    expect(loadShortlist(throwing)).toEqual({ version: 1, items: [], views: [] })
    const res = toggleShortlistHome('cedar-heights', { storage: throwing })
    expect(res.ok).toBe(false)
    expect(res.saved).toBe(false)
    expect(res.error).toMatch(/storage/i)

    const nullRes = saveView(state(), 'Test', { storage: null })
    expect(nullRes.ok).toBe(false)
    expect(nullRes.error).toMatch(/storage/i)
  })

  it('preserves visitor priorities and colours when restoring a saved view without want/look/flip, and resets tab hints', () => {
    const plain = viewPatchFromSearch('?by=lease&price=~2000000')
    expect('weights' in plain).toBe(false)
    expect('places' in plain).toBe(false)
    expect('look' in plain).toBe(false)
    expect('flip' in plain).toBe(false)
    expect(plain.measure).toBe('lease')
    expect(plain.ranges).toEqual({ price: [null, 2_000_000] })
    expect(plain.page).toBe('map')

    const explicit = viewPatchFromSearch('?by=match&want=park~60&look=heat&flip=1')
    expect('places' in explicit).toBe(false)
    expect(explicit.weights).toEqual({ park: 60 })
    expect(explicit.look).toBe('heat')
    expect(explicit.flip).toBe(true)

    setShortlistTabHint(true)
    setShortlistTabHint(false)
    expect(takeShortlistTabHint()).toBe(false)
    setShortlistTabHint(true)
    expect(takeShortlistTabHint()).toBe(true)
    expect(takeShortlistTabHint()).toBe(false)
  })

  // REQ-housing-price-research-011
  it('generates a provenance-stamped Markdown research brief with escaped cells and missing-ID disclosure', () => {
    const md = buildResearchBrief({
      items: [
        { id: 'cedar-heights', note: 'a\\|b <b>bold</b>\nnoise', addedAt: '2026-07-21' },
        { id: 'retired-project-id', note: 'Old note', addedAt: '2026-07-20' },
      ],
      data: city,
      index,
      manifest,
      ctx: 'sale',
      flat: null,
      generatedAt: '2026-07-21',
    })
    expect(md).toContain('# Singapore Property Research Brief')
    expect(md).toContain(manifest.revision)
    expect(md).toContain(manifest.as_of)
    expect(md).toContain('Cedar Heights')
    expect(md).toContain('a\\\\\\|b &lt;b&gt;bold&lt;/b&gt; noise')
    expect(md).not.toContain('<b>bold</b>')
    expect(md).toContain('## Not Found in Current Revision')
    expect(md).toContain('`retired-project-id`')
    expect(md).toContain('## Methodology & Caveats')
    expect(md).toContain('straight-line estimates')
    expect(md).not.toMatch(/negotiate|offer price|legal advice|financing advice|execute transaction/i)
  })
})

describe('Moves P5 & S4: optional lazy loaders and enrichment helpers', () => {
  const reply = (body: unknown, zip = false) => new Response(zip ? gzipSync(JSON.stringify(body)) : JSON.stringify(body))

  it('keeps VERSIONS strictly at the 8 core products and returns null when optional products are absent', async () => {
    expect(Object.keys(VERSIONS).sort()).toEqual([
      'catalog', 'home_flat_types', 'home_footprints', 'home_index',
      'home_signals', 'home_transactions', 'home_trends', 'transit',
    ])
    const baseProducts = { ...manifest.products }
    delete baseProducts.nearby_amenities
    delete baseProducts.home_rent_slices
    const coreOnlyManifest = { ...manifest, products: baseProducts }
    let calls = 0
    const get = (async (url: string) => {
      calls++
      if (url.endsWith('manifest.json')) return reply(coreOnlyManifest)
      return reply({})
    }) as unknown as typeof fetch
    const loader = await openData('http://x/', {}, get)
    expect(loader.has('nearby_amenities')).toBe(false)
    expect(loader.has('home_rent_slices')).toBe(false)
    expect(await loader.nearbyAmenities()).toBeNull()
    expect(await loader.rentSlices()).toBeNull()
    expect(calls).toBe(1) // only manifest.json was fetched
  })

  it('loads and validates optional nearby_amenities and home_rent_slices v1 products when declared', async () => {
    const extManifest = {
      ...manifest,
      products: {
        ...manifest.products,
        nearby_amenities: { path: 'nearby-amenities.json.gz', version: 1 },
        home_rent_slices: { path: 'home-rent-slices.json.gz', version: 1 },
      },
    }
    const get = (async (url: string) => {
      if (url.endsWith('manifest.json')) return reply(extManifest)
      if (url.includes('nearby-amenities')) {
        return reply({
          version: 1,
          items: [
            { name: 'Bishan Hawker', kind: 'hawker', lat: 1.351, lon: 103.848 },
            { name: 'Broken Coord', kind: 'park', lat: Number.NaN, lon: 103.85 },
          ],
        }, true)
      }
      if (url.includes('home-rent-slices')) {
        return reply({
          version: 1,
          rent_change: { rchg: [0.06], rchg_n0: [4], rchg_n1: [5], rchg_mix: [1] },
          bedrooms: {
            '2': { i: [0], rent: [4200], rpsf: [5.5], n: [6], win: [12], area: [760] },
          },
        }, true)
      }
      return reply({})
    }) as unknown as typeof fetch

    const loader = await openData('http://x/', {}, get)
    expect(loader.has('nearby_amenities')).toBe(true)
    expect(loader.has('home_rent_slices')).toBe(true)
    const am = await loader.nearbyAmenities()
    expect(am?.items).toEqual([{ name: 'Bishan Hawker', kind: 'hawker', lat: 1.351, lon: 103.848 }])
    const rs = await loader.rentSlices()
    expect(rs?.rent_change.rchg[0]).toBe(0.06)
    expect(rs?.bedrooms['2']?.rent[0]).toBe(4200)
  })

  it('picks closest named hawker, mall, supermarket and park within 2 km and excludes > 2 km', () => {
    const found = closestAmenities([
      { name: 'Far Hawker', kind: 'hawker', lat: 1.38, lon: 103.85 },      // > 2 km
      { name: 'Near Hawker', kind: 'hawker', lat: 1.352, lon: 103.85 },    // ~220 m
      { name: 'Mid Hawker', kind: 'hawker_centre', lat: 1.355, lon: 103.85 },
      { name: 'Junction Mall', kind: 'mall', lat: 1.351, lon: 103.851 },
      { name: 'Alpha Mart', kind: 'supermarket', lat: 1.350, lon: 103.852 },
      { name: 'Beta Mart', kind: 'supermarket', lat: 1.350, lon: 103.852 }, // exact tie -> Alpha Mart wins
      { name: 'Central Park', kind: 'park', lat: 1.353, lon: 103.849 },
      { name: 'Unknown Spot', kind: 'clinic', lat: 1.350, lon: 103.850 },
    ], 1.350, 103.850, 2000)

    expect(found.map((a) => [a.kind, a.name])).toEqual([
      ['hawker', 'Near Hawker'],
      ['mall', 'Junction Mall'],
      ['supermarket', 'Alpha Mart'],
      ['park', 'Central Park'],
    ])
    expect(found.every((a) => a.distanceM <= 2000)).toBe(true)
  })

  it('extracts 12m rent change and private bedroom rental breakdown cleanly', () => {
    const view = homeRentSlice({
      version: 1,
      rent_change: { rchg: [null, 0.082], rchg_n0: [1, 5], rchg_n1: [2, 7], rchg_mix: [0, 1] },
      bedrooms: {
        '1': { i: [1], rent: [3200], rpsf: [6.4], n: [4], win: [12], area: [500] },
        '2': { i: [0, 1], rent: [4000, 4600], rpsf: [5.5, 6.1], n: [3, 8], win: [12, 12], area: [730, 755] },
        '3': { i: [1], rent: [6200], rpsf: [5.6], n: [2], win: [36], area: [1100] },
        '4+': { i: [0], rent: [8800], rpsf: [5.1], n: [3], win: [12], area: [1720] },
      },
    }, 1)

    expect(view.rentChange).toEqual({ chg: 0.082, n0: 5, n1: 7, mix: 1 })
    expect(view.bedrooms.map((b) => [b.label, b.rent, b.win])).toEqual([
      ['1-bed', 3200, 12],
      ['2-bed', 4600, 12],
      ['3-bed', 6200, 36],
    ])
  })
})

describe('Move C2: multi-year gross yield and sale-vs-rent history', () => {
  it('uses rent_area for private yield parity with home_index.yld and withholds open-ended rentals', () => {
    // kite-hill has sale_area=910 vs rent_area=1023 and published yld=0.0365; using rent_area matches rules.py::private_yield.
    const kh = at('kite-hill')
    const khHist = buildYieldHistory(city, kh, null)
    expect(khHist).not.toBeNull()
    expect(khHist!.areaSqft).toBe(city.homes.rent_area[kh])
    expect(khHist!.areaBasis).toBe('rent')
    expect(khHist!.areaMismatchPct).toBeNull()
    const lastKh = khHist!.rows.at(-1)!
    expect(lastKh.impliedYield).toBeCloseTo((12 * lastKh.rentMonthly) / (lastKh.salePsf * city.homes.rent_area[kh]!), 8)
    expect(Math.abs(lastKh.impliedYield! - city.homes.yld[kh]!)).toBeLessThan(0.002)

    // cedar-heights uses rent_area=915 and starts at index 100 in 2024.
    const ch = at('cedar-heights')
    const chHist = buildYieldHistory(city, ch, null)
    expect(chHist).not.toBeNull()
    expect(chHist!.rows.map((r) => r.year)).toEqual([2024, 2025, 2026])
    expect(chHist!.rows[0].saleIndex).toBeCloseTo(100, 6)
    expect(chHist!.rows[0].rentIndex).toBeCloseTo(100, 6)
    expect(chHist!.areaSqft).toBe(city.homes.rent_area[ch])
    expect(chHist!.areaBasis).toBe('rent')

    // skyline-one has open-ended rental bands (rent_area=null, yld=null): MUST withhold impliedYield while keeping indexed curves!
    const sky = at('skyline-one')
    const skyHist = buildYieldHistory(city, sky, null)
    expect(skyHist).not.toBeNull()
    expect(skyHist!.areaSqft).toBeNull()
    expect(skyHist!.areaBasis).toBeNull()
    expect(skyHist!.rows.every((r) => r.impliedYield === null)).toBe(true)
    expect(skyHist!.rows[0].saleIndex).toBeCloseTo(100, 6)
  })

  it('withholds yield on >25% private area mismatch and mixed HDB blocks, computes yield on single-type HDB, and returns null for <2 overlapping years', () => {
    const d = {
      ...small(4, {
        cls: [1, 0, 0, 0],
        sale_area: [750, 1000, 1000, 1000],
        rent_area: [1050, null, null, null],
        mixed: [0, 1, 0, 0],
      }),
      trends: {
        version: 1,
        years: [2023, 2024, 2025],
        first_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        last_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        psf: [[1500, 600, 600, 600], [1650, 660, 660, 650], [1800, 720, 720, null]],
        psf_n: [[5, 4, 2, 4], [6, 4, 4, 4], [7, 5, 5, 0]],
        rent: [[4500, 3000, 3000, 3000], [5400, 3300, 3300, null], [5400, 3600, null, 3200]],
        rent_n: [[4, 4, 3, 4], [2, 4, 3, 0], [5, 4, 0, 4]],
      },
    }

    // Home 0 (Private, 750 vs 1050 sqft => 40% mismatch): impliedYield MUST be null, indexed curves kept, thin flagged.
    const h0 = buildYieldHistory(d, 0, null)!
    expect(h0.rows).toHaveLength(3)
    expect(h0.areaMismatchPct).toBe(40)
    expect(h0.areaSqft).toBeNull()
    expect(h0.rows.every((r) => r.impliedYield === null)).toBe(true)
    expect(h0.rows[0].thin).toBe(false)
    expect(h0.rows[1].thin).toBe(true)
    expect(h0.rows[2].saleIndex).toBeCloseTo(120, 6)
    expect(h0.rows[2].rentIndex).toBeCloseTo(120, 6)

    // Home 1 (HDB mixed=1 without flat filter): impliedYield MUST be withheld (null), indexed curves kept.
    const h1 = buildYieldHistory(d, 1, null)!
    expect(h1.mixedHdb).toBe(true)
    expect(h1.areaSqft).toBeNull()
    expect(h1.rows.every((r) => r.impliedYield === null)).toBe(true)

    // Home 2 (HDB mixed=0 single-type): uses sale_area=1000, computes exact implied yield, flags 2023 thin (saleN=2).
    const h2 = buildYieldHistory(d, 2, null)!
    expect(h2.mixedHdb).toBe(false)
    expect(h2.areaSqft).toBe(1000)
    expect(h2.areaBasis).toBe('sale')
    expect(h2.rows[0].impliedYield).toBeCloseTo((12 * 3000) / (600 * 1000), 8)
    expect(h2.rows[0].thin).toBe(true)
    expect(h2.rows[1].thin).toBe(false)

    // Home 3: only 1 overlapping year (2023) => null.
    expect(buildYieldHistory(d, 3, null)).toBeNull()
  })
})

describe('Priorities presets: objective school proximity replaces retired school_quality', () => {
  it('uses objective school dimension in Schools & parks preset and never references school_quality', () => {
    const schoolsAndParks = PRESETS.find((p) => p.label === 'Schools & parks')
    expect(schoolsAndParks).toBeDefined()
    expect(schoolsAndParks!.weights).toEqual({ school: 80, park: 60, preschool: 60 })
    for (const preset of PRESETS) {
      expect(Object.keys(preset.weights)).not.toContain('school_quality')
    }
    expect(viewPatchFromSearch('?by=match&want=school_quality~80').weights).toEqual({})
    expect(viewPatchFromSearch('?by=match&want=school_quality~80.park~60').weights).toEqual({ park: 60 })
  })
})
