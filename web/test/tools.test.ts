import { execFile } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { VERSIONS } from '../src/core/load'
import { index, manifest, product, productAt } from './helpers'
import type { Catalog, HomeTransactions, Shape } from '../src/core/types'

const WEB = join(import.meta.dirname, '..')
interface Result { ok: boolean; step: string; screenshot: string; failure: { message: string; expected?: string; actual?: unknown } | null; report: { state: { ctx: string }; status: string } }
const probe = (...args: string[]) => new Promise<{ code: number; result: Result }>((done) => {
  execFile(process.execPath, ['tools/probe.mjs', ...args], { cwd: WEB, maxBuffer: 1 << 24 }, (e, out) => done({ code: e ? Number(e.code) : 0, result: JSON.parse(out) as Result }))
})

describe('probe, REQ-property-map-agent-interface-003', () => {
  it('reports success and failure, and runs side by side', async () => {
    const [good, wrong, missing] = await Promise.all([
      probe('--do', 'click:button:Rent', '--expect', 'state.ctx=rent', '--expect', 'status=settled'),
      probe('--expect', 'state.ctx=rent'),
      probe('--do', 'click:button:Nothing'),
    ])
    expect(good).toMatchObject({ code: 0, result: { ok: true, failure: null, report: { state: { ctx: 'rent' }, status: 'settled' } } })
    expect(wrong).toMatchObject({ code: 1, result: { ok: false, step: 'expect state.ctx=rent', failure: { expected: 'rent', actual: 'sale' } } })
    expect(missing).toMatchObject({ code: 1, result: { ok: false, step: 'click:button:Nothing' } })
    const shots = [good, wrong, missing].map((x) => x.result.screenshot)
    expect(new Set(shots).size).toBe(3)
    expect(shots.every((s) => existsSync(s))).toBe(true)
  }, 60000)
})
describe('the synthetic city, REQ-property-map-agent-interface-004', () => {
  it('has every product at the version this app reads', () => {
    for (const [name, version] of Object.entries(VERSIONS)) expect([name, manifest.products[name]?.version]).toEqual([name, version])
  })
  it('covers the cases that matter', () => {
    const h = index.homes, has = (test: (i: number) => boolean) => h.id.some((_, i) => test(i))
    expect(new Set(h.cls)).toEqual(new Set([0, 1, 2, 3]))
    expect(new Set(h.loc)).toEqual(new Set([0, 1, 2]))
    expect(new Set(h.sale_w)).toEqual(new Set([0, 12, 36]))
    expect(has((i) => h.sale_n[i] > 0 && h.sale_n[i] < 3)).toBe(true)
    expect(has((i) => /<b>/i.test(h.name[i]))).toBe(true)
    expect(has((i) => h.lease_end[i] === 0)).toBe(true)
    expect(new Set(product<{ shapes: Shape[] }>('home_footprints').shapes.map((s) => s.i)).size).toBeLessThan(h.id.length)
    expect(Object.values(manifest.expected_by).some((d) => d! < manifest.as_of)).toBe(true)
  })
  it('gives each home its own transactions', () => {
    const p = manifest.products.home_transactions, seen = new Set<string>()
    for (let k = 0; k < p.shards!; k++) {
      const path = join(WEB, '.out/city', p.path.replace('{shard}', String(k)))
      if (existsSync(path)) for (const [i, t] of Object.entries(productAt<Record<string, HomeTransactions>>(path))) {
        expect(Number(i) % p.shards!).toBe(k)
        expect(t.k.filter((x) => x === 0).length).toBeGreaterThanOrEqual(index.homes.sale_n[Number(i)])
        seen.add(i)
      }
    }
    expect(seen.size).toBeGreaterThan(40)
  })
  it('has a catalog entry for every measure’s data', () => {
    const ids = product<Catalog>('catalog').datasets.map((d) => d.id)
    for (const id of readFileSync(join(WEB, 'src/core/measures.ts'), 'utf8').matchAll(/(?:sale|rent): '([a-z_]+)'/g)) expect(ids).toContain(id[1])
  })
})
