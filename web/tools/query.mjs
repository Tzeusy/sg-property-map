#!/usr/bin/env node
// Read-only static research query CLI over any published `homes` directory.
// Zero external dependencies (Node 22 stdlib only).
// Usage:
//   node web/tools/query.mjs [screen] --data DIR [filters...]
//   node web/tools/query.mjs home <id-or-name> --data DIR [--flat "4 ROOM"]
//   node web/tools/query.mjs compare <id1,id2,...> --data DIR [--market sale|rent]
//   node web/tools/query.mjs areas <town1,town2,...>|--all --data DIR [filters...]
import { parseArgs } from 'node:util'
import {
  areaBoundLabel,
  buildDeepLink,
  buildProvenance,
  CLASS_BY_KEY,
  CLASS_NAMES,
  count,
  distance,
  explainYield,
  formatAreaSize,
  formatPct,
  formatPsf,
  formatPsfPerLeaseYr,
  formatYield,
  getHomeFlatBreakdown,
  homeFigures,
  leaseLabel,
  leaseYearsLeft,
  LOCATION_NAMES,
  matchesClasses,
  median,
  MIN_SAMPLE,
  money,
  monthLabel,
  nearbyPrimarySchools,
  normalizeFlatType,
  openHomesData,
  psfPerLeaseYear,
  resolveHomeTarget,
  transactionPsf,
  validateSiteUrl,
} from './lib/home-data.mjs'

const SUBCOMMANDS = new Set(['screen', 'home', 'compare', 'areas'])
const FORMATS = new Set(['table', 'markdown', 'json'])
const MARKETS = new Set(['sale', 'rent'])
const TENURES = new Set(['freehold', 'leasehold'])
const SCREEN_SORTS = new Set(['psf', 'psf_yr', 'price', 'rent', 'yield', 'change', 'mrt', 'lease'])
const AREA_SORTS = new Set(['psf', 'psf_yr', 'price', 'rent', 'yield', 'change', 'mrt', 'lease', 'homes', 'tx'])
const LOW_FIRST_SORT = new Set(['psf', 'psf_yr', 'price', 'rent', 'mrt'])

const COMMON_FLAGS = ['help', 'data', 'site-url', 'format']
const FILTER_FLAGS = [
  'market', 'class', 'flat', 'tenure',
  'min-price', 'max-price', 'min-psf', 'max-psf',
  'min-yield', 'max-yield', 'min-lease', 'max-mrt',
  'min-tx', 'min-sale-tx', 'min-rent-tx',
  'sort', 'asc', 'desc', 'limit',
]
const ALLOWED_FLAGS = {
  screen: new Set([...COMMON_FLAGS, ...FILTER_FLAGS, 'town']),
  home: new Set([...COMMON_FLAGS, 'flat', 'limit']),
  compare: new Set([...COMMON_FLAGS, 'market', 'flat']),
  areas: new Set([...COMMON_FLAGS, ...FILTER_FLAGS, 'all']),
}

const USAGE = `Usage:
  query.mjs [screen] --data <dir> [--market sale|rent] [--class hdb|condo|landed|mixed]
            [--town <area1,area2>] [--flat "4 ROOM"] [--tenure freehold|leasehold]
            [--min-price N] [--max-price N] [--min-psf N] [--max-psf N]
            [--min-yield PCT] [--max-yield PCT] [--min-lease YRS] [--max-mrt M]
            [--min-tx N] [--min-sale-tx N] [--min-rent-tx N]
            [--sort psf|psf_yr|price|rent|yield|change|mrt|lease] [--asc|--desc]
            [--limit N] [--site-url URL] [--format table|markdown|json]

  query.mjs home <id-or-name> --data <dir> [--flat "4 ROOM"] [--limit N]
            [--site-url URL] [--format table|markdown|json]

  query.mjs compare <id1,id2,...> --data <dir> [--market sale|rent] [--flat "4 ROOM"]
            [--site-url URL] [--format table|markdown|json]

  query.mjs areas <town1,town2,...>|--all --data <dir> [screen filters...]
            [--sort psf|psf_yr|price|rent|yield|change|mrt|lease|homes|tx] [--asc|--desc]
            [--limit N] [--site-url URL] [--format table|markdown|json]
`

function parseNumberFlag(raw, name, { min = -Infinity, max = Infinity, integer = false } = {}) {
  if (raw === undefined) return null
  const trimmed = String(raw).trim()
  if (!trimmed) throw new Error(`Flag --${name} requires a numeric value`)
  const val = Number(trimmed)
  if (!Number.isFinite(val)) throw new Error(`Flag --${name} must be a finite number (got "${raw}")`)
  if (integer && !Number.isInteger(val)) throw new Error(`Flag --${name} must be an integer (got "${raw}")`)
  if (val < min || val > max) throw new Error(`Flag --${name} out of range (got ${val})`)
  return val
}

function parsePercentFlag(raw, name) {
  if (raw === undefined) return null
  const trimmed = String(raw).trim().replace(/%$/, '')
  if (!trimmed) throw new Error(`Flag --${name} requires a percentage value (e.g. 4.0)`)
  const val = Number(trimmed)
  if (!Number.isFinite(val) || val < 0 || val > 100) {
    throw new Error(`Flag --${name} must be a percentage between 0 and 100 (got "${raw}")`)
  }
  return val / 100
}

function parseListFlag(values) {
  if (!values?.length) return []
  const out = []
  for (const item of values) {
    for (const part of String(item).split(',')) {
      const cleaned = part.trim()
      if (cleaned) out.push(cleaned)
    }
  }
  return out
}

function parseClasses(values) {
  const raw = parseListFlag(values)
  const out = []
  for (const item of raw) {
    const key = item.toLowerCase()
    if (!(key in CLASS_BY_KEY)) {
      throw new Error(`Invalid --class "${item}". Expected one of: hdb, condo, landed, mixed`)
    }
    if (!out.includes(CLASS_BY_KEY[key])) out.push(CLASS_BY_KEY[key])
  }
  return out.sort((a, b) => a - b)
}

function validateRangeOrder(lo, hi, name) {
  if (lo != null && hi != null && lo > hi) {
    throw new Error(`--min-${name} (${lo}) cannot exceed --max-${name} (${hi})`)
  }
}

function passesScreenFilters(dataset, i, filters) {
  const h = dataset.homes
  const fig = homeFigures(dataset, i, filters.flat)

  if (filters.classes.length && !matchesClasses(h.cls[i], filters.classes)) return null

  if (filters.flat) {
    if (h.cls[i] !== 0 || !fig.flat_member) return null
    const activeN = filters.market === 'rent' ? fig.rent_n : fig.sale_n
    if (!activeN || activeN <= 0) return null
  }

  if (filters.towns.length) {
    const areaLower = (h.area[i] || '').toLowerCase()
    if (!filters.townsLower.has(areaLower)) return null
  }

  if (filters.tenure === 'freehold') {
    if (h.lease_end[i] !== 0) return null
  } else if (filters.tenure === 'leasehold') {
    if (h.lease_end[i] == null || h.lease_end[i] === 0) return null
  }

  const leaseLeft = leaseYearsLeft(h.lease_end[i], dataset.asOfYear)
  if (filters.minLease != null && (leaseLeft == null || leaseLeft < filters.minLease)) return null

  if (filters.maxMrt != null) {
    if (h.loc[i] === 2 || h.station_m[i] == null || h.station_m[i] > filters.maxMrt) return null
  }

  const priceVal = filters.market === 'rent' ? fig.rent : fig.price
  if (filters.minPrice != null && (priceVal == null || priceVal < filters.minPrice)) return null
  if (filters.maxPrice != null && (priceVal == null || priceVal > filters.maxPrice)) return null

  const psfVal = filters.market === 'rent' ? fig.rent_psf : fig.psf
  if (filters.minPsf != null && (psfVal == null || psfVal < filters.minPsf)) return null
  if (filters.maxPsf != null && (psfVal == null || psfVal > filters.maxPsf)) return null

  if (filters.minYield != null && (fig.yld == null || fig.yld < filters.minYield)) return null
  if (filters.maxYield != null && (fig.yld == null || fig.yld > filters.maxYield)) return null

  const activeN = filters.market === 'rent' ? fig.rent_n : fig.sale_n
  if (filters.minTx != null && (activeN ?? 0) < filters.minTx) return null
  if (filters.minSaleTx != null && (fig.sale_n ?? 0) < filters.minSaleTx) return null
  if (filters.minRentTx != null && (fig.rent_n ?? 0) < filters.minRentTx) return null

  return { fig, leaseLeft }
}

