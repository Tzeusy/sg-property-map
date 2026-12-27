import { describe, expect, it } from 'vitest'
import { decode, defaultState, encode } from '../src/core/address'
import { allAreas, areaTrend, areas, BARS, bucket, closeness, dataAge, evaluate, figures, findComps, fitSpan, isThin, makeScale, matchParts, matchScores, median, peerTrend, summarise, summariseArea } from '../src/core/evidence'
import { measureDataset, MEASURES } from '../src/core/measures'
import { CHANGE, GROUND, stepsFor, STEPS } from '../src/map/palette'
import { LOOKS, outlineOf } from '../src/core/types'
import { histogramBrushRange } from '../src/ui/Histogram'
import { at, city, index, small, state } from './helpers'

const shown = (d: typeof city, s: Parameters<typeof state>[0]) => { const r = evaluate(d, state(s)); return d.homes.id.filter((_, i) => r.shown[i]) }

describe('filters, REQ-property-map-explorer-005', () => {
  it('combine, and survive a measure change', () => {
    const d = small(4, { psf: [500, 600, 700, 800], price: [4e5, 9e5, 5e5, 5e5], station_m: [300, 300, 900, null] })
    const ranges = { price: [null, 6e5] as [null, number], station: [null, 500] as [null, number] }
    expect(shown(d, { ranges })).toEqual(['h0'])
    expect(shown(d, { ranges, measure: 'price' })).toEqual(['h0'])
  })
  it('narrow evidence to one flat type and leave other homes out', () => {
    const s = state({ flat: '4 ROOM', measure: 'psf' }), r = evaluate(city, s), t = city.flats!.by_type['4 ROOM']
    index.homes.cls.forEach((c, i) => { if (r.shown[i]) expect(c).toBe(0) })
    t.homes.forEach((i, k) => expect(r.values[i]).toBe(t.psf[k]))
    expect(r.shown.some(Boolean)).toBe(true)
  })
  it('treat freehold as the longest lease and unknown as no match', () => {
    const d = small(4, { psf: [1, 1, 1, 1], lease_end: [0, 9999, 2076, null] })
    expect(shown(d, { ranges: { lease: [60, null] } })).toEqual(['h0', 'h1'])
  })
})
describe('contexts and measures, REQ-property-map-explorer-002 REQ-property-map-explorer-003', () => {
  it('offer the agreed measures', () => {
    expect(MEASURES.sale.map((m) => m.key)).toEqual(['psf', 'price', 'chg', 'yld', 'lease', 'psf_yr', 'station', 'match'])
    expect(MEASURES.rent.map((m) => m.key)).toEqual(['rent', 'rpsf', 'yld', 'station', 'match'])
    for (const m of [...MEASURES.sale, ...MEASURES.rent]) expect(m.about.length).toBeGreaterThan(40)
  })
  it('count rentals in rent and sales in sale', () => {
    const d = small(1, { rent: [3000], rent_n: [2], sale_n: [9], station_m: [100] })
    expect(isThin(evaluate(d, state({ ctx: 'rent', measure: 'rent' })), 0)).toBe(true)
    expect(isThin(evaluate(d, state({ measure: 'station' })), 0)).toBe(false)
  })
})
describe('colours, REQ-property-map-explorer-019', () => {
  const SEQUENTIAL = ['teal', 'heat', 'violet', 'spectrum'] as const
  const HEX = /^#[0-9a-f]{6}$/i
  const rgb = (hex: string): [number, number, number] => [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)]
  const light = (hex: string) => rgb(hex).map((v) => v / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)).reduce((a, c, k) => a + c * [0.2126, 0.7152, 0.0722][k], 0)
  const contrast = (a: string, b: string) => { const la = light(a), lb = light(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05) }
  const rgbDist = (a: string, b: string) => { const [r1, g1, b1] = rgb(a), [r2, g2, b2] = rgb(b); return Math.hypot(r1 - r2, g1 - g2, b1 - b2) }
  const d = small(9, { psf: [100, 200, 300, 400, 500, 600, 700, 800, 900] })
  const steps = (s: Parameters<typeof state>[0]) => { const r = evaluate(d, state(s)); return r.values.map((v) => bucket(r.scale, v!)) }
  it('run one way in lightness across all four sequential palettes', () => {
    expect(LOOKS).toEqual([...SEQUENTIAL, 'ryg'])
    for (const look of SEQUENTIAL) for (const theme of ['light', 'dark'] as const) {
      const l = STEPS[look][theme].map(light), up = theme === 'dark'
      l.slice(1).forEach((v, k) => expect(up ? v / l[k] : l[k] / v, `${look} ${theme} ${k}`).toBeGreaterThan(1.2))
      expect(CHANGE[look][theme]).toHaveLength(7)
    }
  })
  it('offer an opt-in diverging Red–Yellow–Green palette with clear map separation', () => {
    for (const theme of ['light', 'dark'] as const) {
      const seq = STEPS.ryg[theme], chg = CHANGE.ryg[theme]
      for (const ramp of [seq, chg]) {
        expect(ramp).toHaveLength(7)
        expect(new Set(ramp).size).toBe(7)
        for (const hex of ramp) expect(hex).toMatch(HEX)
      }
      const [r0, g0, b0] = rgb(seq[0]), [r3, g3, b3] = rgb(seq[3]), [r6, g6, b6] = rgb(seq[6])
      expect(r0).toBeGreaterThan(g0)
      expect(r0).toBeGreaterThan(b0)
      expect(r3).toBeGreaterThan(b3)
      expect(g3).toBeGreaterThan(b3)
      expect(g6).toBeGreaterThan(r6)
      expect(g6).toBeGreaterThan(b6)
      const [cr0, cg0, cb0] = rgb(chg[0]), [cr3, cg3, cb3] = rgb(chg[3]), [cr6, cg6, cb6] = rgb(chg[6])
      expect(cr0).toBeGreaterThan(cg0)
      expect(cr0).toBeGreaterThan(cb0)
      expect(Math.max(cr3, cg3, cb3) - Math.min(cr3, cg3, cb3)).toBeLessThanOrEqual(10)
      expect(cg6).toBeGreaterThan(cr6)
      expect(cg6).toBeGreaterThan(cb6)
      for (const [k, hex] of seq.entries()) {
        expect(rgbDist(hex, GROUND[theme].land), `ryg ${theme} ${k} rgbDist`).toBeGreaterThan(100)
        expect(contrast(hex, GROUND[theme].land), `ryg ${theme} ${k} contrast`).toBeGreaterThan(1.3)
      }
      expect(stepsFor(state({ look: 'ryg', flip: true }), theme)).toEqual([...seq].reverse())
      expect(stepsFor(state({ measure: 'chg', look: 'ryg', flip: true }), theme)).toEqual([...chg].reverse())
    }
    expect(defaultState().look).toBe('teal')
    expect(encode({ ...defaultState(), look: 'ryg' })).toBe('?look=ryg')
    expect(decode('?look=ryg')).toMatchObject({ look: 'ryg', flip: false })
    expect(encode({ ...defaultState(), look: 'ryg', flip: true })).toBe('?look=ryg&flip=1')
    expect(decode('?look=ryg&flip=1')).toMatchObject({ look: 'ryg', flip: true })
  })
  it('spread evenly between the chosen ends without hiding a home', () => {
    expect(steps({ spans: { psf: [400, 900] } })).toEqual([0, 0, 0, 1, 2, 3, 4, 5, 6])
    expect([...evaluate(d, state({ spans: { psf: [400, 900] } })).shown]).toEqual([...evaluate(d, state()).shown])
    expect(steps({ spans: { price: [400, 900] } })).toEqual(steps({}))
  })
  it('fit the homes in view, and need more than one value', () => {
    expect(fitSpan(evaluate(d, state()), [4, 5, 6, 7])).toEqual([500, 800])
    expect(fitSpan(evaluate(d, state()), [4])).toBeNull()
  })
  it('keep zero neutral when change is stretched', () => {
    const c = small(3, { chg: [-0.3, 0, 0.3] }), r = evaluate(c, state({ measure: 'chg', spans: { chg: [-0.2, 0.2] } }))
    expect(r.values.map((v) => bucket(r.scale, v!))).toEqual([0, 3, 6])
  })
  it('reverse', () => expect(stepsFor(state({ flip: true }), 'dark')).toEqual([...stepsFor(state(), 'dark')].reverse()))
})
describe('ranking, REQ-property-map-explorer-006', () => {
  const d = small(4, { psf: [100, 300, 200, null], sale_n: [1, 5, 5, 0] })
  it('puts thin evidence last in both directions, and leaves out homes without a value', () => {
    for (const [reverse, order] of [[false, [2, 1, 0]], [true, [1, 2, 0]]] as const) expect(summarise(d, evaluate(d, state({ reverse })), null).ranked).toEqual(order)
  })
  it('marks a home without a value as blank, never as shown', () => {
    const r = evaluate(d, state())
    expect([...r.blank]).toEqual([0, 0, 0, 1])
    expect(r.shown[3]).toBe(0)
  })
  it('lists the highest first for change and yield', () => {
    const e = small(2, { yld: [0.02, 0.04], sale_n: [5, 5] })
    expect(summarise(e, evaluate(e, state({ measure: 'yld' })), null).ranked).toEqual([1, 0])
  })
})
describe('histogram, REQ-property-map-explorer-004', () => {
  it('describes the homes in view and keeps its scale when filtered', () => {
    const all = evaluate(city, state()), cut = evaluate(city, state({ ranges: { psf: [600, null] } }))
    expect(cut.scale).toBe(all.scale)
    const a = summarise(city, all, null), b = summarise(city, cut, null)
    expect(b.bars.map((x) => x.total)).toEqual(a.bars.map((x) => x.total))
    expect(b.ranked.length).toBeLessThan(a.ranked.length)
    expect(b.bars.reduce((n, x) => n + x.on, 0)).toBe(b.ranked.length)
    const west = summarise(city, all, { w: 103.8, e: 103.855, s: 1.3, n: 1.36 })
    expect(west.ranked.every((i) => index.homes.lon[i] <= 103.855)).toBe(true)
  })
  it('counts homes beyond the drawn ends', () => {
    const psf = Array.from({ length: 100 }, (_, i) => 500 + i).concat(9000, 9500), d = small(102, { psf })
    const s = summarise(d, evaluate(d, state()), null)
    expect(s.above).toBeGreaterThan(0)
    expect(s.bars.at(-1)!.total).toBeGreaterThanOrEqual(s.above)
  })
  it('never drops a home from its buckets', () => {
    const scale = makeScale([[1, 1, 1, 1, 1, 1, 1, 9]], 'psf')
    expect(scale.steps).toEqual([...new Set(scale.steps)])
    expect(bucket(scale, 9)).toBeLessThanOrEqual(scale.steps.length)
  })
  it('centres change on zero', () => {
    const { steps } = makeScale([[0.2, 0.3]], 'chg')
    expect(bucket({ steps, lo: 0, hi: 1 }, 0)).toBe(3)
  })
})
describe('years, REQ-property-map-explorer-010', () => {
  it('share one scale', () => {
    const a = evaluate(city, state({ year: 2024 })), b = evaluate(city, state({ year: 2026 }))
    expect(a.scale).toBe(b.scale)
    expect(a.values).toEqual(city.trends!.psf[city.trends!.years.indexOf(2024)])
  })
  it('do not apply to a measure without them', () => expect(evaluate(city, state({ measure: 'yld', year: 2024 })).yearIndex).toBeNull())
})
describe('match, REQ-property-map-explorer-009', () => {
  const weights = { [city.signals!.dims[0].code]: 80, [city.signals!.dims[1].code]: 20 }
  const places = [{ name: 'Work', lat: 1.334, lon: 103.849, weight: 50 }]
  it('explains the same score it draws', () => {
    const scores = matchScores(city, weights, places)
    scores.forEach((s, i) => { if (s != null) expect(matchParts(city, i, weights, places).reduce((a, p) => a + p.points, 0)).toBeCloseTo(s, 8) })
    expect(scores.some((s) => s != null)).toBe(true)
  })
  it('falls with distance', () => { expect(closeness(0)).toBe(100); expect(closeness(3000)).toBeCloseTo(50) })
  it('gives nothing without priorities', () => expect(matchScores(city, {}, []).every((s) => s == null)).toBe(true))
})
describe('areas, REQ-property-map-explorer-001', () => {
  it('summarise exactly the homes shown, and report their make-up', () => {
    const r = evaluate(city, state()), a = areas(city, r, 11).filter((x) => x != null)
    const placed = r.shown.reduce((n, on, i) => n + (on && index.homes.loc[i] !== 2 ? 1 : 0), 0)
    expect(a.reduce((n, x) => n + x.count, 0)).toBe(placed)
    expect(a.every((x) => x.hdb <= x.count)).toBe(true)
  })
  it('use the median', () => {
    const d = small(3, { psf: [1, 5, 90], cls: [0, 1, 1] })
    expect(areas(d, evaluate(d, state()), 11)[0]).toMatchObject({ value: 5, count: 3, hdb: 1 })
  })
})
describe('failed locations, REQ-property-map-explorer-017', () => {
  it('stay out of areas, the list and match', () => {
    const i = at('misplaced-residences'), r = evaluate(city, state())
    expect(r.values[i]).not.toBeNull()
    expect(summarise(city, r, null).ranked).not.toContain(i)
    expect(matchScores(city, { [city.signals!.dims[0].code]: 50 }, [{ name: 'x', lat: 1.3, lon: 103.8, weight: 9 }])[i]).toBeNull()
  })
})

