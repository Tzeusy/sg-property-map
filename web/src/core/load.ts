import type { Catalog, CatalogPage, Context, FlatTypes, HomeIndex, HomeRentSlices, HomeTransactions, Manifest, NearbyAmenities, NearbyAmenity, PrimarySchool, PrimarySchools, Shape, Signals, Trends, UnitTransactions } from './types'

export const VERSIONS: Record<string, number> = {
  home_index: 1, home_signals: 1, home_trends: 1, home_transactions: 1, home_flat_types: 1, home_footprints: 2, transit: 1, catalog: 1,
}
const OPTIONAL_VERSIONS: Record<string, number> = { primary_schools: 1, nearby_amenities: 1, home_rent_slices: 1, home_unit_sale: 1, home_unit_rent: 1 }
const FETCH_TIMEOUT_MS = 20_000
export class UnsupportedProduct extends Error {}

export interface Loader {
  manifest: Manifest
  url: (path: string) => string
  has: (name: string) => boolean
  index: () => Promise<HomeIndex>
  signals: () => Promise<Signals>
  trends: () => Promise<Trends>
  flats: () => Promise<FlatTypes>
  footprints: () => Promise<{ shapes: Shape[] }>
  transit: () => Promise<GeoJSON.FeatureCollection>
  catalog: () => Promise<Catalog>
  page: (path: string) => Promise<CatalogPage>
  transactions: (home: number) => Promise<HomeTransactions>
  primarySchools: () => Promise<PrimarySchools>
  nearbyAmenities: () => Promise<NearbyAmenities | null>
  rentSlices: () => Promise<HomeRentSlices | null>
  unitTransactions: (ctx: Context) => Promise<UnitTransactions | null>
}
export interface Hooks {
  onRequest?: (kind: string) => void
  onSettled?: (kind: string, ok: boolean) => void
}

export async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(`${response.status} for ${response.url}`)
  const bytes = new Uint8Array(await response.arrayBuffer())
  try {
    // Some hosts decode .gz files in transit and some do not, so look at the bytes.
    if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) return JSON.parse(new TextDecoder().decode(bytes)) as T
    const text = new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')))
    return (await text.json()) as T
  } catch (e) {
    throw new Error(`Invalid JSON for ${response.url || 'response'}: ${e instanceof Error ? e.message : String(e)}`)
  }
}

function bad(name: string): never { throw new Error(`Malformed ${name} product.`) }
function checkSignals(v: Signals): Signals {
  if (!v || !Array.isArray(v.dims) || !Array.isArray(v.scores) || v.scores.length !== v.dims.length) bad('home_signals')
  return v
}
function checkTrends(v: Trends): Trends {
  if (!v || !Array.isArray(v.years) || !Array.isArray(v.psf) || !Array.isArray(v.rent) || v.psf.length !== v.years.length || v.rent.length !== v.years.length) bad('home_trends')
  return v
}
function checkFlats(v: FlatTypes): FlatTypes {
  if (!v || !Array.isArray(v.types) || !v.by_type || typeof v.by_type !== 'object') bad('home_flat_types')
  return v
}
function checkFootprints(v: { shapes: Shape[] }): { shapes: Shape[] } {
  if (!v || !Array.isArray(v.shapes)) bad('home_footprints')
  return v
}
function checkCatalog(v: Catalog): Catalog {
  if (!v || !Array.isArray(v.groups) || !Array.isArray(v.datasets)) bad('catalog')
  return v
}
function checkPage(v: CatalogPage): CatalogPage {
  if (!v || !Array.isArray(v.columns) || !Array.isArray(v.rows)) throw new Error('Malformed catalog page.')
  return v
}
function normalisePrimarySchools(raw: unknown): PrimarySchools {
  if (!raw || typeof raw !== 'object') bad('primary_schools')
  const obj = raw as Record<string, unknown>
  if (Array.isArray(obj.schools)) {
    const schools = obj.schools.filter((s): s is PrimarySchool =>
      s != null && typeof s === 'object' && typeof (s as PrimarySchool).name === 'string' && Number.isFinite((s as PrimarySchool).lat) && Number.isFinite((s as PrimarySchool).lon))
    return { version: Number(obj.version ?? 1), schools }
  }
  if (Array.isArray(obj.name) && Array.isArray(obj.lat) && Array.isArray(obj.lon) && obj.name.length === obj.lat.length && obj.name.length === obj.lon.length) {
    const schools: PrimarySchool[] = []
    for (let i = 0; i < obj.name.length; i++) {
      const name = obj.name[i], lat = obj.lat[i], lon = obj.lon[i]
      if (typeof name === 'string' && typeof lat === 'number' && typeof lon === 'number' && Number.isFinite(lat) && Number.isFinite(lon))
        schools.push({ name, lat, lon })
    }
    return { version: Number(obj.version ?? 1), schools }
  }
  bad('primary_schools')
}
function checkAmenities(raw: unknown): NearbyAmenities {
  if (!raw || typeof raw !== 'object' || !Array.isArray((raw as NearbyAmenities).items)) bad('nearby_amenities')
  const items = (raw as NearbyAmenities).items.filter((a): a is NearbyAmenity =>
    a != null && typeof a === 'object' && typeof a.name === 'string' && typeof a.kind === 'string' && Number.isFinite(a.lat) && Number.isFinite(a.lon))
  return { version: Number((raw as NearbyAmenities).version ?? 1), items }
}
function checkRentSlices(raw: unknown): HomeRentSlices {
  const v = raw as HomeRentSlices | null
  if (!v || typeof v !== 'object' || !v.rent_change || !Array.isArray(v.rent_change.rchg) || !v.bedrooms || typeof v.bedrooms !== 'object') bad('home_rent_slices')
  return v
}

