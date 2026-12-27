#!/usr/bin/env node
// Artifact & Operational Health Scorecard (Claim C8).
// Reports gzipped & raw byte counts, budget utilization vs web/budgets.json,
// inventory/location/footprint/thin-evidence health, freshness, and actionable alerts.
// Zero external dependencies (Node 22 stdlib only).
//
// Usage:
//   node web/tools/scorecard.mjs --data <dir> [--dist <web/dist>] [--today YYYY-MM-DD] [--warn-pct 80] [--format json|markdown]
import { existsSync, readdirSync, readFileSync, realpathSync, statSync } from 'node:fs'
import { join, resolve, sep } from 'node:path'
import { parseArgs } from 'node:util'
import { gunzipSync, gzipSync } from 'node:zlib'
import { measure as measureBudgets } from './budgets.mjs'
import {
  CLASS_NAMES,
  count,
  isValidIsoDate,
  MIN_SAMPLE,
  monthIso,
  monthLabel,
  openHomesData,
  resolveInside,
  SOURCE_KEYS,
  validateTransactionsProduct,
} from './lib/home-data.mjs'

const FORMATS = new Set(['json', 'markdown'])
const BUDGETS_PATH = join(import.meta.dirname, '../budgets.json')

function round1(v) {
  return Math.round(v * 10) / 10
}

function round2(v) {
  return Math.round(v * 100) / 100
}

function pct(part, total) {
  return total > 0 ? round2((part / total) * 100) : 0
}

function escMd(v) {
  return String(v ?? '').replace(/\r?\n|\r/g, ' ').replace(/\|/g, '\\|')
}

function walkFilesContained(dir, rootReal) {
  const out = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name)
    const real = realpathSync(full)
    if (real !== rootReal && !real.startsWith(rootReal + sep)) {
      throw new Error(`Font artifact escapes data root via symlink: ${entry.name}`)
    }
    const st = statSync(real)
    if (st.isDirectory()) out.push(...walkFilesContained(real, rootReal))
    else if (st.isFile()) out.push(real)
  }
  return out
}

function inspectFileBytes(filePath, label) {
  if (!existsSync(filePath)) throw new Error(`Missing declared artifact (${label}): ${filePath}`)
  const buf = readFileSync(filePath)
  const isGz = buf.length >= 2 && buf[0] === 0x1f && buf[1] === 0x8b
  let rawBuf
  if (isGz) {
    try {
      rawBuf = gunzipSync(buf)
    } catch (err) {
      throw new Error(`Corrupt gzip artifact (${label}): ${err.message}`)
    }
  } else {
    rawBuf = buf
  }
  if (filePath.endsWith('.json') || filePath.endsWith('.json.gz')) {
    try {
      JSON.parse(rawBuf.toString('utf8'))
    } catch (err) {
      throw new Error(`Corrupt JSON artifact (${label}): ${err.message}`)
    }
  }
  const rawBytes = rawBuf.length
  const gzipBytes = isGz ? buf.length : gzipSync(buf).length
  return {
    disk_bytes: buf.length,
    gzip_bytes: gzipBytes,
    raw_bytes: rawBytes,
    compressed: isGz,
    compression_ratio: rawBytes > 0 ? round2(gzipBytes / rawBytes) : 1,
  }
}

function budgetRowFromBytes(name, bytes, limitKib, warnPct) {
  const kib = Math.round(bytes / 102.4) / 10
  const ok = bytes <= limitKib * 1024
  const utilPct = limitKib > 0 ? round1((bytes / (limitKib * 1024)) * 100) : 0
  return {
    name,
    kib,
    limit_kib: limitKib,
    utilization_pct: utilPct,
    ok,
    warn: ok && utilPct >= warnPct,
  }
}

