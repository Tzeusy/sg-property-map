#!/usr/bin/env node
// Reproducible Null-Alternative Task Benchmark Harness (Claim C7).
// Runs 8 deterministic Singapore housing-research tasks through home-data.mjs / query.mjs
// and records factual coverage, provenance, deep-link validity, and yield withholding explanations.
// Zero external dependencies (Node 22 stdlib only). NEVER fails on wall-clock time.
//
// Usage:
//   node web/tools/task-bench.mjs --data <dir> [--out <path>] [--mode singapore|synthetic] [--site-url <url>]
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'
import { performance } from 'node:perf_hooks'
import { parseArgs } from 'node:util'
import {
  CLASS_BY_KEY,
  homeFigures,
  isSafeDeepLink,
  isValidIsoDate,
  openHomesData,
  validateSiteUrl,
} from './lib/home-data.mjs'
import {
  compareHomes,
  homeDossier,
  screenHomes,
  summarizeAreas,
} from './query.mjs'

const MODES = new Set(['singapore', 'synthetic'])

const MANUAL_NULL_ALTERNATIVES = {
  T1: {
    sources_required: ['HDB Resale Flat Prices CSV (data.gov.sg)', 'LTA Train Station Coordinates', 'OneMap / HDB Map Services'],
    manual_steps: 7,
    estimated_manual_minutes: 25,
    typical_manual_workflow: 'Download HDB resale CSV, filter Queenstown & Tampines + 4 ROOM + recent 12-36m, aggregate block medians, geocode each block, compute Haversine distance to MRT stations, filter <=600m and $700k-$950k, compare town medians.',
    error_modes_avoided: ['Mixing 3-room/5-room transactions into 4-room block averages', 'Leaking HDB blocks with zero 4-room sales', 'Using stale unwindowed multi-year medians'],
  },
  T2: {
    sources_required: ['URA Private Residential Sales (REALIS)', 'URA Private Residential Rentals (REALIS)', 'Project Tenure / Lease Records'],
    manual_steps: 8,
    estimated_manual_minutes: 30,
    typical_manual_workflow: 'Look up Marina One Residences, One Shenton, and V on Shenton separately across URA sales and rentals, compute 12m medians and YoY PSF deltas, cross-check sold vs rented median floor areas before computing gross yield, align dates.',
    error_modes_avoided: ['Reporting a spurious gross yield when rented units are >25% larger/smaller than sold units (e.g. Marina One Residences)', 'Silently comparing mismatched 12m vs 36m periods'],
  },
  T3: {
    sources_required: ['URA Private Residential Sales', 'Tenure / Freehold Registry', 'LTA MRT Station List'],
    manual_steps: 6,
    estimated_manual_minutes: 20,
    typical_manual_workflow: 'Filter private condo sales by freehold tenure and <=$2.5M, geocode projects, compute straight-line distance to every MRT station, deduplicate project medians, sort by PSF.',
    error_modes_avoided: ['Confusing 999-year leasehold with freehold', 'Including unverified/failed geocodes in distance filters'],
  },
  T4: {
    sources_required: ['HDB Resale Flat Prices CSV (data.gov.sg)'],
    manual_steps: 5,
    estimated_manual_minutes: 15,
    typical_manual_workflow: 'Filter HDB resale records to 4 ROOM in the active rolling window, compute per-block median PSF, then aggregate median-of-block PSF by HDB town and rank top 5.',
    error_modes_avoided: ['Double-counting high-volume blocks vs town-level block medians', 'Mixing flat types across towns'],
  },
  T5: {
    sources_required: ['URA Private Sales', 'URA Private Rentals'],
    manual_steps: 8,
    estimated_manual_minutes: 35,
    typical_manual_workflow: 'Join URA sale and rental medians by project name, filter >=5 sale & >=5 rent samples, exclude open-ended rental floor-area bands (>300 sqm), check <=25% floor-area parity, compute annualized rent PSF / sale PSF >=4.0%.',
    error_modes_avoided: ['Computing rent PSF from open-ended area bands', 'False high yields from 1-2 outlier transactions or area mismatch'],
  },
  T6: {
    sources_required: ['HDB Resale Flat Prices CSV', 'Lease Commencement Data', 'LTA MRT Station Coordinates'],
    manual_steps: 6,
    estimated_manual_minutes: 20,
    typical_manual_workflow: 'Parse lease commencement years into remaining lease as of publication year, filter >=85 years left and <=$800k, geocode blocks, measure MRT distance <=500m, sort by PSF.',
    error_modes_avoided: ['Using stale remaining-lease text from old sale records instead of lease_end - as_of_year'],
  },
  T7: {
    sources_required: ['URA Private Residential Rentals (REALIS)'],
    manual_steps: 5,
    estimated_manual_minutes: 15,
    typical_manual_workflow: 'Query D09, D10, and D11 rental contracts, map floor-area bands to midpoints, exclude open-ended bands, compute project median rent PSF, sort ascending.',
    error_modes_avoided: ['Treating open-ended >300 sqm floor-area bounds as exact areas'],
  },
  T8: {
    sources_required: ['URA Sales & Rentals Transaction Logs', 'Project Provenance / Source Window Metadata'],
    manual_steps: 5,
    estimated_manual_minutes: 15,
    typical_manual_workflow: 'Pull individual transaction history for one home, distinguish exact sale areas from rental band midpoints and open-ended bounds, compute per-row PSF safely, attach publication dates and caveats.',
    error_modes_avoided: ['Computing misleading per-row PSF on open-ended rental area bands', 'Losing transaction-level audit trail behind opaque averages'],
  },
}

