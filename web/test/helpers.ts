import { gunzipSync } from 'node:zlib'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { withIds } from '../src/core/load'
import type { Data } from '../src/core/evidence'
import type { HomeIndex, Homes, Manifest, State } from '../src/core/types'
import { defaultState } from '../src/core/address'

export const CITY = join(import.meta.dirname, '../.out/city')
if (!existsSync(join(CITY, 'manifest.json'))) throw new Error('The synthetic city is not built. Run: npm run city')
export const manifest = JSON.parse(readFileSync(join(CITY, 'manifest.json'), 'utf8')) as Manifest
export const productAt = <T>(path: string): T => JSON.parse(gunzipSync(readFileSync(path)).toString()) as T
export const product = <T>(name: string): T => productAt<T>(join(CITY, manifest.products[name].path))
export const index = withIds(product<HomeIndex>('home_index'))
export const city: Data = { homes: index.homes, asOfYear: 2026, trends: product('home_trends'), signals: product('home_signals'), flats: product('home_flat_types') }
export const at = (id: string) => {
  const i = index.homes.id.indexOf(id)
  if (i < 0) throw new Error(`No ${id} in the city`)
  return i
}
export const state = (s: Partial<State> = {}): State => ({ ...defaultState(), ...s })

/** A few homes with chosen values; every other column is empty. */
export function small(n: number, columns: Partial<Homes>): Data {
  const empty = new Proxy({} as Homes, { get: (_, k: string) => (columns as Record<string, unknown>)[k] ?? new Array(n).fill(['cls', 'loc', 'sale_n', 'rent_n'].includes(k) ? 0 : null) })
  const homes = { ...columns } as Homes
  for (const k of Object.keys(index.homes) as (keyof Homes)[]) (homes as unknown as Record<string, unknown>)[k] = empty[k]
  homes.id = Array.from({ length: n }, (_, i) => `h${i}`)
  homes.name = homes.id
  homes.lat = columns.lat ?? new Array(n).fill(1.35)
  homes.lon = columns.lon ?? new Array(n).fill(103.85)
  return { homes, asOfYear: 2026 }
}