export function buildScorecard(dataDir, opts = {}) {
  const warnPct = opts.warnPct ?? 80
  const limits = opts.limits ?? JSON.parse(readFileSync(BUDGETS_PATH, 'utf8'))
  const dataset = openHomesData(dataDir)
  const root = dataset.root
  const manifest = dataset.manifest
  const checkedDate = opts.today ?? new Date().toISOString().slice(0, 10)
  if (!isValidIsoDate(checkedDate)) {
    throw new Error(`Invalid --today calendar date "${checkedDate}". Expected valid YYYY-MM-DD`)
  }

  // 1. Artifact byte counts (gzipped & raw) for every declared product + manifest + basemap + fonts
  const artifacts = {}
  const manifestBytes = inspectFileBytes(resolveInside(root, 'manifest.json'), 'manifest.json')
  artifacts.manifest = {
    path: 'manifest.json',
    ...manifestBytes,
  }

  let linkedTxTotal = 0
  let linkedSaleTotal = 0
  let linkedRentTotal = 0
  let actualMaxShardBytes = 0

  for (const [name, entry] of Object.entries(manifest.products).sort(([a], [b]) => (a < b ? -1 : 1))) {
    if (name === 'home_transactions') {
      validateTransactionsProduct(entry)
      const shardCount = entry.shards
      let totalGzip = 0
      let totalRaw = 0
      let maxShardGzip = 0
      let maxShardRaw = 0
      for (let s = 0; s < shardCount; s++) {
        const rel = entry.path.replace('{shard}', String(s))
        const full = resolveInside(root, rel)
        if (!existsSync(full)) throw new Error(`Missing declared transaction shard ${s}: ${rel}`)
        const buf = readFileSync(full)
        const isGz = buf.length >= 2 && buf[0] === 0x1f && buf[1] === 0x8b
        let rawBuf
        try {
          rawBuf = isGz ? gunzipSync(buf) : buf
        } catch (err) {
          throw new Error(`Corrupt gzip transaction shard ${s}: ${err.message}`)
        }
        let shardData
        try {
          shardData = JSON.parse(rawBuf.toString('utf8'))
        } catch (err) {
          throw new Error(`Corrupt JSON transaction shard ${s}: ${err.message}`)
        }
        for (const tx of Object.values(shardData)) {
          if (!tx || !Array.isArray(tx.k)) continue
          linkedTxTotal += tx.k.length
          for (let j = 0; j < tx.k.length; j++) {
            if (tx.k[j] === 1) linkedRentTotal++
            else linkedSaleTotal++
          }
        }
        const gzLen = isGz ? buf.length : gzipSync(buf).length
        const rawLen = rawBuf.length
        totalGzip += gzLen
        totalRaw += rawLen
        if (gzLen > maxShardGzip) maxShardGzip = gzLen
        if (rawLen > maxShardRaw) maxShardRaw = rawLen
      }
      actualMaxShardBytes = maxShardGzip
      artifacts[name] = {
        path: entry.path,
        version: entry.version ?? 1,
        shards: shardCount,
        gzip_bytes: totalGzip,
        raw_bytes: totalRaw,
        max_shard_gzip_bytes: maxShardGzip,
        max_shard_raw_bytes: maxShardRaw,
        compression_ratio: totalRaw > 0 ? round2(totalGzip / totalRaw) : 1,
      }
      continue
    }

    const full = resolveInside(root, entry.path)
    const info = inspectFileBytes(full, name)
    artifacts[name] = {
      path: entry.path,
      version: entry.version ?? 1,
      ...info,
    }
  }

  // Catalog pages (optional detail when catalog is present)
  if (dataset.catalog?.datasets?.length) {
    let pageCount = 0
    let pageGzip = 0
    let pageRaw = 0
    for (const ds of dataset.catalog.datasets) {
      for (const p of ds.pages ?? []) {
        const full = resolveInside(root, manifest.revision, p.path)
        if (!existsSync(full)) throw new Error(`Missing declared catalog page: ${p.path}`)
        const info = inspectFileBytes(full, `catalog:${p.path}`)
        pageCount++
        pageGzip += info.gzip_bytes
        pageRaw += info.raw_bytes
      }
    }
    artifacts.catalog_pages = {
      pages: pageCount,
      gzip_bytes: pageGzip,
      raw_bytes: pageRaw,
      compression_ratio: pageRaw > 0 ? round2(pageGzip / pageRaw) : 1,
    }
  }

  if (manifest.basemap?.path) {
    const basePath = resolveInside(root, manifest.basemap.path)
    if (!existsSync(basePath)) throw new Error(`Missing declared basemap: ${manifest.basemap.path}`)
    const bytes = statSync(basePath).size
    artifacts.basemap = {
      path: manifest.basemap.path,
      source_build: manifest.basemap.source_build ?? null,
      bytes,
    }
  }

  if (manifest.fonts) {
    const fontsDir = resolveInside(root, manifest.fonts)
    if (!existsSync(fontsDir) || !statSync(fontsDir).isDirectory()) {
      throw new Error(`Missing declared fonts directory: ${manifest.fonts}`)
    }
    const fontFiles = walkFilesContained(fontsDir, root)
    const totalBytes = fontFiles.reduce((sum, f) => sum + statSync(f).size, 0)
    artifacts.fonts = {
      path: manifest.fonts,
      files: fontFiles.length,
      bytes: totalBytes,
    }
  }

  // 2. Budget utilization against web/budgets.json
  const startupBytes = artifacts.home_index.disk_bytes + artifacts.manifest.disk_bytes
  let budgetRows
  let distChecked = false
  if (opts.dist) {
    const distDir = resolve(opts.dist)
    if (!existsSync(distDir) || !statSync(distDir).isDirectory()) {
      throw new Error(`Build dist directory does not exist: ${opts.dist}`)
    }
    distChecked = true
    const measured = measureBudgets(distDir, root, limits)
    budgetRows = measured.map((r) => {
      // Never trust stale manifest max_bytes: recompute data-side budgets strictly from actual disk bytes.
      if (r.name === 'startupHomes') {
        return budgetRowFromBytes('startupHomes', startupBytes, limits.startupHomes, warnPct)
      }
      if (r.name === 'homeTransactions') {
        return budgetRowFromBytes('homeTransactions', actualMaxShardBytes, limits.homeTransactions, warnPct)
      }
      const utilPct = r.limit > 0 ? round1((r.kib / r.limit) * 100) : 0
      return {
        name: r.name,
        kib: r.kib,
        limit_kib: r.limit,
        utilization_pct: utilPct,
        ok: r.ok,
        warn: r.ok && utilPct >= warnPct,
      }
    })
  } else {
    budgetRows = [
      budgetRowFromBytes('startupHomes', startupBytes, limits.startupHomes, warnPct),
      ...(manifest.products.home_transactions
        ? [budgetRowFromBytes('homeTransactions', actualMaxShardBytes, limits.homeTransactions, warnPct)]
        : []),
    ]
  }

  // 3. Home inventory, locations, footprints, thin evidence
  const h = dataset.homes
  const totalHomes = h.id.length
  const classCounts = [0, 0, 0, 0]
  let locOk = 0
  let locApprox = 0
  let locFailed = 0
  let saleEvidenced = 0
  let saleThin = 0
  let saleNone = 0
  let rentEvidenced = 0
  let rentThin = 0
  let rentNone = 0
  let eitherThin = 0
  let yieldAvailable = 0
  let yieldWithheld = 0

  for (let i = 0; i < totalHomes; i++) {
    const cls = h.cls[i]
    if (cls >= 0 && cls < classCounts.length) classCounts[cls]++
    if (h.loc[i] === 0) locOk++
    else if (h.loc[i] === 1) locApprox++
    else locFailed++

    const sn = h.sale_n[i] ?? 0
    const rn = h.rent_n[i] ?? 0
    const sThin = sn > 0 && sn < MIN_SAMPLE
    const rThin = rn > 0 && rn < MIN_SAMPLE
    if (sn > 0) saleEvidenced++
    else saleNone++
    if (sThin) saleThin++
    if (rn > 0) rentEvidenced++
    else rentNone++
    if (rThin) rentThin++
    if (sThin || rThin) eitherThin++
    if (h.yld[i] != null) yieldAvailable++
    else yieldWithheld++
  }

  const byClass = {}
  CLASS_NAMES.forEach((name, idx) => {
    byClass[name] = { count: classCounts[idx], pct: pct(classCounts[idx], totalHomes) }
  })

  const unverified = locApprox + locFailed
  const locations = {
    verified: locOk,
    approximate: locApprox,
    failed: locFailed,
    unverified,
    verified_pct: pct(locOk, totalHomes),
    unverified_pct: pct(unverified, totalHomes),
    failed_pct: pct(locFailed, totalHomes),
  }

  let footprints
  if (dataset.footprints && Array.isArray(dataset.footprints.shapes)) {
    const matchedIds = new Set(dataset.footprints.shapes.map((s) => s.i))
    const matched = matchedIds.size
    const unmatched = Math.max(0, totalHomes - matched)
    const c = manifest.counts ?? {}
    footprints = {
      available: true,
      matched_homes: matched,
      unmatched_homes: unmatched,
      match_rate_pct: pct(matched, totalHomes),
      shapes_total: dataset.footprints.shapes.length,
      breakdown: {
        inside: c.footprints_inside ?? null,
        near: c.footprints_near ?? null,
        site: c.footprints_site ?? null,
        none: c.footprints_none ?? unmatched,
        more_blocks: c.footprints_more_blocks ?? null,
      },
    }
  } else {
    footprints = {
      available: false,
      matched_homes: 0,
      unmatched_homes: totalHomes,
      match_rate_pct: 0,
      shapes_total: 0,
      breakdown: null,
    }
  }

  const thinEvidence = {
    threshold_min_samples: MIN_SAMPLE,
    sale: {
      with_evidence: saleEvidenced,
      thin_count: saleThin,
      thin_of_evidenced_pct: pct(saleThin, saleEvidenced),
      thin_of_all_pct: pct(saleThin, totalHomes),
      no_evidence: saleNone,
    },
    rent: {
      with_evidence: rentEvidenced,
      thin_count: rentThin,
      thin_of_evidenced_pct: pct(rentThin, rentEvidenced),
      thin_of_all_pct: pct(rentThin, totalHomes),
      no_evidence: rentNone,
    },
    either_thin_count: eitherThin,
    either_thin_pct: pct(eitherThin, totalHomes),
    yield_available_count: yieldAvailable,
    yield_withheld_count: yieldWithheld,
    yield_available_pct: pct(yieldAvailable, totalHomes),
  }

  // 4. Freshness check
  const sources = {}
  const staleSources = []
  const unknownSources = []
  for (const key of SOURCE_KEYS) {
    const end = manifest.end_month[key] ?? null
    const exp = manifest.expected_by[key] ?? null
    const isUnknown = end == null
    const isStale = isUnknown || (exp != null && exp < checkedDate)
    if (isUnknown) unknownSources.push(key)
    if (isStale) staleSources.push(key)
    sources[key] = {
      end_month: end,
      end_month_iso: monthIso(end),
      end_month_label: monthLabel(end),
      expected_by: exp,
      stale: isStale,
    }
  }
  const expectedDates = SOURCE_KEYS.map((k) => manifest.expected_by[k]).filter(Boolean).sort()
  const freshness = {
    as_of: manifest.as_of,
    checked_date: checkedDate,
    stale: staleSources.length > 0,
    stale_sources: staleSources,
    unknown_sources: unknownSources,
    earliest_expected_by: expectedDates[0] ?? null,
    sources,
  }

  // 5. Concise actionable alerts
  const bundleBudgets = new Set(['shell', 'engine', 'firstMap'])
  const alerts = []
  for (const b of budgetRows) {
    if (!b.ok) {
      alerts.push({
        severity: 'error',
        code: 'budget_exceeded',
        subject: b.name,
        message: `${b.name} is ${b.kib} KiB (${b.utilization_pct}% of ${b.limit_kib} KiB budget).`,
        action: `Reduce ${b.name} artifact size below ${b.limit_kib} KiB or review web/budgets.json with owner approval.`,
      })
    } else if (b.warn) {
      alerts.push({
        severity: 'warn',
        code: 'budget_near_limit',
        subject: b.name,
        message: `${b.name} is at ${b.utilization_pct}% of budget (${b.kib} / ${b.limit_kib} KiB, threshold ${warnPct}%).`,
        action: bundleBudgets.has(b.name)
          ? `Trim bundle dependencies or split code for ${b.name} before further changes exceed ${b.limit_kib} KiB.`
          : `Plan compaction or sharding headroom for ${b.name} before the next monthly data growth exceeds ${b.limit_kib} KiB.`,
      })
    }
  }

  if (freshness.stale) {
    alerts.push({
      severity: 'warn',
      code: 'data_stale',
      subject: staleSources.join(', '),
      message: `Stale or unknown source freshness as of ${checkedDate}: ${staleSources.join(', ')} (earliest expected_by ${freshness.earliest_expected_by ?? 'unknown'}).`,
      action: 'Run the monthly data refresh and home-products publish pipeline to refresh stale sources.',
    })
  }

  if (locations.failed > 0) {
    alerts.push({
      severity: 'warn',
      code: 'failed_locations',
      subject: 'locations',
      message: `${locations.failed} homes (${locations.failed_pct}%) failed location verification and are excluded from map & distance queries.`,
      action: 'Audit failed-location records in the residential catalog/geocoder and add verified coordinates.',
    })
  }

  if (footprints.available && footprints.match_rate_pct < 90) {
    alerts.push({
      severity: 'warn',
      code: 'low_footprint_coverage',
      subject: 'home_footprints',
      message: `Footprint match rate is ${footprints.match_rate_pct}% (${footprints.matched_homes}/${totalHomes} homes).`,
      action: 'Inspect unmatched homes against basemap building polygons and KNOWN_BLOCKS.',
    })
  }

  if (thinEvidence.sale.thin_of_evidenced_pct >= 25) {
    alerts.push({
      severity: 'warn',
      code: 'high_thin_evidence',
      subject: 'sale_evidence',
      message: `${thinEvidence.sale.thin_of_evidenced_pct}% of sale-evidenced homes have <${MIN_SAMPLE} sales in the rolling window.`,
      action: 'Verify transaction linkage and source completeness for low-volume projects.',
    })
  }

  const hasError = alerts.some((a) => a.severity === 'error')
  const hasWarn = alerts.some((a) => a.severity === 'warn')
  const status = hasError ? 'fail' : hasWarn ? 'warn' : 'ok'

  return {
    schema: 1,
    claim: 'C8',
    ok: !hasError,
    status,
    revision: manifest.revision,
    previous_revision: manifest.previous_revision ?? null,
    as_of: manifest.as_of,
    checked_date: checkedDate,
    warn_threshold_pct: warnPct,
    budgets: {
      dist_checked: distChecked,
      items: budgetRows,
    },
    artifacts,
    inventory: {
      homes_total: totalHomes,
      homes_by_class: byClass,
      transactions: {
        linked_total: linkedTxTotal,
        linked_sales: linkedSaleTotal,
        linked_rents: linkedRentTotal,
        manifest_tx_total: manifest.counts?.tx_total ?? null,
        manifest_tx_unlinked: manifest.counts?.tx_unlinked ?? null,
      },
      locations,
      footprints,
      thin_evidence: thinEvidence,
    },
    freshness,
    alerts,
  }
}