function buildFilterRanges(filters) {
  const ranges = {}
  if (filters.minPrice != null || filters.maxPrice != null) {
    ranges[filters.market === 'rent' ? 'rent' : 'price'] = [filters.minPrice, filters.maxPrice]
  }
  if (filters.minPsf != null || filters.maxPsf != null) {
    ranges[filters.market === 'rent' ? 'rpsf' : 'psf'] = [filters.minPsf, filters.maxPsf]
  }
  if (filters.minYield != null || filters.maxYield != null) {
    ranges.yld = [filters.minYield, filters.maxYield]
  }
  if (filters.minLease != null) ranges.lease = [filters.minLease, null]
  if (filters.maxMrt != null) ranges.station = [null, filters.maxMrt]
  if (filters.minTx != null) ranges.n = [filters.minTx, null]
  return ranges
}

/** Maps a CLI sort key to an address.ts map measure and its native lowFirst polarity, or null if not directly represented. */
function sortMapsToMeasure(sortKey, market) {
  if (market === 'rent') {
    if (sortKey === 'rent') return { measure: 'rent', lowFirst: true }
    if (sortKey === 'psf') return { measure: 'rpsf', lowFirst: true }
    if (sortKey === 'yield') return { measure: 'yld', lowFirst: false }
    if (sortKey === 'mrt') return { measure: 'station', lowFirst: true }
    return null
  }
  if (sortKey === 'psf') return { measure: 'psf', lowFirst: true }
  if (sortKey === 'psf_yr') return { measure: 'psf_yr', lowFirst: true }
  if (sortKey === 'price') return { measure: 'price', lowFirst: true }
  if (sortKey === 'yield') return { measure: 'yld', lowFirst: false }
  if (sortKey === 'change') return { measure: 'chg', lowFirst: false }
  if (sortKey === 'mrt') return { measure: 'station', lowFirst: true }
  return null
}

function sortMetricValue(dataset, i, fig, leaseLeft, sortKey, market) {
  const h = dataset.homes
  switch (sortKey) {
    case 'psf': return market === 'rent' ? fig.rent_psf : fig.psf
    case 'psf_yr': return psfPerLeaseYear(fig.psf, h.lease_end[i], dataset.asOfYear)
    case 'price': return market === 'rent' ? fig.rent : fig.price
    case 'rent': return fig.rent
    case 'yield': return fig.yld
    case 'change': return fig.chg
    case 'mrt': return h.loc[i] === 2 ? null : h.station_m[i]
    case 'lease': return leaseLeft
    default: return null
  }
}

/** Determines whether a home's sorted metric rests on thin (<3) transaction evidence. */
function isThinForSort(fig, sortKey, market) {
  if (sortKey === 'mrt' || sortKey === 'lease') return false
  if (sortKey === 'psf_yr') return (fig.sale_n ?? 0) < MIN_SAMPLE
  if (sortKey === 'rent') return (fig.rent_n ?? 0) < MIN_SAMPLE
  if (sortKey === 'yield') return (fig.sale_n ?? 0) < MIN_SAMPLE || (fig.rent_n ?? 0) < MIN_SAMPLE
  if (market === 'rent') return (fig.rent_n ?? 0) < MIN_SAMPLE
  return (fig.sale_n ?? 0) < MIN_SAMPLE
}