describe('data age, REQ-property-map-data-products-007', () => {
  const end = { sale_hdb: 24319, sale_private: 24318, rent_hdb: null, rent_private: null }
  const age = (m: object, today = '2026-08-01') => dataAge({ end_month: end, expected_by: {}, ...m } as unknown as Parameters<typeof dataAge>[0], 'sale', today)
  it('shows the oldest latest month when all is well', () => expect(age({})).toEqual({ text: 'Sales to Jul 2026', late: false, dataset: 'hdb_resale' }))
  it('names the one source that is late or missing, and leads to it', () => {
    expect(age({ expected_by: { sale_private: '2026-07-31' } })).toEqual({ text: 'Sales to Jul 2026, private out of date', late: true, dataset: 'ura_sales' })
    expect(age({ end_month: { ...end, sale_private: null } })).toMatchObject({ text: 'Sales to Aug 2026, private age unknown', late: true, dataset: 'ura_sales' })
  })
  it('says so when nothing is known', () => expect(dataAge({ end_month: end, expected_by: {} } as never, 'rent', '2026-08-01')).toMatchObject({ text: 'Rentals: data age unknown', late: true }))
})
describe('flat types and mixed projects', () => {
  it('gives no figures for a type it does not have', () => expect(figures({ ...city, flats: undefined }, '4 ROOM').psf.every((v) => v == null)).toBe(true))
  it('counts a mixed project as condo and as landed', () => {
    const mixed = city.homes.cls.indexOf(3), shownFor = (classes: number[]) => evaluate(city, state({ classes })).pool[mixed]
    expect([shownFor([0]), shownFor([1]), shownFor([2])]).toEqual([0, 1, 1])
  })
})