function hasCompleteProvenance(prov) {
  if (!prov || typeof prov !== 'object') return false
  if (typeof prov.revision !== 'string' || !prov.revision) return false
  if (!isValidIsoDate(prov.as_of)) return false
  if (!isValidIsoDate(prov.checked_date)) return false
  if (!prov.source_windows || typeof prov.source_windows !== 'object') return false
  for (const k of ['sale_hdb', 'sale_private', 'rent_hdb', 'rent_private']) {
    if (!(k in prov.source_windows)) return false
  }
  if (!Number.isInteger(prov.total_matching) || prov.total_matching < 0) return false
  if (!Array.isArray(prov.caveats) || prov.caveats.length === 0) return false
  return true
}

function checkNullYields(rows) {
  let checked = 0
  let explained = 0
  for (const r of rows) {
    if (r.yield == null) {
      checked++
      if (typeof r.yield_explanation === 'string' && r.yield_explanation.startsWith('withheld:')) {
        explained++
      }
    }
  }
  return { checked, explained, allExplained: checked === explained }
}

/** Verifies rows keep non-thin before thin and stay monotonically sorted within each partition. */
function isSortedWithThinPartition(rows, getter, asc = true) {
  let seenThin = false
  for (let k = 0; k < rows.length; k++) {
    const r = rows[k]
    const val = getter(r)
    if (val == null || !Number.isFinite(val)) return false
    if (r.thin) seenThin = true
    else if (seenThin) return false
    if (k > 0 && Boolean(rows[k - 1].thin) === Boolean(r.thin)) {
      const prev = getter(rows[k - 1])
      if (asc ? prev > val : prev < val) return false
    }
  }
  return rows.length > 0
}