export function screenHomes(dataset, rawOpts = {}) {
  const market = rawOpts.market ?? 'sale'
  const sort = rawOpts.sort ?? (market === 'rent' ? 'rent' : 'psf')
  const asc = rawOpts.direction ? rawOpts.direction === 'asc' : LOW_FIRST_SORT.has(sort)
  const limit = rawOpts.limit ?? 20
  const siteUrl = validateSiteUrl(rawOpts.siteUrl ?? '')
  const towns = rawOpts.towns ?? []
  const filters = {
    market,
    classes: rawOpts.classes ?? [],
    towns,
    townsLower: new Set(towns.map((t) => t.toLowerCase())),
    flat: normalizeFlatType(rawOpts.flat),
    tenure: rawOpts.tenure ?? null,
    minPrice: rawOpts.minPrice ?? null,
    maxPrice: rawOpts.maxPrice ?? null,
    minPsf: rawOpts.minPsf ?? null,
    maxPsf: rawOpts.maxPsf ?? null,
    minYield: rawOpts.minYield ?? null,
    maxYield: rawOpts.maxYield ?? null,
    minLease: rawOpts.minLease ?? null,
    maxMrt: rawOpts.maxMrt ?? null,
    minTx: rawOpts.minTx ?? null,
    minSaleTx: rawOpts.minSaleTx ?? null,
    minRentTx: rawOpts.minRentTx ?? null,
  }

  const h = dataset.homes
  const matched = []
  const needsMarketSample = sort !== 'mrt' && sort !== 'lease'
  let totalSaleSamples = 0
  let totalRentSamples = 0

  for (let i = 0; i < h.id.length; i++) {
    const pass = passesScreenFilters(dataset, i, filters)
    if (!pass) continue
    const { fig, leaseLeft } = pass
    const metricVal = sortMetricValue(dataset, i, fig, leaseLeft, sort, market)
    if (metricVal == null) continue
    const thin = isThinForSort(fig, sort, market)
    totalSaleSamples += fig.sale_n ?? 0
    totalRentSamples += fig.rent_n ?? 0
    matched.push({ i, fig, leaseLeft, metricVal, thin })
  }

  matched.sort((a, b) => {
    if (needsMarketSample && a.thin !== b.thin) return Number(a.thin) - Number(b.thin)
    const cmp = asc ? a.metricVal - b.metricVal : b.metricVal - a.metricVal
    if (cmp !== 0) return cmp
    return h.id[a.i] < h.id[b.i] ? -1 : h.id[a.i] > h.id[b.i] ? 1 : 0
  })

  const slice = matched.slice(0, limit)
  const rows = slice.map(({ i, fig, leaseLeft, thin }) => {
    const yldInfo = explainYield(dataset, i, filters.flat)
    const psfYr = psfPerLeaseYear(fig.psf, h.lease_end[i], dataset.asOfYear)
    const stIdx = h.loc[i] === 2 ? null : h.station[i]
    const view = h.loc[i] === 2 ? undefined : { lat: h.lat[i], lon: h.lon[i], zoom: 16 }
    return {
      id: h.id[i],
      name: h.name[i],
      alt: h.alt[i] || null,
      class: CLASS_NAMES[h.cls[i]],
      area: h.area[i] || null,
      location_status: LOCATION_NAMES[h.loc[i]],
      lease_end: h.lease_end[i],
      lease_years_left: leaseLeft,
      lease_label: leaseLabel(h.lease_end[i], dataset.asOfYear),
      psf: fig.psf,
      psf_per_lease_yr: psfYr == null ? null : Math.round(psfYr * 100) / 100,
      price: fig.price,
      sale_n: fig.sale_n,
      sale_w: fig.sale_w,
      sale_area: fig.sale_area,
      rent: fig.rent,
      rent_psf: fig.rent_psf,
      rent_n: fig.rent_n,
      rent_w: fig.rent_w,
      rent_area: fig.rent_area,
      change_12m: fig.chg,
      yield: fig.yld,
      yield_explanation: yldInfo.explanation,
      station: stIdx != null ? dataset.stations[stIdx].name : null,
      station_m: h.loc[i] === 2 ? null : h.station_m[i],
      thin,
      deep_link: buildDeepLink({ ctx: market, flat: filters.flat, home: h.id[i], view }, siteUrl),
    }
  })

  const locatedLats = matched.filter(({ i }) => h.loc[i] !== 2).map(({ i }) => h.lat[i])
  const locatedLons = matched.filter(({ i }) => h.loc[i] !== 2).map(({ i }) => h.lon[i])
  const view = filters.towns.length === 1 && locatedLats.length
    ? { lat: median(locatedLats), lon: median(locatedLons), zoom: 13.5 }
    : undefined

  const mapped = sortMapsToMeasure(sort, market)
  const deepLink = buildDeepLink({
    ctx: market,
    measure: mapped?.measure,
    classes: filters.classes,
    flat: filters.flat,
    ranges: buildFilterRanges(filters),
    reverse: mapped ? asc !== mapped.lowFirst : false,
    view,
  }, siteUrl)

  const extraCaveats = []
  if (needsMarketSample) {
    extraCaveats.push(`Thin-evidence homes (<${MIN_SAMPLE} transactions for the sorted metric) are ranked after homes with >=${MIN_SAMPLE} transactions.`)
  }
  if (filters.flat) {
    extraCaveats.push(`Strict flat-type filter active (${filters.flat}): only HDB blocks with recorded ${filters.flat} ${market} transactions in the active window are included.`)
  }
  if (filters.towns.length) {
    extraCaveats.push(`Filtered by town/district (${filters.towns.join(', ')}); note map deep links encode viewport/filters rather than discrete town tags.`)
  }

  return {
    command: 'screen',
    filters: {
      market,
      classes: filters.classes.map((c) => CLASS_NAMES[c]),
      towns: filters.towns,
      flat: filters.flat,
      tenure: filters.tenure,
      min_price: filters.minPrice,
      max_price: filters.maxPrice,
      min_psf: filters.minPsf,
      max_psf: filters.maxPsf,
      min_yield: filters.minYield,
      max_yield: filters.maxYield,
      min_lease: filters.minLease,
      max_mrt: filters.maxMrt,
      min_tx: filters.minTx,
      min_sale_tx: filters.minSaleTx,
      min_rent_tx: filters.minRentTx,
      sort,
      direction: asc ? 'asc' : 'desc',
      limit,
    },
    stats: {
      total_matching: matched.length,
      total_sale_samples: totalSaleSamples,
      total_rent_samples: totalRentSamples,
    },
    deep_link: deepLink,
    rows,
    provenance: buildProvenance(dataset, {
      total_matching: matched.length,
      shown: rows.length,
      caveats: extraCaveats,
    }),
  }
}

export function homeDossier(dataset, target, rawOpts = {}) {
  const flat = normalizeFlatType(rawOpts.flat)
  const limit = rawOpts.limit ?? 20
  const siteUrl = validateSiteUrl(rawOpts.siteUrl ?? '')

  const resolved = resolveHomeTarget(dataset, target)
  if (!resolved.ok) {
    const err = new Error(
      resolved.reason === 'ambiguous'
        ? `Ambiguous home "${target}". Matching candidates: ${resolved.candidates.map((c) => `${c.id} (${c.name}, ${c.area ?? 'n/a'})`).join('; ')}`
        : `No home matched "${target}"`,
    )
    err.code = resolved.reason === 'ambiguous' ? 'AMBIGUOUS_HOME' : 'HOME_NOT_FOUND'
    err.candidates = resolved.candidates
    throw err
  }

  const i = resolved.index
  const h = dataset.homes
  const fig = homeFigures(dataset, i, flat)
  const yldInfo = explainYield(dataset, i, flat)
  const psfYr = psfPerLeaseYear(fig.psf, h.lease_end[i], dataset.asOfYear)
  const rawTx = dataset.getTransactions(i)

  const allRows = []
  let saleTxTotal = 0
  let rentTxTotal = 0
  let latestSaleMonth = null
  let latestRentMonth = null

  for (let k = 0; k < rawTx.m.length; k++) {
    const isRent = rawTx.k[k] === 1
    const unitType = rawTx.t[k] || null
    // Strict flat-type filter: only HDB rows explicitly tagged with the requested flat type pass.
    if (flat && (h.cls[i] !== 0 || normalizeFlatType(unitType) !== flat)) continue
    if (isRent) {
      rentTxTotal++
      if (latestRentMonth == null || rawTx.m[k] > latestRentMonth) latestRentMonth = rawTx.m[k]
    } else {
      saleTxTotal++
      if (latestSaleMonth == null || rawTx.m[k] > latestSaleMonth) latestSaleMonth = rawTx.m[k]
    }
    const boundCode = rawTx.b[k] ?? 0
    const areaSqft = rawTx.z[k] ?? null
    const psf = transactionPsf(rawTx.a[k], areaSqft, boundCode, isRent)
    allRows.push({
      month: rawTx.m[k],
      month_label: monthLabel(rawTx.m[k]),
      kind: isRent ? 'rent' : 'sale',
      amount: rawTx.a[k],
      area_sqft: areaSqft,
      area_bound_code: boundCode,
      area_bound: areaBoundLabel(boundCode),
      area_display: formatAreaSize(areaSqft, boundCode),
      psf,
      psf_estimated: boundCode === 1 && psf != null,
      floor: rawTx.f[k] || null,
      unit_type: unitType,
    })
  }

  const signals = []
  if (dataset.signals) {
    for (let d = 0; d < dataset.signals.dims.length; d++) {
      const score = dataset.signals.scores[d]?.[i] ?? null
      if (score != null) {
        const dim = dataset.signals.dims[d]
        signals.push({ code: dim.code, name: dim.name, score, tip: dim.tip })
      }
    }
    signals.sort((a, b) => b.score - a.score || (a.code < b.code ? -1 : 1))
  }

  const stIdx = h.loc[i] === 2 ? null : h.station[i]
  const station = stIdx != null
    ? {
        name: dataset.stations[stIdx].name,
        codes: dataset.stations[stIdx].codes,
        lines: dataset.stations[stIdx].lines,
        distance_m: h.station_m[i],
        approximate: h.loc[i] === 1,
      }
    : null

  const namedSchools = nearbyPrimarySchools(dataset, i)
  const flatBreakdown = h.cls[i] === 0 ? getHomeFlatBreakdown(dataset, i) : []
  const view = h.loc[i] === 2 ? undefined : { lat: h.lat[i], lon: h.lon[i], zoom: 16 }
  const deepLink = buildDeepLink({ home: h.id[i], flat, view }, siteUrl)

  const extraCaveats = []
  if (h.loc[i] === 2) extraCaveats.push('Location check failed: coordinates, station distance, and nearby schools are withheld.')
  if (h.loc[i] === 1) extraCaveats.push('Location is approximate: distances are estimates from an approximate block/project point.')
  if (!flat && h.mixed?.[i] === 1) extraCaveats.push('Whole-block figures combine multiple HDB flat types; pass --flat to isolate one flat type.')
  if (h.chg_mix?.[i] === 1 && !flat && fig.chg != null) extraCaveats.push('12-month change reflects a >15% shift in median sold floor area between periods.')

  return {
    command: 'home',
    home: {
      id: h.id[i],
      name: h.name[i],
      alt: h.alt[i] || null,
      class: CLASS_NAMES[h.cls[i]],
      area: h.area[i] || null,
      flat_filter: flat,
      flat_member: fig.flat_member,
      location_status: LOCATION_NAMES[h.loc[i]],
      lat: h.loc[i] === 2 ? null : h.lat[i],
      lon: h.loc[i] === 2 ? null : h.lon[i],
      tenure: {
        lease_end: h.lease_end[i],
        lease_years_left: leaseYearsLeft(h.lease_end[i], dataset.asOfYear),
        label: leaseLabel(h.lease_end[i], dataset.asOfYear),
      },
      sale: {
        psf: fig.psf,
        psf_per_lease_yr: psfYr == null ? null : Math.round(psfYr * 100) / 100,
        price: fig.price,
        n: fig.sale_n,
        window_months: fig.sale_w,
        median_area_sqft: fig.sale_area,
        latest_tx_month: latestSaleMonth,
        latest_tx_month_label: monthLabel(latestSaleMonth),
        thin: fig.sale_n > 0 && fig.sale_n < MIN_SAMPLE,
      },
      rent: {
        monthly: fig.rent,
        psf: fig.rent_psf,
        n: fig.rent_n,
        window_months: fig.rent_w,
        median_area_sqft: fig.rent_area,
        latest_tx_month: latestRentMonth,
        latest_tx_month_label: monthLabel(latestRentMonth),
        thin: fig.rent_n > 0 && fig.rent_n < MIN_SAMPLE,
      },
      change_12m: {
        ratio: fig.chg,
        before_n: flat ? null : (h.chg_n0?.[i] ?? null),
        after_n: flat ? null : (h.chg_n1?.[i] ?? null),
        size_mix_changed: flat ? null : Boolean(h.chg_mix?.[i]),
      },
      yield: yldInfo,
      mixed_flat_types: Boolean(h.mixed?.[i]),
      nearest_station: station,
      primary_schools: {
        within_1km_count: h.loc[i] === 2 ? null : (h.pri1?.[i] ?? null),
        between_1_and_2km_count: h.loc[i] === 2 ? null : (h.pri2?.[i] ?? null),
        named: namedSchools,
      },
      flat_types: flatBreakdown,
      signals,
      transactions: {
        total: allRows.length,
        sale_total: saleTxTotal,
        rent_total: rentTxTotal,
        shown: Math.min(allRows.length, limit),
        rows: allRows.slice(0, limit),
      },
      deep_link: deepLink,
    },
    provenance: buildProvenance(dataset, {
      total_matching: 1,
      shown: 1,
      caveats: extraCaveats,
    }),
  }
}

