import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'
import { describe, expect, it } from 'vitest'
import { contextChange, toggleCompare } from '../src/core/app'
import { pick, toCsv } from '../src/core/csv'
import { dated, distance, formatValue, leaseText, money, month, shortLease, sizeBandText } from '../src/core/format'
import { checkIndex, openData, readJson, UnsupportedProduct } from '../src/core/load'
import { buildSearch } from '../src/core/search'
import type { CatalogDataset, HomeIndex } from '../src/core/types'
import { parseAmount, showAmount } from '../src/ui/numbers'
import { index, manifest, state } from './helpers'

describe('search, REQ-property-map-explorer-011', () => {
  const search = buildSearch(index), first = (q: string) => search(q)[0]?.label
  it('forgives case, punctuation and abbreviations', () => {
    expect(first('101 SAMPLE LORONG 1')).toBe('101 Sample Lor 1')
    expect(first('blk 101, sample lor 1')).toBe('101 Sample Lor 1')
    expect(search('ced')[0].label).toBe('Cedar Heights')
    expect(search('CEDAR height')[0].label).toMatch(/Cedar/)
  })
  it('finds HDB blocks by the name of their estate', () => {
    for (const q of ['lantern @ sample', 'the lantern@sam', 'Lantern at Sample']) expect(search(q)[0], q).toMatchObject({ kind: 'home', detail: expect.stringContaining('The Lantern@Sample') as string })
  })
  it('does not confuse block numbers', () => expect(search('10 sample').map((h) => h.label).filter((l) => /^10\d/.test(l))).toEqual([]))
  it('finds homes whose location failed', () => expect(first('misplaced')).toBe('Misplaced Residences'))
  it('finds stations', () => expect(search(index.stations[0].name).some((h) => h.kind === 'station')).toBe(true))
  it('finds towns and URA postal districts as area hits with view bounds (S1-11, P4)', () => {
    const areaHit = search('D12').find((h) => h.kind === 'area')
    expect(areaHit).toBeDefined()
    expect(areaHit!.label).toBe('D12')
    expect(areaHit!.view?.zoom).toBeGreaterThanOrEqual(12.6)
    expect(search('Balestier').some((h) => h.kind === 'area' && h.label === 'D12')).toBe(true)
  })
})
describe('context change, REQ-property-map-explorer-002', () => {
  it('keeps shared filters and drops price ones', () =>
    expect(contextChange(state({ measure: 'price', ranges: { price: [1, 2], station: [null, 500] } }), 'rent', {})).toEqual({ measure: 'rent', ranges: { station: [null, 500] }, reverse: false }))
  it('keeps a measure both have', () => expect(contextChange(state({ measure: 'yld' }), 'rent', {}).measure).toBe('yld'))
})
it('refuses a fifth home, REQ-property-map-explorer-012', () => {
  const compare = ['a', 'b', 'c', 'd']
  expect(toggleCompare(state({ compare }), 'e')).toEqual({ compare, full: true })
  expect(toggleCompare(state({ compare }), 'b').compare).toEqual(['a', 'c', 'd'])
})
describe('values', () => {
  it('read one way everywhere', () => {
    expect([money(1_250_000), money(540_000), money(9_800)]).toEqual(['$1.25M', '$540k', '$9,800'])
    expect([formatValue('chg', -0.052), formatValue('yld', 0.0334), formatValue('station', 1234), formatValue('psf', null)]).toEqual(['−5.2%', '3.3%', '1.2 km', '–'])
    expect(month(24318)).toBe('Jul 2026')
  })
  it('state tenure, REQ-property-map-explorer-007', () => expect([leaseText(0, 2026), leaseText(9999, 2026), leaseText(2076, 2026), leaseText(null, 2026)]).toEqual(['Freehold', '999-year lease', '50 years of lease left', null]))
  it('accept what people type, REQ-property-map-explorer-004', () => {
    expect([parseAmount('$850k', 'price'), parseAmount('1.2m', 'price'), parseAmount('4%', 'yld'), parseAmount('1.2 km', 'station'), parseAmount('', 'psf'), parseAmount('abc', 'psf')]).toEqual([850000, 1200000, 0.04, 1200, null, undefined])
    for (const [k, v] of [['price', 1_250_000], ['yld', 0.035], ['chg', -0.05], ['rpsf', 4.25], ['station', 800]] as const) expect(parseAmount(showAmount(v, k), k)).toBeCloseTo(v, 6)
  })
  it('handles formatting boundaries and rejects inapplicable unit suffixes (S1-06, S2-07)', () => {
    expect(money(999_600)).toBe('$1.00M')
    expect(money(999_400)).toBe('$999k')
    expect(distance(996)).toBe('1.0 km')
    expect(distance(994)).toBe('990 m')
    expect(formatValue('chg', -0.0002)).toBe('0.0%')
    expect(formatValue('chg', 0.0002)).toBe('0.0%')
    expect(formatValue('psf', Infinity)).toBe('–')
    expect(formatValue('price', -Infinity)).toBe('–')
    expect(leaseText(2027, 2026)).toBe('1 year of lease left')
    expect(shortLease(2027, 2026)).toBe('1 yr left')
    expect(shortLease(0, 2026)).toBe('Freehold')
    expect(dated('2026-07')).toBe('Jul 2026')
    expect(dated('2026-07-21')).toBe('21 Jul 2026')
    expect([sizeBandText(1076, 0), sizeBandText(1076, 1), sizeBandText(3229, 2), sizeBandText(1076, 3), sizeBandText(null, 3)]).toEqual(['1,076', 'about 1,076', 'over 3,229', 'up to 1,076', '–'])
    expect(parseAmount('1.2 km', 'price')).toBeUndefined()
    expect(parseAmount('5%', 'price')).toBeUndefined()
    expect(parseAmount('$500', 'station')).toBeUndefined()
    expect(parseAmount('500 sqft', 'station')).toBeUndefined()
    expect(parseAmount('50 yrs', 'price')).toBeUndefined()
    expect(parseAmount('1000 sqft', 'area')).toBe(1000)
    expect(parseAmount('50 yrs', 'lease')).toBe(50)
  })
})
describe('loading', () => {
  const reply = (body: unknown, zip = false) => new Response(zip ? gzipSync(JSON.stringify(body)) : JSON.stringify(body))
  it('reads files whether or not the host unpacked them', async () => {
    expect(await readJson(reply({ a: 1 }))).toEqual({ a: 1 })
    expect(await readJson(reply({ a: 1 }, true))).toEqual({ a: 1 })
  })
  it('refuses misaligned prices, REQ-property-map-explorer-016', () => {
    const bad: HomeIndex = { ...index, homes: { ...index.homes, psf: index.homes.psf.slice(1) } }
    expect(() => checkIndex(bad)).toThrow(/psf/)
    expect(() => checkIndex(index)).not.toThrow()
  })
  it('asks once per file, and again after a failure, REQ-property-map-responsiveness-005', async () => {
    let calls = 0, fail = true
    const get = (async (url: string) => {
      if (url.endsWith('manifest.json')) return reply(manifest)
      calls++
      return fail ? new Response('', { status: 500 }) : reply({ 0: { m: [1] } })
    }) as unknown as typeof fetch
    const loader = await openData('http://x/', {}, get)
    await expect(loader.transactions(0)).rejects.toThrow('500')
    fail = false
    await Promise.all([loader.transactions(0), loader.transactions(0)])
    await loader.transactions(0)
    expect(calls).toBe(2)
  })
  it('rejects contracts it does not know', async () => {
    const get = (async () => reply({ ...manifest, schema: 2 })) as unknown as typeof fetch
    await expect(openData('http://x/', {}, get)).rejects.toThrow(UnsupportedProduct)
  })
  it('annotates JSON parse errors with URL, validates shapes, checks shard integrity and reads optional primary_schools (S2-05, M1)', async () => {
    const badRes = new Response('{not-json', { status: 200 })
    Object.defineProperty(badRes, 'url', { value: 'http://x/bad.json' })
    await expect(readJson(badRes)).rejects.toThrow(/bad\.json/)

    const mWithSchools = { ...manifest, products: { ...manifest.products, primary_schools: { path: 'schools.json', version: 1 } } }
    const get = (async (url: string) => {
      if (url.endsWith('manifest.json')) return reply(mWithSchools)
      if (url.includes('signals')) return reply({ dims: [{ code: 'a', name: 'A', tip: '' }], scores: [] })
      if (url.includes('schools.json')) return reply({ version: 1, name: ['Nanyang Primary'], lat: [1.321], lon: [103.808] })
      if (url.includes('/tx/')) return reply({ 1: { m: [1] } })
      return reply({})
    }) as unknown as typeof fetch
    const loader = await openData('http://x/', {}, get)
    await expect(loader.signals()).rejects.toThrow(/Malformed home_signals/)
    await expect(loader.transactions(0)).rejects.toThrow(/missing home 0/)
    expect(loader.has('primary_schools')).toBe(true)
    expect((await loader.primarySchools()).schools).toEqual([{ name: 'Nanyang Primary', lat: 1.321, lon: 103.808 }])
  })
})
describe('catalog rows, REQ-property-map-data-catalog-002', () => {
  const d = { label: 'Sales', sources: [{ label: 'HDB', url: 'https://x' }], date: '2026-07', row_count: 9, fields: [{ key: 'n', label: 'Name', type: 'text', unit: null, def: '', derived: false }] } as unknown as CatalogDataset
  it('export every match with its source, safe to open in a spreadsheet', () => {
    const csv = toCsv(d, ['n', 'v'], [['=1+1', -5], ['a "b", c', null]], 'x')
    expect(csv.split('\r\n')).toEqual(['Dataset,Sales', 'Source,HDB https://x', 'Data date,2026-07', 'Rows,"2 of 9, matching: x"', '', 'Name,v', "'=1+1,-5", '"a ""b"", c",'])
  })
  it('search and sort with missing values last', () => {
    const rows = [['b', null], ['a', 2], ['ab', 10]]
    expect(pick(rows, { text: 'A', sort: 1, down: true })).toEqual([['ab', 10], ['a', 2]])
    for (const down of [true, false]) expect(pick(rows, { text: '', sort: 1, down }).at(-1)).toEqual(['b', null])
  })
  it('hardens CSV formula escaping, records note/revision and sorts naturally (S3-05)', () => {
    const withNote = { ...d, note: 'Estimated bands.' } as CatalogDataset
    const csv = toCsv(withNote, ['n', 'v'], [[' =1+1', 1], ['\t-cmd', 2], ['  @SUM(A1)', 3]], '', 'rev-abc123')
    expect(csv).toContain('Revision,rev-abc123')
    expect(csv).toContain('Note,Estimated bands.')
    expect(csv).toContain("' =1+1")
    expect(csv).toContain("'\t-cmd")
    expect(csv).toContain("'  @SUM(A1)")
    expect(pick([['10 Sample'], ['2 Sample'], ['apple'], ['Banana']], { text: '', sort: 0, down: false }).map((r) => r[0])).toEqual(['2 Sample', '10 Sample', 'apple', 'Banana'])
  })
})

describe('WCAG 1.4.11 non-text border contrast (S1-10)', () => {
  const lum = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const contrast = (a: string, b: string) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05) }
  it('meets >= 3:1 contrast for --field-line against --panel in both themes', () => {
    const css = readFileSync(join(import.meta.dirname, '../src/ui/style.css'), 'utf8')
    const blocks = [...css.matchAll(/--panel:\s*(#[0-9a-f]{6});[\s\S]*?--field-line:\s*(#[0-9a-f]{6});/gi)]
    expect(blocks.length).toBe(2)
    for (const [, panel, fieldLine] of blocks) expect(contrast(panel, fieldLine)).toBeGreaterThanOrEqual(3)
  })
})