export async function openData(base: string, hooks: Hooks = {}, get: typeof fetch = (...a) => fetch(...a)): Promise<Loader> {
  const url = (path: string) => new URL(path, base).href
  const once = new Map<string, Promise<unknown>>()
  const load = <T>(kind: string, path: string, init?: RequestInit): Promise<T> => {
    const known = once.get(path)
    if (known) return known as Promise<T>
    hooks.onRequest?.(kind)
    const timeout = typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function' ? AbortSignal.timeout(FETCH_TIMEOUT_MS) : undefined
    const signal = init?.signal && timeout && typeof AbortSignal.any === 'function' ? AbortSignal.any([init.signal, timeout]) : init?.signal ?? timeout
    const reqInit: RequestInit = { ...init, ...(signal ? { signal } : {}) }
    const p = get(url(path), reqInit).then((r) => readJson<T>(r)).then(
      (v) => { hooks.onSettled?.(kind, true); return v },
      (e: unknown) => { once.delete(path); hooks.onSettled?.(kind, false); throw e },
    )
    once.set(path, p)
    return p
  }
  const manifest = await load<Manifest>('manifest', 'manifest.json', { cache: 'no-cache' })
  if (manifest.schema !== 1 || !manifest.products?.home_index) throw new UnsupportedProduct('This version cannot read the published data.')
  const has = (name: string) => {
    const expected = VERSIONS[name] ?? OPTIONAL_VERSIONS[name]
    return expected != null && manifest.products[name]?.version === expected
  }
  const product = <T>(name: string, validate?: (v: T) => T) => (): Promise<T> => {
    if (!has(name)) return Promise.reject(new UnsupportedProduct(name))
    return load<T>(name, manifest.products[name].path).then((v) => (validate ? validate(v) : v))
  }
  const opt = <T>(name: string, fn: (v: unknown) => T | Promise<T>) => (): Promise<T | null> => (has(name) ? product<unknown>(name)().then(fn) : Promise.resolve(null))
  const index = product<HomeIndex>('home_index')
  return {
    manifest, url, has,
    index: async () => {
      const data = withIds(await index())
      checkIndex(data)
      return data
    },
    signals: product('home_signals', checkSignals),
    trends: product('home_trends', checkTrends),
    flats: product('home_flat_types', checkFlats),
    footprints: product('home_footprints', checkFootprints),
    transit: product('transit'),
    catalog: product('catalog', checkCatalog),
    page: (path) => load<CatalogPage>('catalog_page', `${manifest.revision}/${path}`).then(checkPage),
    primarySchools: () => product<unknown>('primary_schools')().then(normalisePrimarySchools),
    nearbyAmenities: opt('nearby_amenities', checkAmenities),
    rentSlices: opt('home_rent_slices', checkRentSlices),
    unitTransactions: (ctx) => opt(`home_unit_${ctx}`, (v) => import('./unitSlice').then((m) => m.checkUnits(v as UnitTransactions)))(),
    transactions: async (home) => {
      const p = manifest.products.home_transactions
      if (!has('home_transactions')) throw new UnsupportedProduct('home_transactions')
      const shard = await load<Record<string, HomeTransactions>>('home_transactions', p.path.replace('{shard}', String(home % (p.shards ?? 128))))
      if (!shard || typeof shard !== 'object' || Array.isArray(shard)) throw new Error('Malformed home_transactions shard.')
      const key = String(home)
      if (!(key in shard)) throw new Error(`Transactions shard is missing home ${home}.`)
      const entry = shard[key]
      if (!entry || !Array.isArray(entry.m)) throw new Error(`Malformed transactions entry for home ${home}.`)
      return entry
    },
  }
}

export const slug = (name: string) => name.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
/** Ids nearly repeat the names, so the file carries only the exceptions. */
export function withIds(data: HomeIndex): HomeIndex {
  const odd = data.homes.id as unknown
  if (Array.isArray(odd)) return data
  return { ...data, homes: { ...data.homes, id: data.homes.name.map((n, i) => (odd as Record<number, string>)[i] ?? slug(n)) } }
}

/** Misaligned columns would show one home's price on another, so refuse the whole index. */
export function checkIndex(data: HomeIndex): void {
  const n = data.homes?.id?.length
  if (!n) throw new Error('The home index is empty.')
  for (const [key, column] of Object.entries(data.homes))
    if (!Array.isArray(column) || column.length !== n) throw new Error(`Home index column ${key} does not match.`)
}