export function compareHomes(dataset, targets, rawOpts = {}) {
  const market = rawOpts.market ?? 'sale'
  const flat = normalizeFlatType(rawOpts.flat)
  const siteUrl = validateSiteUrl(rawOpts.siteUrl ?? '')

  if (!Array.isArray(targets) || targets.length < 2 || targets.length > 4) {
    throw new Error(`compare requires between 2 and 4 homes (got ${targets?.length ?? 0})`)
  }

  const indices = []
  const seen = new Set()
  for (const raw of targets) {
    const resolved = resolveHomeTarget(dataset, raw)
    if (!resolved.ok) {
      const msg = resolved.reason === 'ambiguous'
        ? `Ambiguous home "${raw}": ${resolved.candidates.map((c) => `${c.id} (${c.name})`).join('; ')}`
        : `No home matched "${raw}"`
      throw new Error(msg)
    }
    if (seen.has(resolved.index)) {
      throw new Error(`Duplicate home in compare list: "${dataset.homes.name[resolved.index]}" (${dataset.homes.id[resolved.index]})`)
    }
    seen.add(resolved.index)
    indices.push(resolved.index)
  }

  const h = dataset.homes
  const items = indices.map((i) => {
    const fig = homeFigures(dataset, i, flat)
    const yldInfo = explainYield(dataset, i, flat)
    const psfYr = psfPerLeaseYear(fig.psf, h.lease_end[i], dataset.asOfYear)
    const tx = dataset.getTransactions(i)
    let latestSaleMonth = null
    let latestRentMonth = null
    for (let k = 0; k < tx.m.length; k++) {
      // Strict flat-type filter: only HDB rows explicitly tagged with the requested flat type pass.
      if (flat && (h.cls[i] !== 0 || normalizeFlatType(tx.t[k]) !== flat)) continue
      if (tx.k[k] === 1) {
        if (latestRentMonth == null || tx.m[k] > latestRentMonth) latestRentMonth = tx.m[k]
      } else if (latestSaleMonth == null || tx.m[k] > latestSaleMonth) {
        latestSaleMonth = tx.m[k]
      }
    }
    const stIdx = h.loc[i] === 2 ? null : h.station[i]
    const sourceKeySale = h.cls[i] === 0 ? 'sale_hdb' : 'sale_private'
    const sourceKeyRent = h.cls[i] === 0 ? 'rent_hdb' : 'rent_private'
    return {
      id: h.id[i],
      name: h.name[i],
      alt: h.alt[i] || null,
      class: CLASS_NAMES[h.cls[i]],
      area: h.area[i] || null,
      location_status: LOCATION_NAMES[h.loc[i]],
      lease_end: h.lease_end[i],
      lease_years_left: leaseYearsLeft(h.lease_end[i], dataset.asOfYear),
      lease_label: leaseLabel(h.lease_end[i], dataset.asOfYear),
      psf: fig.psf,
      psf_per_lease_yr: psfYr == null ? null : Math.round(psfYr * 100) / 100,
      price: fig.price,
      sale_n: fig.sale_n,
      sale_w: fig.sale_w,
      sale_area: fig.sale_area,
      rent: fig.rent,
      rent_psf: fig.rent_psf,
      rent_n: fig.rent_n,
      rent_w: fig.rent_w,
      rent_area: fig.rent_area,
      change_12m: fig.chg,
      yield: fig.yld,
      yield_explanation: yldInfo.explanation,
      station: stIdx != null ? dataset.stations[stIdx].name : null,
      station_m: h.loc[i] === 2 ? null : h.station_m[i],
      pri1: h.loc[i] === 2 ? null : (h.pri1?.[i] ?? null),
      pri2: h.loc[i] === 2 ? null : (h.pri2?.[i] ?? null),
      latest_sale_month: latestSaleMonth,
      latest_sale_month_label: monthLabel(latestSaleMonth),
      latest_rent_month: latestRentMonth,
      latest_rent_month_label: monthLabel(latestRentMonth),
      source_end_month_sale: dataset.manifest.end_month[sourceKeySale] ?? null,
      source_end_month_rent: dataset.manifest.end_month[sourceKeyRent] ?? null,
      deep_link: buildDeepLink({
        ctx: market,
        flat,
        home: h.id[i],
        view: h.loc[i] === 2 ? undefined : { lat: h.lat[i], lon: h.lon[i], zoom: 16 },
      }, siteUrl),
    }
  })

  const warnings = []
  const saleWindows = new Set(items.map((x) => x.sale_w).filter((w) => w > 0))
  if (saleWindows.size > 1) {
    warnings.push(`Sale period mismatch: homes use different aggregation windows (${items.map((x) => `${x.name}: ${x.sale_w || 0}m`).join(', ')}).`)
  }
  const rentWindows = new Set(items.map((x) => x.rent_w).filter((w) => w > 0))
  if (rentWindows.size > 1) {
    warnings.push(`Rental period mismatch: homes use different aggregation windows (${items.map((x) => `${x.name}: ${x.rent_w || 0}m`).join(', ')}).`)
  }
  const saleLatestMonths = new Set(items.map((x) => x.latest_sale_month).filter((m) => m != null))
  if (saleLatestMonths.size > 1) {
    warnings.push(`Latest sale month differs across compared homes (${items.map((x) => `${x.name}: ${x.latest_sale_month_label ?? 'none'}`).join(', ')}).`)
  }
  const rentLatestMonths = new Set(items.map((x) => x.latest_rent_month).filter((m) => m != null))
  if (rentLatestMonths.size > 1) {
    warnings.push(`Latest rental month differs across compared homes (${items.map((x) => `${x.name}: ${x.latest_rent_month_label ?? 'none'}`).join(', ')}).`)
  }
  const sourceSaleEnds = new Set(items.map((x) => x.source_end_month_sale).filter((m) => m != null))
  if (sourceSaleEnds.size > 1) {
    warnings.push(`Source publication cutoffs differ for sales across compared home classes (${items.map((x) => `${x.name}: ${monthLabel(x.source_end_month_sale)}`).join(', ')}).`)
  }

  const deepLink = buildDeepLink({
    page: 'compare',
    ctx: market,
    flat,
    compare: items.map((x) => x.id),
  }, siteUrl)

  return {
    command: 'compare',
    market,
    flat,
    warnings,
    deep_link: deepLink,
    homes: items,
    provenance: buildProvenance(dataset, {
      total_matching: items.length,
      shown: items.length,
      caveats: warnings,
    }),
  }
}

