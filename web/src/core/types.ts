export type Context = 'sale' | 'rent'
export type Measure = 'psf' | 'price' | 'chg' | 'yld' | 'lease' | 'psf_yr' | 'station' | 'match' | 'rent' | 'rpsf'
export type Tenure = 'fh' | 'lh'
export const LOOKS = ['teal', 'heat', 'violet', 'spectrum', 'ryg'] as const
export type Look = (typeof LOOKS)[number]
export type RangeKey = Measure | 'area' | 'n'
export type Range = [min: number | null, max: number | null]
export type SourceKey = 'sale_hdb' | 'sale_private' | 'rent_hdb' | 'rent_private'
export type N = number | null

export interface ProductEntry { path: string; version: number; bytes?: number; sha256?: string; shards?: number }
export interface Manifest {
  schema: number
  revision: string
  previous_revision: string | null
  as_of: string
  end_month: Record<SourceKey, N>
  expected_by: Record<SourceKey, string | null>
  products: Record<string, ProductEntry>
  basemap: { path: string; bytes: number; sha256: string; source_build: string; bbox: number[] } | null
  fonts: string | null
  counts: Record<string, unknown>
}

export interface Station { name: string; lat: number; lon: number; codes: string[]; lines: string[] }
export interface PrimarySchool { name: string; lat: number; lon: number }
export interface PrimarySchools { version: number; schools: PrimarySchool[] }
export interface NearbyAmenity { name: string; kind: string; lat: number; lon: number }
export interface NearbyAmenities { version: number; items: NearbyAmenity[] }
export interface RentSliceBedroom { i: number[]; rent: N[]; rpsf: N[]; n: number[]; win: number[]; area: N[] }
export interface HomeRentSlices {
  version: number
  rent_change: { rchg: N[]; rchg_n0: number[]; rchg_n1: number[]; rchg_mix: number[] }
  bedrooms: Partial<Record<'1' | '2' | '3' | '4+', RentSliceBedroom>>
}

/** One array per field; position in the array identifies the home within a revision. */
export interface Homes {
  id: string[]; name: string[]; alt: string[]; cls: number[]; area: string[]
  lat: number[]; lon: number[]; loc: number[]; lease_end: N[]
  psf: N[]; price: N[]; sale_n: number[]; sale_w: number[]; sale_area: N[]
  rent: N[]; rent_psf: N[]; rent_n: number[]; rent_w: number[]; rent_area: N[]
  chg: N[]; chg_n0: number[]; chg_n1: number[]; chg_mix: number[]; yld: N[]; mixed: number[]
  station: N[]; station_m: N[]; pri1: N[]; pri2: N[]
}
export interface HomeIndex { version: number; end_month: Record<SourceKey, N>; stations: Station[]; homes: Homes }
export interface Signals { version: number; dims: { code: string; name: string; tip: string }[]; scores: N[][] }
export interface Trends {
  version: number; years: number[]
  first_month: Record<SourceKey, N>; last_month: Record<SourceKey, N>
  psf: N[][]; psf_n: N[][]; rent: N[][]; rent_n: N[][]
}
export interface FlatType {
  homes: number[]; psf: N[]; price: N[]; sale_n: number[]; sale_w: number[]; sale_area: N[]
  rent: N[]; rent_n: number[]; rent_w: number[]; chg: N[]; yld: N[]
  chg_n0?: number[]; chg_n1?: number[]; chg_mix?: number[]
  years: { psf: N[][]; psf_n: N[][]; rent: N[][]; rent_n: N[][] }
}
export interface FlatTypes { version: number; types: string[]; by_type: Record<string, FlatType> }
export interface HomeTransactions { m: number[]; k: number[]; a: number[]; z: N[]; b: number[]; f: string[]; t: string[] }
export interface UnitTransactions {
  version: number; homes: number; types: string[]
  off: number[]; w: number[]; z: number[]; b: number[]; a: number[]; ti: number[]
}

export interface CatalogField { key: string; label: string; type: 'text' | 'number' | 'money' | 'date'; unit: string | null; def: string; derived: boolean }
export interface CatalogDataset {
  id: string; label: string; group: string; description: string; sources: { label: string; url: string }[]
  date: string | null; row_count: number; note: string | null; fields: CatalogField[]
  pages: { path: string; bytes: number; rows: number }[]; kind: 'table' | 'transactions'
}
export interface Catalog { version: number; groups: { id: string; label: string }[]; datasets: CatalogDataset[] }
export interface CatalogPage { columns: string[]; rows: (string | number | null)[][] }

export interface Place { name: string; lat: number; lon: number; weight: number }
export interface View { lat: number; lon: number; zoom: number; pitch: number; bearing: number }

/** Everything that decides what is on screen. The address encodes it; see address.ts. */
export interface State {
  ctx: Context
  measure: Measure
  classes: number[]
  flat: string | null
  tenure: Tenure | null
  ranges: Partial<Record<RangeKey, Range>>
  every: boolean
  reverse: boolean
  year: number | null
  look: Look
  /** Reversed, so low values stand out instead of high ones. */
  flip: boolean
  /** Where a measure's first colour ends and its last begins, when the visitor set them. */
  spans: Partial<Record<Measure, [number, number]>>
  weights: Record<string, number>
  places: Place[]
  sharedPlacesOmitted: boolean
  home: string | null
  compare: string[]
  view: View
  page: 'map' | 'compare' | 'catalog'
  dataset: string | null
}

/** One building or tower part drawn for a home. */
export interface Shape {
  /** The home, and the building's id on the background map. */
  i: number; b: number
  /** Height of the top and, when it does not start at the ground, of the bottom, in metres. */
  h: number; f?: number
  /** Outline in millionths of a degree, longitude first: one corner, then the step to each next. */
  r: number[]
}
export function outlineOf({ r }: Pick<Shape, 'r'>): [number, number][] {
  const ring: [number, number][] = []
  let x = 0, y = 0
  for (let k = 0; k < r.length; k += 2) ring.push([(x += r[k]) / 1e6, (y += r[k + 1]) / 1e6])
  return [...ring, ring[0]]
}