function selectTargetsForMode(dataset, mode) {
  if (mode === 'singapore') {
    return {
      t1Towns: ['Queenstown', 'Tampines'],
      t2Compare: ['Marina One Residences', 'One Shenton', 'V on Shenton'],
      t4Limit: 5,
      t7Districts: ['D09', 'D10', 'D11'],
      t8Home: 'Marina One Residences',
    }
  }

  // Synthetic mode: deterministically discover matching towns, 3 private condos, rental districts, and an audit home.
  const h = dataset.homes
  const f4 = dataset.getFlatTypeEntry('4 ROOM')
  const hdb4TownCounts = new Map()
  if (f4) {
    for (let k = 0; k < f4.data.homes.length; k++) {
      const i = f4.data.homes[k]
      const area = h.area[i]
      if (h.cls[i] === 0 && area && f4.data.sale_n[k] > 0 && f4.data.price[k] >= 700000 && f4.data.price[k] <= 950000 && h.loc[i] !== 2 && h.station_m[i] != null && h.station_m[i] <= 600) {
        hdb4TownCounts.set(area, (hdb4TownCounts.get(area) ?? 0) + 1)
      }
    }
  }
  const t1Towns = [...hdb4TownCounts.keys()].sort().slice(0, 2)

  const privateCondos = []
  for (let i = 0; i < h.id.length; i++) {
    if (h.cls[i] === 1 || h.cls[i] === 3) privateCondos.push(h.id[i])
  }
  // Prefer including both withheld-yield and positive-yield condos when present.
  const withheld = privateCondos.filter((id) => h.yld[dataset.idToIndex.get(id)] == null)
  const positive = privateCondos.filter((id) => h.yld[dataset.idToIndex.get(id)] != null)
  const t2Compare = [...withheld.slice(0, 2), ...positive.slice(0, 2)].slice(0, 3)

  const hdb4AllTowns = new Set()
  if (f4) {
    for (let k = 0; k < f4.data.homes.length; k++) {
      const i = f4.data.homes[k]
      if (h.cls[i] === 0 && h.area[i] && f4.data.sale_n[k] > 0) hdb4AllTowns.add(h.area[i])
    }
  }

  const rentDistricts = new Set()
  for (let i = 0; i < h.id.length; i++) {
    if (h.cls[i] !== 0 && h.area[i] && h.rent_psf[i] != null) rentDistricts.add(h.area[i])
  }

  let t8Home = privateCondos[0] ?? h.id[0]
  for (const id of privateCondos) {
    const idx = dataset.idToIndex.get(id)
    if (dataset.getTransactions(idx).m.length > 0) {
      t8Home = id
      break
    }
  }

  return {
    t1Towns,
    t2Compare,
    t4Limit: Math.min(5, Math.max(1, hdb4AllTowns.size)),
    t7Districts: [...rentDistricts].sort().slice(0, 3),
    t8Home,
  }
}