export function summarizeAreas(dataset, rawTowns = [], rawOpts = {}) {
  const all = Boolean(rawOpts.all)
  const market = rawOpts.market ?? 'sale'
  const sortExplicit = rawOpts.sort != null
  const dirExplicit = rawOpts.direction != null
  const sort = rawOpts.sort ?? (market === 'rent' ? 'rent' : 'psf')
  const asc = rawOpts.direction ? rawOpts.direction === 'asc' : LOW_FIRST_SORT.has(sort)
  const limit = rawOpts.limit ?? 20
  const siteUrl = validateSiteUrl(rawOpts.siteUrl ?? '')

  if (!all && !rawTowns.length) {
    throw new Error('areas requires one or more town/district names or --all')
  }

  const requestedList = rawTowns.map((t) => String(t).trim()).filter(Boolean)
  const filters = {
    market,
    classes: rawOpts.classes ?? [],
    towns: [],
    townsLower: new Set(),
    flat: normalizeFlatType(rawOpts.flat),
    tenure: rawOpts.tenure ?? null,
    minPrice: rawOpts.minPrice ?? null,
    maxPrice: rawOpts.maxPrice ?? null,
    minPsf: rawOpts.minPsf ?? null,
    maxPsf: rawOpts.maxPsf ?? null,
    minYield: rawOpts.minYield ?? null,
    maxYield: rawOpts.maxYield ?? null,
    minLease: rawOpts.minLease ?? null,
    maxMrt: rawOpts.maxMrt ?? null,
    minTx: rawOpts.minTx ?? null,
    minSaleTx: rawOpts.minSaleTx ?? null,
    minRentTx: rawOpts.minRentTx ?? null,
  }

  const h = dataset.homes
  const groups = new Map()
  const canonicalByLower = new Map()
  for (let i = 0; i < h.area.length; i++) {
    const area = (h.area[i] || '').trim()
    if (area && !canonicalByLower.has(area.toLowerCase())) canonicalByLower.set(area.toLowerCase(), area)
  }

  const targetLowers = all ? null : new Set(requestedList.map((t) => t.toLowerCase()))
  let totalMatchingHomes = 0

  for (let i = 0; i < h.id.length; i++) {
    const area = (h.area[i] || '').trim()
    if (!area) continue
    const areaLower = area.toLowerCase()
    if (targetLowers && !targetLowers.has(areaLower)) continue

    const pass = passesScreenFilters(dataset, i, filters)
    if (!pass) continue
    const { fig, leaseLeft } = pass
    const primaryVal = market === 'rent' ? fig.rent : fig.psf
    if (primaryVal == null) continue

    totalMatchingHomes++
    let bucket = groups.get(area)
    if (!bucket) {
      bucket = {
        area,
        matching_homes: 0,
        psfs: [],
        psf_yrs: [],
        rent_psfs: [],
        prices: [],
        rents: [],
        yields: [],
        changes: [],
        leases: [],
        mrts: [],
        lats: [],
        lons: [],
        sale_tx_samples: 0,
        rent_tx_samples: 0,
      }
      groups.set(area, bucket)
    }
    bucket.matching_homes++
    if (fig.psf != null) bucket.psfs.push(fig.psf)
    const psfYr = psfPerLeaseYear(fig.psf, h.lease_end[i], dataset.asOfYear)
    if (psfYr != null) bucket.psf_yrs.push(psfYr)
    if (fig.rent_psf != null) bucket.rent_psfs.push(fig.rent_psf)
    if (fig.price != null) bucket.prices.push(fig.price)
    if (fig.rent != null) bucket.rents.push(fig.rent)
    if (fig.yld != null) bucket.yields.push(fig.yld)
    if (fig.chg != null) bucket.changes.push(fig.chg)
    if (leaseLeft != null) bucket.leases.push(leaseLeft)
    if (h.loc[i] !== 2 && h.station_m[i] != null) bucket.mrts.push(h.station_m[i])
    if (h.loc[i] !== 2) {
      bucket.lats.push(h.lat[i])
      bucket.lons.push(h.lon[i])
    }
    bucket.sale_tx_samples += fig.sale_n ?? 0
    bucket.rent_tx_samples += fig.rent_n ?? 0
  }

  const mapped = sortMapsToMeasure(sort, market)
  const makeRow = (area, b) => {
    const view = b && b.lats.length ? { lat: median(b.lats), lon: median(b.lons), zoom: 13.5 } : undefined
    const medPsf = b ? median(market === 'rent' ? b.rent_psfs : b.psfs) : null
    const medPsfYr = b ? median(b.psf_yrs) : null
    const medPrice = b ? median(market === 'rent' ? b.rents : b.prices) : null
    const medRent = b ? median(b.rents) : null
    const medYld = b ? median(b.yields) : null
    const medChg = b ? median(b.changes) : null
    const medLease = b ? median(b.leases) : null
    const medMrt = b ? median(b.mrts) : null
    const saleSamples = b ? b.sale_tx_samples : 0
    const rentSamples = b ? b.rent_tx_samples : 0
    return {
      area,
      matching_homes: b ? b.matching_homes : 0,
      median_psf: medPsf == null ? null : (market === 'rent' ? Math.round(medPsf * 100) / 100 : Math.round(medPsf)),
      median_psf_per_lease_yr: medPsfYr == null ? null : Math.round(medPsfYr * 100) / 100,
      median_price: medPrice == null ? null : Math.round(medPrice),
      median_rent: medRent == null ? null : Math.round(medRent),
      median_yield: medYld == null ? null : Math.round(medYld * 10000) / 10000,
      median_change_12m: medChg == null ? null : Math.round(medChg * 1000) / 1000,
      median_remaining_lease: medLease == null ? null : Math.round(medLease),
      median_mrt_m: medMrt == null ? null : Math.round(medMrt / 10) * 10,
      total_tx_samples: market === 'rent' ? rentSamples : saleSamples,
      total_sale_samples: saleSamples,
      total_rent_samples: rentSamples,
      deep_link: buildDeepLink({
        ctx: market,
        measure: mapped?.measure,
        classes: filters.classes,
        flat: filters.flat,
        ranges: buildFilterRanges(filters),
        reverse: mapped ? asc !== mapped.lowFirst : false,
        view,
      }, siteUrl),
    }
  }

  const areaSortVal = (r) => {
    switch (sort) {
      case 'psf': return r.median_psf
      case 'psf_yr': return r.median_psf_per_lease_yr
      case 'price': return r.median_price
      case 'rent': return r.median_rent
      case 'yield': return r.median_yield
      case 'change': return r.median_change_12m
      case 'mrt': return r.median_mrt_m
      case 'lease': return r.median_remaining_lease
      case 'homes': return r.matching_homes
      case 'tx': return r.total_tx_samples
      default: return r.median_psf
    }
  }
  const sortAreaRows = (list) => list.sort((a, b) => {
    const av = areaSortVal(a), bv = areaSortVal(b)
    if (av == null || bv == null) return Number(av == null) - Number(bv == null)
    const cmp = asc ? av - bv : bv - av
    return cmp !== 0 ? cmp : (a.area < b.area ? -1 : a.area > b.area ? 1 : 0)
  })

  let rows
  const extraCaveats = []
  if (all) {
    rows = sortAreaRows([...groups.values()].map((b) => makeRow(b.area, b))).slice(0, limit)
  } else {
    const seen = new Set()
    rows = []
    for (const req of requestedList) {
      const lower = req.toLowerCase()
      if (seen.has(lower)) continue
      seen.add(lower)
      const canonical = canonicalByLower.get(lower) ?? req
      const b = groups.get(canonical)
      if (!b) extraCaveats.push(`No homes matched filters in area "${canonical}".`)
      rows.push(makeRow(canonical, b ?? null))
    }
    if (sortExplicit || dirExplicit) sortAreaRows(rows)
    rows = rows.slice(0, limit)
  }

  if (filters.flat) {
    extraCaveats.push(`Strict flat-type filter active (${filters.flat}): area medians include only HDB blocks with recorded ${filters.flat} ${market} transactions in the active window.`)
  }

  return {
    command: 'areas',
    market,
    all,
    filters: {
      classes: filters.classes.map((c) => CLASS_NAMES[c]),
      flat: filters.flat,
      tenure: filters.tenure,
      min_price: filters.minPrice,
      max_price: filters.maxPrice,
      min_psf: filters.minPsf,
      max_psf: filters.maxPsf,
      min_yield: filters.minYield,
      max_yield: filters.maxYield,
      min_lease: filters.minLease,
      max_mrt: filters.maxMrt,
      min_tx: filters.minTx,
      min_sale_tx: filters.minSaleTx,
      min_rent_tx: filters.minRentTx,
      sort,
      direction: asc ? 'asc' : 'desc',
      limit,
    },
    rows,
    provenance: buildProvenance(dataset, {
      total_matching: totalMatchingHomes,
      shown: rows.length,
      caveats: extraCaveats,
    }),
  }
}