export function formatScorecardMarkdown(sc) {
  const lines = [
    `# Operational Health Scorecard (${escMd(sc.revision)})`,
    '',
    `- **Status**: \`${escMd(sc.status.toUpperCase())}\` | **As of**: ${escMd(sc.as_of)} | **Checked**: ${escMd(sc.checked_date)} | **Stale**: ${sc.freshness.stale ? 'YES' : 'no'}`,
    `- **Homes**: ${count(sc.inventory.homes_total)} (${Object.entries(sc.inventory.homes_by_class).map(([k, v]) => `${escMd(k)}: ${count(v.count)} (${v.pct}%)`).join(', ')})`,
    `- **Transactions**: ${count(sc.inventory.transactions.linked_total)} linked (${count(sc.inventory.transactions.linked_sales)} sales, ${count(sc.inventory.transactions.linked_rents)} rentals)${sc.inventory.transactions.manifest_tx_total != null ? ` / ${count(sc.inventory.transactions.manifest_tx_total)} raw total` : ''}`,
    `- **Locations**: ${count(sc.inventory.locations.verified)} verified (${sc.inventory.locations.verified_pct}%), ${count(sc.inventory.locations.unverified)} unverified (${sc.inventory.locations.approximate} approx, ${sc.inventory.locations.failed} failed)`,
    `- **Footprints**: ${sc.inventory.footprints.available ? `${count(sc.inventory.footprints.matched_homes)}/${count(sc.inventory.homes_total)} matched (${sc.inventory.footprints.match_rate_pct}%, ${count(sc.inventory.footprints.shapes_total)} shapes)` : 'not published'}`,
    `- **Thin evidence (<${sc.inventory.thin_evidence.threshold_min_samples} tx)**: sale ${count(sc.inventory.thin_evidence.sale.thin_count)}/${count(sc.inventory.thin_evidence.sale.with_evidence)} (${sc.inventory.thin_evidence.sale.thin_of_evidenced_pct}%), rent ${count(sc.inventory.thin_evidence.rent.thin_count)}/${count(sc.inventory.thin_evidence.rent.with_evidence)} (${sc.inventory.thin_evidence.rent.thin_of_evidenced_pct}%), yield available ${sc.inventory.thin_evidence.yield_available_pct}%`,
    '',
    '## Budgets',
    '',
    '| Budget | Current (KiB) | Limit (KiB) | Utilization | State |',
    '| --- | --- | --- | --- | --- |',
    ...sc.budgets.items.map((b) => `| ${escMd(b.name)} | ${b.kib} | ${b.limit_kib} | ${b.utilization_pct}% | ${!b.ok ? 'OVER' : b.warn ? 'WARN' : 'OK'} |`),
    '',
    '## Data Products',
    '',
    '| Product | Gzipped (bytes) | Raw (bytes) | Ratio |',
    '| --- | --- | --- | --- |',
    ...Object.entries(sc.artifacts)
      .filter(([, a]) => a.gzip_bytes != null)
      .map(([name, a]) => `| ${escMd(name)} | ${count(a.gzip_bytes)} | ${count(a.raw_bytes)} | ${a.compression_ratio} |`),
    '',
    '## Freshness',
    '',
    '| Source | Latest Month | Expected By | Stale |',
    '| --- | --- | --- | --- |',
    ...Object.entries(sc.freshness.sources).map(([k, s]) => `| ${escMd(k)} | ${escMd(s.end_month_label ?? 'unknown')} | ${escMd(s.expected_by ?? '–')} | ${s.stale ? 'YES' : 'no'} |`),
    '',
    '## Alerts',
    '',
    ...(sc.alerts.length
      ? sc.alerts.map((a) => `- **[${escMd(a.severity.toUpperCase())}] \`${escMd(a.code)}\` (${escMd(a.subject)})**: ${escMd(a.message)} _Action: ${escMd(a.action)}_`)
      : ['- None (all checks within thresholds).']),
  ]
  return `${lines.join('\n')}\n`
}