export function runTaskBenchmark(dataset, { mode = 'singapore', siteUrl = '' } = {}) {
  if (!MODES.has(mode)) throw new Error(`Invalid --mode "${mode}". Expected singapore or synthetic`)
  const safeSiteUrl = validateSiteUrl(siteUrl)
  const targets = selectTargetsForMode(dataset, mode)
  const tasks = []

  const runTask = (id, name, fn) => {
    const t0 = performance.now()
    let outcome
    let caughtError = null
    try {
      outcome = fn()
    } catch (err) {
      caughtError = err instanceof Error ? err.message : String(err)
    }
    const durationMs = Math.round((performance.now() - t0) * 100) / 100

    if (caughtError != null) {
      tasks.push({
        id,
        name,
        passed: false,
        error: caughtError,
        matched_count: 0,
        sample_count: 0,
        provenance_complete: false,
        deep_links_valid: false,
        null_yields_checked: 0,
        null_yields_explained: 0,
        deep_link: null,
        checks: { execution_succeeded: false },
        summary: null,
        null_alternative: {
          baseline_kind: 'documented_manual_null_alternative',
          ...MANUAL_NULL_ALTERNATIVES[id],
        },
        advisory_duration_ms: durationMs,
      })
      return
    }

    const checks = outcome.checks
    const allChecksPass = Object.values(checks).every(Boolean)
    const links = outcome.deepLinks ?? []
    const deepLinksValid = links.length > 0 && links.every(isSafeDeepLink)
    const provenanceOk = (outcome.provenances ?? []).length > 0 && outcome.provenances.every(hasCompleteProvenance)
    const nullCheck = outcome.nullCheck ?? { checked: 0, explained: 0, allExplained: true }
    const passed = allChecksPass && deepLinksValid && provenanceOk && nullCheck.allExplained

    tasks.push({
      id,
      name,
      passed,
      matched_count: outcome.matchedCount,
      sample_count: outcome.sampleCount,
      provenance_complete: provenanceOk,
      deep_links_valid: deepLinksValid,
      null_yields_checked: nullCheck.checked,
      null_yields_explained: nullCheck.explained,
      deep_link: links[0] ?? null,
      checks,
      summary: outcome.summary,
      null_alternative: {
        baseline_kind: 'documented_manual_null_alternative',
        ...MANUAL_NULL_ALTERNATIVES[id],
      },
      advisory_duration_ms: durationMs,
    })
  }

  // T1: Queenstown vs Tampines 4-room HDB <=600m MRT in $700k-$950k budget
  runTask('T1', 'Queenstown vs Tampines 4-room HDB <=600m MRT in $700k-$950k budget', () => {
    const areaRes = summarizeAreas(dataset, targets.t1Towns, {
      market: 'sale',
      classes: [CLASS_BY_KEY.hdb],
      flat: '4 ROOM',
      minPrice: 700000,
      maxPrice: 950000,
      maxMrt: 600,
      siteUrl: safeSiteUrl,
    })
    const screenRes = screenHomes(dataset, {
      market: 'sale',
      classes: [CLASS_BY_KEY.hdb],
      towns: targets.t1Towns,
      flat: '4 ROOM',
      minPrice: 700000,
      maxPrice: 950000,
      maxMrt: 600,
      sort: 'psf',
      direction: 'asc',
      limit: 50,
      siteUrl: safeSiteUrl,
    })
    const hasScreenRows = screenRes.rows.length > 0
    const strictFlatOk = hasScreenRows && screenRes.rows.every((r) => {
      const idx = dataset.idToIndex.get(r.id)
      const fig = homeFigures(dataset, idx, '4 ROOM')
      return dataset.homes.cls[idx] === 0 && fig.flat_member && fig.sale_n > 0
    })
    const boundsOk = hasScreenRows && screenRes.rows.every((r) => r.price >= 700000 && r.price <= 950000 && r.station_m != null && r.station_m <= 600)
    const bothTownsMatched = targets.t1Towns.length >= 2 && areaRes.rows.every((r) => r.matching_homes > 0 && r.median_psf != null)
    const sampleCount = screenRes.stats.total_sale_samples
    return {
      matchedCount: screenRes.provenance.total_matching,
      sampleCount,
      provenances: [areaRes.provenance, screenRes.provenance],
      deepLinks: [screenRes.deep_link, ...areaRes.rows.map((r) => r.deep_link)],
      nullCheck: checkNullYields(screenRes.rows),
      checks: {
        both_towns_have_matches: bothTownsMatched,
        screen_rows_non_empty: hasScreenRows,
        strict_4_room_membership_enforced: strictFlatOk,
        budget_and_mrt_constraints_satisfied: boundsOk,
        sample_counts_positive: sampleCount > 0,
      },
      summary: Object.fromEntries(areaRes.rows.map((r) => [r.area, { matching_homes: r.matching_homes, median_psf: r.median_psf, median_price: r.median_price, total_tx_samples: r.total_tx_samples }])),
    }
  })

  // T2: D01 3-condo comparison (Marina One Residences, One Shenton, V on Shenton)
  runTask('T2', 'D01 3-condo comparison (sale PSF, yield/withheld reason, 12m change, lease)', () => {
    const cmp = compareHomes(dataset, targets.t2Compare, { market: 'sale', siteUrl: safeSiteUrl })
    const allHaveCore = cmp.homes.every((x) => x.psf != null && x.lease_label !== 'Unknown')
    const hasPositiveYield = cmp.homes.some((x) => x.yield != null && x.yield > 0)
    const anyNullExplained = cmp.homes.every((x) => x.yield != null || (typeof x.yield_explanation === 'string' && x.yield_explanation.startsWith('withheld:')))
    const hasWithheldCase = cmp.homes.some((x) => x.yield == null && typeof x.yield_explanation === 'string' && x.yield_explanation.includes('withheld:'))
    const sampleCount = cmp.homes.reduce((sum, x) => sum + x.sale_n + x.rent_n, 0)
    const checks = {
      all_three_homes_resolved: cmp.homes.length === 3,
      core_sale_psf_and_lease_present: allHaveCore,
      at_least_one_positive_yield: hasPositiveYield,
      null_yields_explicitly_explained: anyNullExplained,
      withheld_yield_case_verified: hasWithheldCase,
    }
    if (mode === 'singapore') {
      checks.singapore_area_mismatch_explained = cmp.homes.some(
        (x) => x.yield == null && typeof x.yield_explanation === 'string' && x.yield_explanation.includes('>25%') && x.yield_explanation.includes('sqft'),
      )
      checks.singapore_12m_change_present = cmp.homes.every((x) => x.change_12m != null)
    }
    return {
      matchedCount: cmp.homes.length,
      sampleCount,
      provenances: [cmp.provenance],
      deepLinks: [cmp.deep_link, ...cmp.homes.map((x) => x.deep_link)],
      nullCheck: checkNullYields(cmp.homes),
      checks,
      summary: cmp.homes.map((x) => ({
        name: x.name,
        psf: x.psf,
        change_12m: x.change_12m,
        yield: x.yield,
        yield_explanation: x.yield_explanation,
        lease: x.lease_label,
      })),
    }
  })

  // T3: Freehold condos under $2.5M within 500m of MRT
  runTask('T3', 'Freehold condos under $2.5M within 500m of MRT', () => {
    const res = screenHomes(dataset, {
      market: 'sale',
      classes: [CLASS_BY_KEY.condo],
      tenure: 'freehold',
      maxPrice: 2500000,
      maxMrt: 500,
      sort: 'psf',
      direction: 'asc',
      limit: 20,
      siteUrl: safeSiteUrl,
    })
    const hasRows = res.rows.length > 0
    const allFreehold = hasRows && res.rows.every((r) => r.lease_end === 0 && (r.class === 'Condo' || r.class === 'Mixed'))
    const allInBounds = hasRows && res.rows.every((r) => r.price != null && r.price <= 2500000 && r.station_m != null && r.station_m <= 500)
    const sortedOk = isSortedWithThinPartition(res.rows, (r) => r.psf, true)
    return {
      matchedCount: res.provenance.total_matching,
      sampleCount: res.stats.total_sale_samples,
      provenances: [res.provenance],
      deepLinks: [res.deep_link, ...res.rows.slice(0, 5).map((r) => r.deep_link)],
      nullCheck: checkNullYields(res.rows),
      checks: {
        has_matches: hasRows,
        all_freehold_condos: allFreehold,
        price_and_mrt_constraints_satisfied: allInBounds,
        sorted_asc_with_thin_partition: sortedOk,
      },
      summary: {
        total_matching: res.provenance.total_matching,
        top_3: res.rows.slice(0, 3).map((r) => ({ name: r.name, area: r.area, psf: r.psf, price: r.price, station_m: r.station_m })),
      },
    }
  })

  // T4: Top 5 HDB towns by 4-room resale PSF (area summary)
  runTask('T4', 'Top 5 HDB towns by 4-room resale PSF', () => {
    const res = summarizeAreas(dataset, [], {
      all: true,
      market: 'sale',
      classes: [CLASS_BY_KEY.hdb],
      flat: '4 ROOM',
      sort: 'psf',
      direction: 'desc',
      limit: targets.t4Limit,
      siteUrl: safeSiteUrl,
    })
    const hasRows = res.rows.length > 0
    const sortedDesc = hasRows && res.rows.every((r, k) => k === 0 || (res.rows[k - 1].median_psf >= r.median_psf))
    const allNonEmpty = hasRows && res.rows.every((r) => r.matching_homes > 0 && r.median_psf != null && r.total_tx_samples > 0)
    const sampleCount = res.rows.reduce((sum, r) => sum + r.total_tx_samples, 0)
    return {
      matchedCount: res.rows.length,
      sampleCount,
      provenances: [res.provenance],
      deepLinks: res.rows.map((r) => r.deep_link),
      nullCheck: { checked: 0, explained: 0, allExplained: true },
      checks: {
        expected_town_count_returned: res.rows.length === targets.t4Limit,
        sorted_descending_by_median_psf: sortedDesc,
        all_towns_have_positive_samples: allNonEmpty,
      },
      summary: res.rows.map((r) => ({ area: r.area, matching_homes: r.matching_homes, median_psf: r.median_psf, median_price: r.median_price, total_tx_samples: r.total_tx_samples })),
    }
  })

  // T5: Private condos with gross yield >= 4.0% and >= 5 sale & >= 5 rent samples
  runTask('T5', 'Private condos with gross yield >= 4.0% and >= 5 sale & >= 5 rent samples', () => {
    const res = screenHomes(dataset, {
      market: 'sale',
      classes: [CLASS_BY_KEY.condo],
      minYield: 0.04,
      minSaleTx: 5,
      minRentTx: 5,
      sort: 'yield',
      direction: 'desc',
      limit: 20,
      siteUrl: safeSiteUrl,
    })
    const hasRows = res.rows.length > 0
    const allQualify = hasRows && res.rows.every((r) => (r.class === 'Condo' || r.class === 'Mixed') && r.yield != null && r.yield >= 0.04 && r.sale_n >= 5 && r.rent_n >= 5)
    const sortedDesc = isSortedWithThinPartition(res.rows, (r) => r.yield, false)
    return {
      matchedCount: res.provenance.total_matching,
      sampleCount: res.stats.total_sale_samples + res.stats.total_rent_samples,
      provenances: [res.provenance],
      deepLinks: [res.deep_link, ...res.rows.slice(0, 5).map((r) => r.deep_link)],
      nullCheck: checkNullYields(res.rows),
      checks: {
        has_matches: hasRows,
        yield_and_dual_sample_thresholds_met: allQualify,
        sorted_descending_by_yield: sortedDesc,
      },
      summary: {
        total_matching: res.provenance.total_matching,
        top_3: res.rows.slice(0, 3).map((r) => ({ name: r.name, area: r.area, yield: r.yield, sale_n: r.sale_n, rent_n: r.rent_n })),
      },
    }
  })

  // T6: Young HDB blocks (>= 85 yrs lease left) under $800k within 500m MRT
  runTask('T6', 'Young HDB blocks (>= 85 yrs lease left) under $800k within 500m MRT', () => {
    const res = screenHomes(dataset, {
      market: 'sale',
      classes: [CLASS_BY_KEY.hdb],
      minLease: 85,
      maxPrice: 800000,
      maxMrt: 500,
      sort: 'psf',
      direction: 'asc',
      limit: 20,
      siteUrl: safeSiteUrl,
    })
    const hasRows = res.rows.length > 0
    const allQualify = hasRows && res.rows.every((r) => r.class === 'HDB' && r.lease_years_left != null && r.lease_years_left >= 85 && r.price != null && r.price <= 800000 && r.station_m != null && r.station_m <= 500)
    const sortedOk = isSortedWithThinPartition(res.rows, (r) => r.psf, true)
    return {
      matchedCount: res.provenance.total_matching,
      sampleCount: res.stats.total_sale_samples,
      provenances: [res.provenance],
      deepLinks: [res.deep_link, ...res.rows.slice(0, 5).map((r) => r.deep_link)],
      nullCheck: checkNullYields(res.rows),
      checks: {
        has_matches: hasRows,
        lease_price_and_mrt_constraints_met: allQualify,
        sorted_asc_with_thin_partition: sortedOk,
      },
      summary: {
        total_matching: res.provenance.total_matching,
        top_3: res.rows.slice(0, 3).map((r) => ({ name: r.name, area: r.area, psf: r.psf, price: r.price, lease_years_left: r.lease_years_left, station_m: r.station_m })),
      },
    }
  })

  // T7: Private rentals in D09/D10/D11 sorted by rent PSF
  runTask('T7', 'Private rentals in D09/D10/D11 sorted by rent PSF', () => {
    const res = screenHomes(dataset, {
      market: 'rent',
      classes: [CLASS_BY_KEY.condo, CLASS_BY_KEY.landed],
      towns: targets.t7Districts,
      sort: 'psf',
      direction: 'asc',
      limit: 20,
      siteUrl: safeSiteUrl,
    })
    const hasRows = res.rows.length > 0
    const allowedAreas = new Set(targets.t7Districts.map((d) => d.toLowerCase()))
    const allQualify = hasRows && res.rows.every((r) => r.class !== 'HDB' && allowedAreas.has((r.area || '').toLowerCase()) && r.rent_psf != null)
    const sortedOk = isSortedWithThinPartition(res.rows, (r) => r.rent_psf, true)
    return {
      matchedCount: res.provenance.total_matching,
      sampleCount: res.stats.total_rent_samples,
      provenances: [res.provenance],
      deepLinks: [res.deep_link, ...res.rows.slice(0, 5).map((r) => r.deep_link)],
      nullCheck: checkNullYields(res.rows),
      checks: {
        has_matches: hasRows,
        all_private_in_target_districts_with_rent_psf: allQualify,
        sorted_asc_with_thin_partition: sortedOk,
      },
      summary: {
        total_matching: res.provenance.total_matching,
        districts: targets.t7Districts,
        top_3: res.rows.slice(0, 3).map((r) => ({ name: r.name, area: r.area, rent_psf: r.rent_psf, rent: r.rent, rent_n: r.rent_n })),
      },
    }
  })

  // T8: Single-home shard transaction audit (per-row PSF + provenance fields present)
  runTask('T8', 'Single-home shard transaction audit (per-row PSF + provenance)', () => {
    const dossier = homeDossier(dataset, targets.t8Home, { limit: 25, siteUrl: safeSiteUrl })
    const rows = dossier.home.transactions.rows
    const hasRows = rows.length > 0
    const hasPositivePsf = rows.some((t) => Number.isFinite(t.psf) && t.psf > 0)
    const psfInvariantOk = hasRows && rows.every((t) => {
      if (t.area_sqft == null || t.area_bound_code === 2 || t.area_bound_code === 3) return t.psf === null
      return Number.isFinite(t.psf) && t.psf > 0
    })
    const yieldExplainedOk = dossier.home.yield.available || (typeof dossier.home.yield.explanation === 'string' && dossier.home.yield.explanation.startsWith('withheld:'))
    const nullCheck = dossier.home.yield.available
      ? { checked: 0, explained: 0, allExplained: true }
      : { checked: 1, explained: yieldExplainedOk ? 1 : 0, allExplained: yieldExplainedOk }
    return {
      matchedCount: 1,
      sampleCount: dossier.home.transactions.total,
      provenances: [dossier.provenance],
      deepLinks: [dossier.home.deep_link],
      nullCheck,
      checks: {
        shard_transactions_loaded: hasRows,
        at_least_one_positive_psf_row: hasPositivePsf,
        per_row_psf_and_area_bounds_valid: psfInvariantOk,
        yield_present_or_explained: yieldExplainedOk,
      },
      summary: {
        home_id: dossier.home.id,
        name: dossier.home.name,
        total_transactions: dossier.home.transactions.total,
        audited_rows: rows.length,
        yield_available: dossier.home.yield.available,
        yield_explanation: dossier.home.yield.explanation,
      },
    }
  })

  const passedTasks = tasks.filter((t) => t.passed).length
  const totalTasks = tasks.length
  const provenanceComplete = tasks.every((t) => t.provenance_complete)
  const deepLinksValid = tasks.every((t) => t.deep_links_valid)
  const nullReasonsExplained = tasks.every((t) => t.null_yields_checked === t.null_yields_explained)
  const totalManualMinutes = tasks.reduce((sum, t) => sum + t.null_alternative.estimated_manual_minutes, 0)
  const totalAdvisoryMs = Math.round(tasks.reduce((sum, t) => sum + t.advisory_duration_ms, 0) * 100) / 100

  return {
    schema: 1,
    claim: 'C7',
    mode,
    dataset: {
      revision: dataset.manifest.revision,
      as_of: dataset.manifest.as_of,
      source_revision: dataset.manifest.source?.revision ?? null,
      homes_total: dataset.homes.id.length,
    },
    timing_note: 'advisory_duration_ms is recorded strictly as non-asserted operational metadata; benchmark pass/fail never asserts wall-clock timing.',
    summary: {
      passed_tasks: passedTasks,
      total_tasks: totalTasks,
      pass_rate: totalTasks ? Math.round((passedTasks / totalTasks) * 10000) / 10000 : 0,
      provenance_complete: provenanceComplete,
      deep_links_valid: deepLinksValid,
      null_reasons_explained: nullReasonsExplained,
      null_yields_checked: tasks.reduce((s, t) => s + t.null_yields_checked, 0),
      null_yields_explained: tasks.reduce((s, t) => s + t.null_yields_explained, 0),
      documented_manual_null_alternative_total_minutes: totalManualMinutes,
      advisory_total_duration_ms: totalAdvisoryMs,
    },
    tasks,
  }
}