// ---------- Formatting (table / markdown / json) ----------

const sanitizeCell = (v) => String(v ?? '').replace(/\r?\n|\r/g, ' ')

function renderTable(headers, rows, alignRight = new Set()) {
  const cleanHead = headers.map(sanitizeCell)
  const cleanRows = rows.map((r) => r.map(sanitizeCell))
  const widths = cleanHead.map((h, col) => Math.max(h.length, ...cleanRows.map((r) => r[col].length)))
  const pad = (text, col) => (alignRight.has(col) ? text.padStart(widths[col]) : text.padEnd(widths[col]))
  const head = cleanHead.map((h, c) => pad(h, c)).join('  ')
  const sep = widths.map((w) => '-'.repeat(w)).join('  ')
  const body = cleanRows.map((r) => r.map((v, c) => pad(v, c)).join('  '))
  return [head, sep, ...body].join('\n')
}

function renderMarkdownTable(headers, rows) {
  const esc = (v) => sanitizeCell(v).replace(/\|/g, '\\|')
  const head = `| ${headers.map(esc).join(' | ')} |`
  const sep = `| ${headers.map(() => '---').join(' | ')} |`
  const body = rows.map((r) => `| ${r.map(esc).join(' | ')} |`)
  return [head, sep, ...body].join('\n')
}

function provenanceLines(prov, deepLink = null) {
  const win = Object.entries(prov.source_windows)
    .map(([k, v]) => `${k}=${v.end_month_label ?? 'unknown'}${v.stale ? ' (stale)' : ''}`)
    .join(', ')
  const lines = [
    `Provenance: revision=${prov.revision} | as_of=${prov.as_of} | total_matching=${prov.total_matching}${prov.shown != null ? ` (shown=${prov.shown})` : ''}`,
    `Source windows: ${win}`,
  ]
  if (deepLink) lines.push(`Deep link: ${deepLink}`)
  if (prov.caveats?.length) lines.push(`Caveats: ${prov.caveats.join(' ')}`)
  return lines
}

function formatScreen(res, fmt) {
  if (fmt === 'json') return JSON.stringify(res, null, 2)
  const rent = res.filters.market === 'rent'
  const headers = rent
    ? ['Name', 'Class', 'Area', 'Rent/mo', 'Rent PSF', 'N', 'Yield', 'MRT', 'Lease']
    : ['Name', 'Class', 'Area', 'PSF', 'PSF/yr', 'Price', 'N', '12m Chg', 'Yield', 'MRT', 'Lease']
  const rows = res.rows.map((r) => (rent
    ? [
        `${r.name}${r.thin ? ' *' : ''}`,
        r.class,
        r.area ?? '–',
        formatPsf(r.rent),
        formatPsf(r.rent_psf, 2),
        `${count(r.rent_n)}/${r.rent_w}m`,
        r.yield != null ? formatYield(r.yield) : 'withheld',
        distance(r.station_m),
        r.lease_label,
      ]
    : [
        `${r.name}${r.thin ? ' *' : ''}`,
        r.class,
        r.area ?? '–',
        formatPsf(r.psf),
        formatPsfPerLeaseYr(r.psf_per_lease_yr),
        money(r.price),
        `${count(r.sale_n)}/${r.sale_w}m`,
        formatPct(r.change_12m),
        r.yield != null ? formatYield(r.yield) : 'withheld',
        distance(r.station_m),
        r.lease_label,
      ]))
  const table = fmt === 'markdown'
    ? renderMarkdownTable(headers, rows)
    : renderTable(headers, rows, new Set(rent ? [3, 4, 5, 6, 7] : [3, 4, 5, 6, 7, 8, 9]))
  return [table, '', ...provenanceLines(res.provenance, res.deep_link)].join('\n')
}