describe('building outlines', () => {
  it('unpacks corner steps and closes the ring', () => {
    expect(outlineOf({ r: [103850000, 1300000, 2, 0, -2, -1] })).toEqual([[103.85, 1.3], [103.850002, 1.3], [103.85, 1.299999], [103.85, 1.3]])
  })
})

describe('wave 1 honesty, strict scoping, tenure, comps, peers and areas', () => {
  it('never falls back to latest values when year is requested before trends load or out of range (S1-01)', () => {
    const unloaded = evaluate({ ...city, trends: undefined }, state({ measure: 'psf', year: 2024 }))
    expect(unloaded.yearIndex).toBeNull()
    expect(unloaded.values.every((v) => v == null)).toBe(true)
    expect(unloaded.shown.some(Boolean)).toBe(false)

    const outOfRange = evaluate(city, state({ measure: 'psf', year: 1999 }))
    expect(outOfRange.yearIndex).toBeNull()
    expect(outOfRange.values.every((v) => v == null)).toBe(true)
  })

  it('excludes non-member HDB blocks from station, match and blank when flat type is active (S1-02)', () => {
    const t = city.flats!.by_type['4 ROOM']
    const members = new Set(t.homes)
    const nonMemberHdb = index.homes.cls.findIndex((c, i) => c === 0 && !members.has(i))
    expect(nonMemberHdb).toBeGreaterThanOrEqual(0)

    const stRes = evaluate(city, state({ flat: '4 ROOM', measure: 'station' }))
    expect(stRes.pool[nonMemberHdb]).toBe(0)
    expect(stRes.shown[nonMemberHdb]).toBe(0)
    expect(stRes.blank[nonMemberHdb]).toBe(0)

    const psfRes = evaluate(city, state({ flat: '4 ROOM', measure: 'psf' }))
    expect(psfRes.blank[nonMemberHdb]).toBe(0)

    const loadingRes = evaluate({ ...city, flats: undefined }, state({ flat: '4 ROOM', measure: 'station' }))
    expect(loadingRes.shown.some(Boolean)).toBe(false)
    expect(loadingRes.blank.some(Boolean)).toBe(false)
  })

  it('evaluates ranges.n against the active year sample count (S1-03)', () => {
    const yi = city.trends!.years.indexOf(2024)
    const r = evaluate(city, state({ measure: 'psf', year: 2024, ranges: { n: [3, null] } }))
    index.homes.id.forEach((_, i) => {
      const yrN = city.trends!.psf_n[yi][i] ?? 0
      if (r.shown[i]) expect(yrN).toBeGreaterThanOrEqual(3)
    })
  })

  it('scopes dataAge and measureDataset across all 4 markets for yield and by active class (S1-04)', () => {
    const m = {
      end_month: { sale_hdb: 24319, sale_private: 24319, rent_hdb: 24318, rent_private: 24319 },
      expected_by: { sale_hdb: '2026-09-30', sale_private: '2026-09-30', rent_hdb: '2026-07-31', rent_private: '2026-09-30' },
    }
    const yldAge = dataAge(m, 'sale', '2026-08-01', 'yld')
    expect(yldAge.late).toBe(true)
    expect(yldAge.dataset).toBe('hdb_rentals')
    expect(yldAge.text).toMatch(/HDB rentals out of date/)

    const privOnly = dataAge(m, 'sale', '2026-08-01', 'psf', [1])
    expect(privOnly.late).toBe(false)
    expect(privOnly.dataset).toBe('ura_sales')

    expect(measureDataset('psf', 'sale', [1], null)).toBe('ura_sales')
    expect(measureDataset('psf', 'sale', [0], null)).toBe('hdb_resale')
    expect(measureDataset('rent', 'rent', [1], null)).toBe('ura_rentals')
    expect(measureDataset('rent', 'rent', [0], null)).toBe('hdb_rentals')
  })

  it('scopes histogram/colour scale quantiles to active classes (S1-07)', () => {
    const allScale = evaluate(city, state({ measure: 'psf' })).scale
    const hdbScale = evaluate(city, state({ measure: 'psf', classes: [0] })).scale
    const condoScale = evaluate(city, state({ measure: 'psf', classes: [1] })).scale
    expect(hdbScale.hi).toBeLessThan(condoScale.hi)
    expect(hdbScale).not.toBe(allScale)
  })

  it('filters freehold/999-yr vs finite leasehold and excludes unknown tenure (S2)', () => {
    const d = small(4, { psf: [500, 600, 700, 800], lease_end: [0, 9999, 2076, null] })
    expect(shown(d, { tenure: 'fh' })).toEqual(['h0', 'h1'])
    expect(shown(d, { tenure: 'lh' })).toEqual(['h2'])
  })

  it('preserves value_for_money on failed-location homes while still withholding location signals (S2-01)', () => {
    const i = at('misplaced-residences')
    const vfmIdx = city.signals!.dims.findIndex((d) => d.code === 'value_for_money')
    expect(vfmIdx).toBeGreaterThanOrEqual(0)
    const vfmVal = city.signals!.scores[vfmIdx][i]
    const scores = matchScores(city, { value_for_money: 60 }, [{ name: 'Work', lat: 1.33, lon: 103.85, weight: 40 }])
    const parts = matchParts(city, i, { value_for_money: 60, train_station: 40 }, [{ name: 'Work', lat: 1.33, lon: 103.85, weight: 40 }])
    if (vfmVal != null) {
      expect(scores[i]).toBeCloseTo(vfmVal, 6)
      expect(parts.map((p) => p.key)).toEqual(['dim:value_for_money'])
    } else {
      expect(scores[i]).toBeNull()
    }
  })

  it('computes exact O(N) merge median for mixed adequate and thin homes', () => {
    const d = small(6, { psf: [100, 500, 200, 400, 300, 600], sale_n: [5, 1, 5, 2, 5, 1] })
    for (const reverse of [false, true]) {
      const s = summarise(d, evaluate(d, state({ reverse })), null)
      const exact = median(Float64Array.from(s.ranked, (i) => d.homes.psf[i]!).sort())
      expect(s.median).toBe(exact)
    }
  })

  it('finds deterministic nearby comparable homes within 1.5 km (S5)', () => {
    const i = at('cedar-heights')
    const comps = findComps(city, i, state())
    expect(comps.length).toBeGreaterThan(0)
    for (const c of comps) {
      expect(c.index).not.toBe(i)
      expect(c.distanceM).toBeLessThanOrEqual(1500)
      expect(index.homes.cls[c.index]).not.toBe(0)
      expect(index.homes.loc[c.index]).not.toBe(2)
    }
    expect(findComps(city, at('misplaced-residences'), state())).toEqual([])
  })

  it('computes same-area peer median trend and area summaries from loaded data (M3, P4)', () => {
    const peer = peerTrend(city, at('cedar-heights'), 'psf', null)
    expect(peer).not.toBeNull()
    expect(peer!.peerCount).toBeGreaterThanOrEqual(3)
    expect(peer!.values.some((v) => v != null)).toBe(true)

    const areasList = allAreas(city)
    expect(areasList.length).toBeGreaterThan(0)
    const sum = summariseArea(city, areasList[0], state())
    expect(sum.total).toBeGreaterThan(0)
    const tr = areaTrend(city, areasList[0], 'psf', null)
    expect(tr?.values.length).toBe(city.trends!.years.length)
  })

  it('propagates flat-type chg_n0/chg_n1/chg_mix when present and stays null on legacy payloads', () => {
    const t = city.flats!.by_type['4 ROOM'], targetIdx = t.homes[0]
    const live = figures(city, '4 ROOM')
    expect([live.chg_n0[targetIdx], live.chg_n1[targetIdx], live.chg_mix[targetIdx]]).toEqual([
      t.chg_n0![0], t.chg_n1![0], t.chg_mix![0],
    ])
    const { chg_n0: _n0, chg_n1: _n1, chg_mix: _mx, ...legacyFlat } = t
    void _n0; void _n1; void _mx
    const legacy = figures({
      ...city,
      flats: { ...city.flats!, by_type: { ...city.flats!.by_type, '4 ROOM': legacyFlat } },
    }, '4 ROOM')
    expect([legacy.chg_n0[targetIdx], legacy.chg_n1[targetIdx], legacy.chg_mix[targetIdx]]).toEqual([null, null, null])
    const enriched = {
      ...city,
      flats: {
        ...city.flats!,
        by_type: {
          ...city.flats!.by_type,
          '4 ROOM': { ...t, chg_n0: t.homes.map(() => 4), chg_n1: t.homes.map(() => 6), chg_mix: t.homes.map(() => 1) },
        },
      },
    }
    const f = figures(enriched, '4 ROOM')
    expect([f.chg_n0[targetIdx], f.chg_n1[targetIdx], f.chg_mix[targetIdx]]).toEqual([4, 6, 1])
  })

  it('scopes makeScale strictly to flat-type members on station/match and excludes failed locations from area summaries', () => {
    const t = city.flats!.by_type['4 ROOM'], members = new Set(t.homes)
    const farNonMember = index.homes.id.findIndex((_, i) => !members.has(i) && index.homes.loc[i] !== 2)
    const tweaked = { ...city, homes: { ...index.homes, station_m: index.homes.station_m.map((v, i) => (i === farNonMember ? 99999 : v)) } }
    const r = evaluate(tweaked, state({ flat: '4 ROOM', measure: 'station' }))
    expect(r.scale.hi).toBeLessThan(99999)
    expect(evaluate({ ...tweaked, flats: undefined }, state({ flat: '4 ROOM', measure: 'station' })).scale).toEqual({ steps: [], lo: 0, hi: 1 })

    const misplaced = at('misplaced-residences'), areaName = index.homes.area[misplaced]
    const locatedInArea = index.homes.id.filter((_, i) => index.homes.area[i] === areaName && index.homes.loc[i] !== 2).length
    expect(summariseArea(city, areaName, state()).total).toBe(locatedInArea)
    const flatSum = summariseArea(city, areaName, state({ flat: '4 ROOM' }))
    expect(flatSum.priv).toBe(0)
    expect(flatSum.total).toBe(index.homes.id.filter((_, i) => index.homes.area[i] === areaName && index.homes.loc[i] !== 2 && members.has(i) && index.homes.cls[i] === 0).length)
  })

  it('excludes failed-location homes from peerTrend (REQ-property-map-explorer-017)', () => {
    // 2 located peers + 1 failed-location peer in same area must NOT meet the >=3 peer threshold.
    const d2 = {
      ...small(3, { area: ['T1', 'T1', 'T1'], cls: [1, 1, 1], loc: [0, 0, 2] }),
      trends: {
        version: 1,
        years: [2024, 2025],
        first_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        last_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        psf: [[1000, 1200, 999999], [1100, 1300, 999999]],
        psf_n: [[5, 5, 5], [5, 5, 5]],
        rent: [[null, null, null], [null, null, null]],
        rent_n: [[0, 0, 0], [0, 0, 0]],
      },
    }
    expect(peerTrend(d2, 0, 'psf', null)).toBeNull()

    // 3 located peers + 1 failed-location extreme outlier: outlier must be excluded from count & median.
    const d4 = {
      ...small(4, { area: ['T1', 'T1', 'T1', 'T1'], cls: [1, 1, 1, 1], loc: [0, 0, 0, 2] }),
      trends: {
        version: 1,
        years: [2024, 2025],
        first_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        last_month: { sale_hdb: null, sale_private: null, rent_hdb: null, rent_private: null },
        psf: [[1000, 1200, 1400, 999999], [1100, 1300, 1500, 999999]],
        psf_n: [[5, 5, 5, 5], [5, 5, 5, 5]],
        rent: [[null, null, null, null], [null, null, null, null]],
        rent_n: [[0, 0, 0, 0], [0, 0, 0, 0]],
      },
    }
    const peer = peerTrend(d4, 0, 'psf', null)
    expect(peer).not.toBeNull()
    expect(peer!.peerCount).toBe(3)
    expect(peer!.values).toEqual([1200, 1300])
    expect(peer!.counts).toEqual([3, 3])
  })

  it('handles remaining lease measure cleanly without freehold crushing leasehold bars (M2)', () => {
    const d = small(8, {
      lease_end: [2070, 2080, 2090, 2100, 2115, 2124, 0, 9999], // 44..98 yrs + Freehold + 999-yr
      sale_n: [1, 5, 5, 5, 5, 5, 1, 5],
    })
    const r = evaluate(d, state({ measure: 'lease' }))
    expect(r.values).toEqual([44, 54, 64, 74, 89, 98, 1000, 999])
    // Scale must NOT jump to 999/1000 and crush 44-98 yr leasehold homes.
    expect(r.scale.lo).toBeGreaterThanOrEqual(44)
    expect(r.scale.hi).toBeLessThanOrEqual(120)
    // Freehold and 999-yr land strictly in the distinct top colour bucket above all leasehold homes.
    const topBucket = r.scale.steps.length
    expect(bucket(r.scale, 1000)).toBe(topBucket)
    expect(bucket(r.scale, 999)).toBe(topBucket)
    expect(bucket(r.scale, 98)).toBeLessThan(topBucket)
    expect(bucket(r.scale, 44)).toBe(0)
    // Lease is a property attribute, never marked thin or demoted for low sale counts.
    expect(isThin(r, 0)).toBe(false)
    expect(isThin(r, 6)).toBe(false)
    const sum = summarise(d, r, null)
    // Highest-first: Freehold (6), 999-yr (7), 98 yrs (5), ..., 44 yrs (0).
    expect(sum.ranked).toEqual([6, 7, 5, 4, 3, 2, 1, 0])
    expect(sum.above).toBe(2)
    // Final bar is reserved exclusively for Freehold/999-yr (never mixes finite leases into bar 41).
    expect(sum.leaseSplit).toBe(true)
    expect(sum.bars[BARS - 1].total).toBe(2)
    expect(sum.bars.slice(0, BARS - 1).reduce((a, b) => a + b.total, 0)).toBe(6)

    // HDB-only pool (zero Freehold) with a top-2% tail above 98th-percentile scale.hi:
    // summary.above > 0 MUST NOT flip leaseSplit true (prevents false "Freehold" label & 0-home brush).
    const hdbPool = small(100, {
      cls: new Array(100).fill(0),
      lease_end: Array.from({ length: 100 }, (_, k) => (k < 99 ? 2070 + Math.floor(k / 3) : 2124)),
    })
    const hdbRes = evaluate(hdbPool, state({ measure: 'lease', classes: [0] }))
    const hdbSum = summarise(hdbPool, hdbRes, null)
    expect(hdbSum.above).toBeGreaterThan(0)
    expect(hdbSum.leaseSplit).toBe(false)
    expect(histogramBrushRange(0.98, 0.998, hdbRes.scale, hdbSum.leaseSplit)?.[0]).toBeLessThan(900)

    // Brushing only the Freehold bar returns [900, null] (selects Freehold/999-yr, never 0 homes).
    const fhBrush = histogramBrushRange(0.98, 0.998, r.scale, true)
    expect(fhBrush).toEqual([900, null])
    expect(shown(d, { measure: 'lease', ranges: { lease: fhBrush! } })).toEqual(['h6', 'h7'])
    // Brushing from a finite lower bound through the Freehold bar leaves upper bound open.
    const throughFh = histogramBrushRange(0.5, 0.99, r.scale, true)
    expect(throughFh?.[0]).toBeGreaterThan(r.scale.lo)
    expect(throughFh?.[1]).toBeNull()
    // Brushing strictly inside finite bars excludes Freehold.
    const finOnly = histogramBrushRange(0.1, 0.7, r.scale, true)
    expect(finOnly?.[1]).not.toBeNull()
    expect(finOnly![1]!).toBeLessThan(r.scale.hi)

    // 199-yr finite lease (174 yrs remaining) stays strictly below Freehold bucket (no 120-yr cap bug).
    const longFin = small(4, { lease_end: [2080, 2110, 2200, 0] }) // 54, 84, 174, Freehold
    const lr = evaluate(longFin, state({ measure: 'lease' }))
    expect(lr.values).toEqual([54, 84, 174, 1000])
    expect(lr.scale.hi).toBeGreaterThanOrEqual(lr.scale.steps.at(-1)!)
    expect(bucket(lr.scale, 174)).toBeLessThan(lr.scale.steps.length)
    expect(bucket(lr.scale, 1000)).toBe(lr.scale.steps.length)

    // fitSpan ignores Freehold 1000 outlier when finite leasehold homes exist.
    const fitted = fitSpan(r, sum.ranked)
    expect(fitted).not.toBeNull()
    expect(fitted![1]).toBeLessThan(120)

    // Even-count median across 1 leasehold (70 yrs) + 1 freehold (1000) must NOT fabricate 535 yrs.
    const pair = small(2, { lease_end: [2096, 0] })
    const pairRes = evaluate(pair, state({ measure: 'lease' }))
    expect(summarise(pair, pairRes, null).median).toBe(70)
    expect(areas(pair, pairRes, 11)[0]?.value).toBe(70)

    // Freehold-only filter stays valid without crashing.
    const fhOnly = small(2, { lease_end: [0, 9999] })
    const fhRes = evaluate(fhOnly, state({ measure: 'lease', tenure: 'fh' }))
    expect(fhRes.scale.lo).toBe(999)
    expect(bucket(fhRes.scale, 1000)).toBeLessThanOrEqual(fhRes.scale.steps.length)
  })
})