export function runScorecardCli(argv) {
  const { values: v } = parseArgs({
    args: argv,
    strict: true,
    allowPositionals: false,
    options: {
      help: { type: 'boolean', short: 'h', default: false },
      data: { type: 'string' },
      dist: { type: 'string' },
      today: { type: 'string' },
      'warn-pct': { type: 'string', default: '80' },
      format: { type: 'string', default: 'json' },
    },
  })

  if (v.help) {
    return {
      exitCode: 0,
      output: 'Usage: scorecard.mjs --data <dir> [--dist <web/dist>] [--today YYYY-MM-DD] [--warn-pct 80] [--format json|markdown]\n',
    }
  }
  if (!v.data) throw new Error('Missing required --data <dir> flag')
  if (!FORMATS.has(v.format)) throw new Error(`Invalid --format "${v.format}". Expected json or markdown`)
  const warnPct = Number(v['warn-pct'])
  if (!Number.isFinite(warnPct) || warnPct <= 0 || warnPct > 100) {
    throw new Error(`Invalid --warn-pct "${v['warn-pct']}". Expected number in (0, 100]`)
  }

  const scorecard = buildScorecard(v.data, { dist: v.dist, today: v.today, warnPct })
  const output = v.format === 'markdown' ? formatScorecardMarkdown(scorecard) : `${JSON.stringify(scorecard, null, 2)}\n`
  return { exitCode: scorecard.ok ? 0 : 1, scorecard, output }
}

if (process.argv[1] === import.meta.filename) {
  try {
    const { exitCode, output } = runScorecardCli(process.argv.slice(2))
    process.stdout.write(output)
    process.exit(exitCode)
  } catch (err) {
    console.error(`Error: ${err.message}`)
    process.exit(1)
  }
}