function formatHome(res, fmt) {
  if (fmt === 'json') return JSON.stringify(res, null, 2)
  const h = res.home
  const md = fmt === 'markdown'
  const lines = [
    md ? `# ${sanitizeCell(h.name)} (\`${h.id}\`)` : `${sanitizeCell(h.name)} (${h.id})`,
    `${h.class}${h.alt ? ` · ${sanitizeCell(h.alt)}` : ''} · ${h.area ?? 'Area unknown'} · ${h.tenure.label} · Location: ${h.location_status}`,
    '',
    `Sale: PSF ${formatPsf(h.sale.psf)} | PSF/lease yr ${formatPsfPerLeaseYr(h.sale.psf_per_lease_yr)} | Typical price ${money(h.sale.price)} | Median size ${h.sale.median_area_sqft != null ? formatAreaSize(h.sale.median_area_sqft) : '–'} | ${count(h.sale.n)} sales (${h.sale.window_months}m)${h.sale.thin ? ' [thin]' : ''}`,
    `Rent: Monthly ${formatPsf(h.rent.monthly)} | Rent PSF ${formatPsf(h.rent.psf, 2)} | Median size ${h.rent.median_area_sqft != null ? formatAreaSize(h.rent.median_area_sqft) : '–'} | ${count(h.rent.n)} rentals (${h.rent.window_months}m)${h.rent.thin ? ' [thin]' : ''}`,
    `12m change: ${formatPct(h.change_12m.ratio)}${h.change_12m.size_mix_changed ? ' (sizes sold differ)' : ''}`,
    `Gross yield: ${h.yield.available ? formatYield(h.yield.value) : h.yield.explanation}`,
    `Nearest station: ${h.nearest_station ? `${h.nearest_station.name} (${h.nearest_station.codes.join('/')}) ${h.nearest_station.approximate ? 'about ' : ''}${distance(h.nearest_station.distance_m)}` : '–'}`,
    `Primary schools: ${h.primary_schools.within_1km_count ?? '–'} within 1 km, ${h.primary_schools.between_1_and_2km_count ?? '–'} in 1-2 km`,
  ]

  if (h.primary_schools.named) {
    const s1 = h.primary_schools.named.within_1km.map((s) => `${s.name} (${distance(s.distance_m)})`).join(', ') || 'none'
    const s2 = h.primary_schools.named.between_1_and_2km.map((s) => `${s.name} (${distance(s.distance_m)})`).join(', ') || 'none'
    lines.push(`Named primary schools (<=1 km): ${s1}`)
    lines.push(`Named primary schools (1-2 km): ${s2}`)
  }

  if (h.flat_types.length) {
    lines.push('', md ? '## Flat types' : 'Flat types:')
    const fHeaders = ['Flat type', 'PSF', 'Price', 'Sales', 'Rent/mo', 'Rentals', '12m Chg', 'Yield']
    const fRows = h.flat_types.map((ft) => [
      ft.flat_type,
      formatPsf(ft.psf),
      money(ft.price),
      `${count(ft.sale_n)}/${ft.sale_w}m`,
      formatPsf(ft.rent),
      `${count(ft.rent_n)}/${ft.rent_w}m`,
      formatPct(ft.change_12m),
      ft.yield != null ? formatYield(ft.yield) : ft.yield_explanation,
    ])
    lines.push(md ? renderMarkdownTable(fHeaders, fRows) : renderTable(fHeaders, fRows, new Set([1, 2, 3, 4, 5, 6])))
  }

  if (h.signals.length) {
    lines.push('', md ? '## Place signals (0-100)' : 'Place signals (0-100):')
    lines.push(h.signals.map((s) => `${s.name}: ${s.score}`).join(' | '))
  }

  lines.push('', md ? `## Recent transactions (${h.transactions.shown} of ${h.transactions.total})` : `Recent transactions (${h.transactions.shown} of ${h.transactions.total}):`)
  const tHeaders = ['Month', 'Kind', 'Amount', 'Size', 'PSF', 'Floor', 'Type']
  const tRows = h.transactions.rows.map((t) => [
    t.month_label ?? '–',
    t.kind,
    t.kind === 'rent' ? formatPsf(t.amount) : money(t.amount),
    t.area_display,
    t.psf == null ? '–' : `${t.psf_estimated ? '~' : ''}${formatPsf(t.psf, t.kind === 'rent' ? 2 : 0)}`,
    t.floor ?? '–',
    t.unit_type ?? '–',
  ])
  lines.push(md ? renderMarkdownTable(tHeaders, tRows) : renderTable(tHeaders, tRows, new Set([2, 4])))
  lines.push('', ...provenanceLines(res.provenance, h.deep_link))
  return lines.join('\n')
}

function formatCompare(res, fmt) {
  if (fmt === 'json') return JSON.stringify(res, null, 2)
  const md = fmt === 'markdown'
  const headers = ['Metric', ...res.homes.map((x) => x.name)]
  const rows = [
    ['ID', ...res.homes.map((x) => x.id)],
    ['Class', ...res.homes.map((x) => x.class)],
    ['Area', ...res.homes.map((x) => x.area ?? '–')],
    ['Tenure', ...res.homes.map((x) => x.lease_label)],
    ['Sale PSF', ...res.homes.map((x) => formatPsf(x.psf))],
    ['PSF / lease yr', ...res.homes.map((x) => formatPsfPerLeaseYr(x.psf_per_lease_yr))],
    ['Typical price', ...res.homes.map((x) => money(x.price))],
    ['Sales (n/window)', ...res.homes.map((x) => `${count(x.sale_n)} / ${x.sale_w}m`)],
    ['Median sale area', ...res.homes.map((x) => (x.sale_area != null ? formatAreaSize(x.sale_area) : '–'))],
    ['Monthly rent', ...res.homes.map((x) => formatPsf(x.rent))],
    ['Rent PSF', ...res.homes.map((x) => formatPsf(x.rent_psf, 2))],
    ['Rentals (n/window)', ...res.homes.map((x) => `${count(x.rent_n)} / ${x.rent_w}m`)],
    ['Median rent area', ...res.homes.map((x) => (x.rent_area != null ? formatAreaSize(x.rent_area) : '–'))],
    ['12m change', ...res.homes.map((x) => formatPct(x.change_12m))],
    ['Gross yield', ...res.homes.map((x) => (x.yield != null ? formatYield(x.yield) : x.yield_explanation))],
    ['Nearest station', ...res.homes.map((x) => (x.station ? `${x.station} (${distance(x.station_m)})` : '–'))],
    ['Latest sale tx', ...res.homes.map((x) => x.latest_sale_month_label ?? '–')],
    ['Latest rent tx', ...res.homes.map((x) => x.latest_rent_month_label ?? '–')],
  ]
  const lines = []
  if (res.warnings.length) {
    lines.push(...res.warnings.map((w) => `WARNING: ${w}`), '')
  }
  lines.push(md ? renderMarkdownTable(headers, rows) : renderTable(headers, rows))
  lines.push('', ...provenanceLines(res.provenance, res.deep_link))
  return lines.join('\n')
}

function formatAreas(res, fmt) {
  if (fmt === 'json') return JSON.stringify(res, null, 2)
  const rent = res.market === 'rent'
  const headers = rent
    ? ['Area', 'Homes', 'Med Rent PSF', 'Med Rent', 'Med Lease', 'Med MRT', 'Tx Samples', 'Deep link']
    : ['Area', 'Homes', 'Med PSF', 'Med PSF/yr', 'Med Price', 'Med Lease', 'Med MRT', 'Tx Samples', 'Deep link']
  const rows = res.rows.map((r) => (rent
    ? [
        r.area,
        count(r.matching_homes),
        formatPsf(r.median_psf, 2),
        formatPsf(r.median_rent),
        r.median_remaining_lease == null ? '–' : `${r.median_remaining_lease} yrs`,
        distance(r.median_mrt_m),
        count(r.total_tx_samples),
        r.deep_link,
      ]
    : [
        r.area,
        count(r.matching_homes),
        formatPsf(r.median_psf, 0),
        formatPsfPerLeaseYr(r.median_psf_per_lease_yr),
        money(r.median_price),
        r.median_remaining_lease == null ? '–' : `${r.median_remaining_lease} yrs`,
        distance(r.median_mrt_m),
        count(r.total_tx_samples),
        r.deep_link,
      ]))
  const table = fmt === 'markdown'
    ? renderMarkdownTable(headers, rows)
    : renderTable(headers, rows, new Set(rent ? [1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6, 7]))
  return [table, '', ...provenanceLines(res.provenance)].join('\n')
}