export function runTaskBenchCli(argv) {
  const { values: v } = parseArgs({
    args: argv,
    strict: true,
    allowPositionals: false,
    options: {
      help: { type: 'boolean', short: 'h', default: false },
      data: { type: 'string' },
      out: { type: 'string' },
      mode: { type: 'string', default: 'singapore' },
      'site-url': { type: 'string', default: '' },
    },
  })

  if (v.help) {
    return {
      exitCode: 0,
      output: 'Usage: task-bench.mjs --data <dir> [--out <path>] [--mode singapore|synthetic] [--site-url <url>]\n',
    }
  }
  if (!v.data) throw new Error('Missing required --data <dir> flag')
  if (!MODES.has(v.mode)) throw new Error(`Invalid --mode "${v.mode}". Expected singapore or synthetic`)
  const siteUrl = validateSiteUrl(v['site-url'])

  const dataset = openHomesData(v.data)
  const report = runTaskBenchmark(dataset, { mode: v.mode, siteUrl })
  const json = `${JSON.stringify(report, null, 2)}\n`

  if (v.out) {
    mkdirSync(dirname(v.out), { recursive: true })
    writeFileSync(v.out, json, 'utf8')
  }

  const ok = report.summary.passed_tasks === report.summary.total_tasks
    && report.summary.provenance_complete
    && report.summary.deep_links_valid
    && report.summary.null_reasons_explained

  const lines = [
    `Task benchmark (${report.mode}, revision=${report.dataset.revision}, as_of=${report.dataset.as_of}): ${report.summary.passed_tasks}/${report.summary.total_tasks} passed`,
    `Provenance complete: ${report.summary.provenance_complete} | Deep links valid: ${report.summary.deep_links_valid} | Null yield reasons explained: ${report.summary.null_reasons_explained} (${report.summary.null_yields_explained}/${report.summary.null_yields_checked})`,
    ...report.tasks.map((t) => `  ${t.passed ? 'PASS' : 'FAIL'} ${t.id}: ${t.name} (matched=${t.matched_count}, samples=${t.sample_count})`),
  ]
  if (v.out) lines.push(`Wrote baseline report to ${v.out}`)

  return { exitCode: ok ? 0 : 1, report, output: v.out ? lines.join('\n') : json }
}

if (process.argv[1] === import.meta.filename) {
  try {
    const { exitCode, output } = runTaskBenchCli(process.argv.slice(2))
    console.log(output)
    process.exit(exitCode)
  } catch (err) {
    console.error(`Error: ${err.message}`)
    process.exit(1)
  }
}
