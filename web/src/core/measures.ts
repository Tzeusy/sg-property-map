import type { Context, Measure } from './types'

export interface MeasureInfo {
  key: Measure
  label: string
  unit: string
  /** Shown on request: how it is worked out, its period and its limits. */
  about: string
  /** Catalog entry holding the evidence. */
  dataset: { sale: string; rent: string }
  /** Listed lowest first unless reversed. */
  lowFirst: boolean
  yearly: boolean
}

const WINDOW = 'Median of the latest 12 months, or 36 months when there are fewer than three transactions.'
const M: Record<Measure, MeasureInfo> = {
  psf: { key: 'psf', label: 'Price per sq ft', unit: '', about: `${WINDOW} HDB blocks can mix flat types.`, dataset: { sale: 'hdb_resale', rent: 'hdb_resale' }, lowFirst: true, yearly: true },
  price: { key: 'price', label: 'Typical price', unit: '', about: `${WINDOW} It reflects the sizes that happened to sell.`, dataset: { sale: 'ura_sales', rent: 'ura_sales' }, lowFirst: true, yearly: false },
  chg: { key: 'chg', label: '12-month change', unit: '', about: 'Median price per sq ft in the latest 12 months against the 12 before. Needs three sales in each.', dataset: { sale: 'homes', rent: 'homes' }, lowFirst: false, yearly: false },
  yld: { key: 'yld', label: 'Gross yield', unit: 'a year', about: 'A year of median rent divided by median sale price, both per sq ft for private homes and within one flat type for HDB. Needs three sales and three rentals. Private rents use floor-area bands, so this is an estimate.', dataset: { sale: 'homes', rent: 'homes' }, lowFirst: false, yearly: false },
  lease: { key: 'lease', label: 'Remaining lease', unit: 'yrs', about: 'Years remaining on the lease as of the data date. Freehold and 999-year leases sit at the top of the scale and are labelled separately; unknown tenure is left uncoloured.', dataset: { sale: 'homes', rent: 'homes' }, lowFirst: false, yearly: false },
  psf_yr: { key: 'psf_yr', label: 'PSF / lease yr', unit: 'per sq ft / yr', about: 'Sale price per sq ft divided by remaining leasehold years as of the data date. Finite leasehold homes only; freehold and 999-year leases are excluded. Lower means less paid per remaining year.', dataset: { sale: 'hdb_resale', rent: 'hdb_resale' }, lowFirst: true, yearly: false },
  station: { key: 'station', label: 'Distance to station', unit: 'straight line', about: 'Straight-line distance to the nearest MRT or LRT station. Walking is longer.', dataset: { sale: 'train_stations', rent: 'train_stations' }, lowFirst: true, yearly: false },
  match: { key: 'match', label: 'Your match', unit: 'out of 100', about: 'Weighted average of the priorities you set. It is a personal ranking, not a valuation.', dataset: { sale: 'home_signals', rent: 'home_signals' }, lowFirst: false, yearly: false },
  rent: { key: 'rent', label: 'Monthly rent', unit: '', about: `${WINDOW} It reflects the sizes that happened to be let.`, dataset: { sale: 'hdb_rentals', rent: 'hdb_rentals' }, lowFirst: true, yearly: true },
  rpsf: { key: 'rpsf', label: 'Rent per sq ft', unit: 'a month', about: `${WINDOW} Private homes only. The source gives floor area as a band, so this is an estimate.`, dataset: { sale: 'ura_rentals', rent: 'ura_rentals' }, lowFirst: true, yearly: false },
}

export const MEASURES: Record<Context, MeasureInfo[]> = {
  sale: [M.psf, M.price, M.chg, M.yld, M.lease, M.psf_yr, M.station, M.match],
  rent: [M.rent, M.rpsf, M.yld, M.station, M.match],
}
export const measureInfo = (key: Measure) => M[key]
export const hasMeasure = (ctx: Context, key: string): key is Measure => MEASURES[ctx].some((m) => m.key === key)

/** Resolves the catalog dataset for the active measure and class filters. */
export function measureDataset(measure: Measure, ctx: Context, classes: number[], flat: string | null): string {
  const hdbOnly = flat != null || (classes.length === 1 && classes[0] === 0)
  const privOnly = flat == null && classes.length > 0 && !classes.includes(0)
  if (measure === 'psf' || measure === 'price' || measure === 'psf_yr') {
    if (privOnly) return 'ura_sales'
    if (hdbOnly) return 'hdb_resale'
  }
  if (measure === 'rent') {
    if (privOnly) return 'ura_rentals'
    if (hdbOnly) return 'hdb_rentals'
  }
  return M[measure].dataset[ctx]
}