export function runQuery(argv) {
  const { values: v, positionals } = parseArgs({
    args: argv,
    strict: true,
    allowPositionals: true,
    options: {
      help: { type: 'boolean', short: 'h' },
      data: { type: 'string' },
      market: { type: 'string' },
      class: { type: 'string', multiple: true },
      town: { type: 'string', multiple: true },
      flat: { type: 'string' },
      tenure: { type: 'string' },
      'min-price': { type: 'string' },
      'max-price': { type: 'string' },
      'min-psf': { type: 'string' },
      'max-psf': { type: 'string' },
      'min-yield': { type: 'string' },
      'max-yield': { type: 'string' },
      'min-lease': { type: 'string' },
      'max-mrt': { type: 'string' },
      'min-tx': { type: 'string' },
      'min-sale-tx': { type: 'string' },
      'min-rent-tx': { type: 'string' },
      sort: { type: 'string' },
      asc: { type: 'boolean' },
      desc: { type: 'boolean' },
      limit: { type: 'string' },
      all: { type: 'boolean' },
      'site-url': { type: 'string' },
      format: { type: 'string' },
    },
  })

  if (v.help) return { exitCode: 0, output: USAGE }
  if (!v.data) throw new Error('Missing required --data <dir> flag')

  let subcommand = 'screen'
  let rest = positionals
  if (positionals.length > 0) {
    if (SUBCOMMANDS.has(positionals[0])) {
      subcommand = positionals[0]
      rest = positionals.slice(1)
    } else {
      throw new Error(`Unknown subcommand "${positionals[0]}". Expected one of: screen, home, compare, areas`)
    }
  }

  // Strictly enforce per-subcommand allowed flags before executing anything.
  const allowed = ALLOWED_FLAGS[subcommand]
  for (const [flag, val] of Object.entries(v)) {
    if (val !== undefined && !allowed.has(flag)) {
      throw new Error(`Flag --${flag} is not valid for the "${subcommand}" subcommand`)
    }
  }

  const format = v.format ?? 'table'
  if (!FORMATS.has(format)) throw new Error(`Invalid --format "${format}". Expected table, markdown, or json`)
  const siteUrl = validateSiteUrl(v['site-url'] ?? '')
  if (v.asc && v.desc) throw new Error('Cannot pass both --asc and --desc')

  const market = v.market ?? 'sale'
  if (!MARKETS.has(market)) throw new Error(`Invalid --market "${market}". Expected sale or rent`)
  if (v.tenure && !TENURES.has(v.tenure)) throw new Error(`Invalid --tenure "${v.tenure}". Expected freehold or leasehold`)

  const limit = parseNumberFlag(v.limit, 'limit', { min: 1, max: 10000, integer: true }) ?? 20
  const classes = parseClasses(v.class)
  const towns = parseListFlag(v.town)
  const minPrice = parseNumberFlag(v['min-price'], 'min-price', { min: 0 })
  const maxPrice = parseNumberFlag(v['max-price'], 'max-price', { min: 0 })
  const minPsf = parseNumberFlag(v['min-psf'], 'min-psf', { min: 0 })
  const maxPsf = parseNumberFlag(v['max-psf'], 'max-psf', { min: 0 })
  const minYield = parsePercentFlag(v['min-yield'], 'min-yield')
  const maxYield = parsePercentFlag(v['max-yield'], 'max-yield')
  const minLease = parseNumberFlag(v['min-lease'], 'min-lease', { min: 0, max: 999 })
  const maxMrt = parseNumberFlag(v['max-mrt'], 'max-mrt', { min: 0 })
  const minTx = parseNumberFlag(v['min-tx'], 'min-tx', { min: 0, integer: true })
  const minSaleTx = parseNumberFlag(v['min-sale-tx'], 'min-sale-tx', { min: 0, integer: true })
  const minRentTx = parseNumberFlag(v['min-rent-tx'], 'min-rent-tx', { min: 0, integer: true })
  validateRangeOrder(minPrice, maxPrice, 'price')
  validateRangeOrder(minPsf, maxPsf, 'psf')
  validateRangeOrder(minYield, maxYield, 'yield')

  const direction = v.asc ? 'asc' : v.desc ? 'desc' : null
  const dataset = openHomesData(v.data)

  if (subcommand === 'screen') {
    if (rest.length) throw new Error(`Unexpected positional argument for screen: "${rest[0]}"`)
    if (v.sort && !SCREEN_SORTS.has(v.sort)) {
      throw new Error(`Invalid --sort "${v.sort}". Expected one of: ${[...SCREEN_SORTS].join(', ')}`)
    }
    const result = screenHomes(dataset, {
      market,
      classes,
      towns,
      flat: v.flat,
      tenure: v.tenure ?? null,
      minPrice,
      maxPrice,
      minPsf,
      maxPsf,
      minYield,
      maxYield,
      minLease,
      maxMrt,
      minTx,
      minSaleTx,
      minRentTx,
      sort: v.sort ?? undefined,
      direction,
      limit,
      siteUrl,
    })
    return { exitCode: 0, result, output: formatScreen(result, format) }
  }

  if (subcommand === 'home') {
    if (!rest.length) throw new Error('home subcommand requires <id-or-name>')
    const target = rest.join(' ')
    const result = homeDossier(dataset, target, { flat: v.flat, limit, siteUrl })
    return { exitCode: 0, result, output: formatHome(result, format) }
  }

  if (subcommand === 'compare') {
    const targets = parseListFlag(rest)
    const result = compareHomes(dataset, targets, { market, flat: v.flat, siteUrl })
    return { exitCode: 0, result, output: formatCompare(result, format) }
  }

  if (subcommand === 'areas') {
    if (v.sort && !AREA_SORTS.has(v.sort)) {
      throw new Error(`Invalid --sort "${v.sort}". Expected one of: ${[...AREA_SORTS].join(', ')}`)
    }
    const areaArgs = parseListFlag(rest)
    if (v.all && areaArgs.length) throw new Error('Pass either town names or --all to areas, not both')
    const result = summarizeAreas(dataset, areaArgs, {
      all: Boolean(v.all),
      market,
      classes,
      flat: v.flat,
      tenure: v.tenure ?? null,
      minPrice,
      maxPrice,
      minPsf,
      maxPsf,
      minYield,
      maxYield,
      minLease,
      maxMrt,
      minTx,
      minSaleTx,
      minRentTx,
      sort: v.sort ?? undefined,
      direction,
      limit,
      siteUrl,
    })
    return { exitCode: 0, result, output: formatAreas(result, format) }
  }

  throw new Error(`Unhandled subcommand "${subcommand}"`)
}

if (process.argv[1] === import.meta.filename) {
  try {
    const { exitCode, output } = runQuery(process.argv.slice(2))
    console.log(output)
    process.exit(exitCode)
  } catch (err) {
    console.error(`Error: ${err.message}`)
    process.exit(1)
  }
}
