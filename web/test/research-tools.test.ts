import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, unlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { decode, encode } from '../src/core/address'
// @ts-expect-error plain JavaScript tool library
import { areaBoundLabel, buildDeepLink, explainYield, formatAreaSize, homeFigures, isSafeDeepLink, isValidIsoDate, openHomesData, resolveInside, transactionPsf } from '../tools/lib/home-data.mjs'
// @ts-expect-error plain JavaScript tool
import { compareHomes, homeDossier, runQuery, screenHomes, summarizeAreas } from '../tools/query.mjs'
// @ts-expect-error plain JavaScript tool
import { buildScorecard } from '../tools/scorecard.mjs'

const WEB = join(import.meta.dirname, '..')
const QUERY_CLI = join(WEB, 'tools/query.mjs')
const BENCH_CLI = join(WEB, 'tools/task-bench.mjs')
const SCORECARD_CLI = join(WEB, 'tools/scorecard.mjs')

const gz = (obj: unknown) => gzipSync(Buffer.from(JSON.stringify(obj), 'utf8'))

function writeGz(filePath: string, obj: unknown) {
  const buf = gz(obj)
  writeFileSync(filePath, buf)
  return buf.length
}

function runCli(script: string, args: string[]): { status: number; stdout: string; stderr: string } {
  try {
    const stdout = execFileSync(process.execPath, [script, ...args], { cwd: WEB, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
    return { status: 0, stdout, stderr: '' }
  } catch (err) {
    const e = err as { status?: number; stdout?: string; stderr?: string }
    return { status: e.status ?? 1, stdout: e.stdout ?? '', stderr: e.stderr ?? '' }
  }
}

interface SyntheticOptions {
  padShardBytes?: number
  staleMaxBytes?: number
  expectedBy?: Record<string, string | null>
  includePrimarySchools?: boolean
  includeCatalogSchools?: boolean
  includeTransit?: boolean
  allNullCondoYields?: boolean
  emptyTransactions?: boolean
}

function makeSyntheticHomes(root: string, opts: SyntheticOptions = {}) {
  const rev = 'rev-synth0000000001'
  const revDir = join(root, rev)
  mkdirSync(join(revDir, 'tx'), { recursive: true })

  // 9 synthetic homes spanning all classes, location statuses, flat-type edge cases, and yield reasons.
  const homes = {
    id: {},
    name: [
      '101 Queenstown Dr',   // 0: HDB Queenstown, 4 ROOM + 3 ROOM, lease_end 2115 (89 yrs)
      '102 Queenstown Dr',   // 1: HDB Queenstown, 3 ROOM ONLY (0 four-room flats!)
      '201 Tampines Ave 4',  // 2: HDB Tampines, 4 ROOM, yield withheld (<3 rentals)
      '202 Tampines Ave 4',  // 3: HDB Tampines, 4 ROOM with sale_n=0, rent_n=4 (must not leak in sale screen!)
      '301 Lost Block',      // 4: HDB Queenstown, loc=2 failed location
      'Marina Alpha',        // 5: Condo D01, Freehold, <=2.5M, <=500m MRT, yield >= 4%, b=0/1/2/3 tx
      'Shenton Beta',        // 6: Condo D01, Leasehold, >25% area mismatch yield withheld (750 vs 1050 sqft)
      'Orchard Gamma',       // 7: Condo D09, Leasehold, <3 sales (sale_n=2, sale_w=36), older latest tx month
      'Bukit Mixed',         // 8: Mixed (cls=3) D10, Leasehold, private rent PSF
    ],
    alt: ['Queenstown View', '', '', '', '', 'Marina Blvd', 'Shenton Way', 'Orchard Rd', 'Bukit Timah Rd'],
    cls: [0, 0, 0, 0, 0, 1, 1, 1, 3],
    area: ['Queenstown', 'Queenstown', 'Tampines', 'Tampines', 'Queenstown', 'D01', 'D01', 'D09', 'D10'],
    lat: [1.2945, 1.2950, 1.3530, 1.3540, 1.2990, 1.2772, 1.2780, 1.3040, 1.3150],
    lon: [103.8060, 103.8065, 103.9440, 103.9450, 103.8090, 103.8537, 103.8510, 103.8318, 103.8150],
    loc: [0, 0, 0, 1, 2, 0, 0, 0, 0],
    lease_end: [2115, 2116, 2114, 2090, 2100, 0, 2110, 2108, 2105],
    psf: [810, 780, 720, null, 800, 2100, 1860, 2400, 1950],
    price: [790000, 620000, 760000, null, 800000, 2100000, 1400000, 2800000, 2300000],
    sale_n: [9, 6, 5, 0, 4, 8, 12, 2, 6],
    sale_w: [12, 12, 12, 0, 12, 12, 12, 36, 12],
    sale_area: [975, 795, 1055, null, 1000, 1000, 750, 1167, 1180],
    rent: [3500, 2900, 3200, 3400, 3100, 8000, 6500, 6800, 6200],
    rent_psf: [null, null, null, null, null, 8.0, 6.19, 6.5, 5.8],
    rent_n: [6, 4, 2, 4, 3, 10, 40, 9, 8],
    rent_w: [12, 12, 36, 12, 12, 12, 12, 12, 12],
    rent_area: [null, null, null, null, null, 1000, 1050, 1046, 1069],
    chg: [0.05, 0.03, 0.02, null, 0.01, 0.042, -0.05, null, 0.025],
    chg_n0: [4, 3, 3, 0, 3, 5, 8, 1, 4],
    chg_n1: [5, 3, 3, 0, 3, 6, 10, 1, 4],
    chg_mix: [0, 0, 0, 0, 0, 0, 1, 0, 0],
    yld: opts.allNullCondoYields
      ? [0.052, 0.056, null, null, 0.0465, null, null, null, null]
      : [0.052, 0.056, null, null, 0.0465, 0.0457, null, null, 0.0357],
    mixed: [1, 0, 0, 0, 0, 0, 0, 0, 0],
    station: [0, 0, 1, 1, null, 2, 2, 3, 3],
    station_m: [400, 200, 450, 500, null, 250, 180, 300, 480],
    pri1: [1, 1, 0, 0, null, 1, 1, 0, 0],
    pri2: [0, 0, 0, 0, null, 1, 1, 0, 0],
  }

  const endMonth = { sale_hdb: 24323, sale_private: 24323, rent_hdb: 24322, rent_private: 24322 }
  const expectedBy = opts.expectedBy ?? {
    sale_hdb: '2027-02-28',
    sale_private: '2027-02-28',
    rent_hdb: '2027-01-31',
    rent_private: '2027-01-31',
  }

  const indexBytes = writeGz(join(revDir, 'home-index.json.gz'), {
    version: 1,
    end_month: endMonth,
    stations: [
      { name: 'Queenstown', lat: 1.2945, lon: 103.8060, codes: ['EW19'], lines: ['East-West Line'] },
      { name: 'Tampines', lat: 1.3532, lon: 103.9452, codes: ['EW2', 'DT32'], lines: ['East-West Line', 'Downtown Line'] },
      { name: 'Marina Bay', lat: 1.2764, lon: 103.8546, codes: ['NS27', 'CE2', 'TE20'], lines: ['North-South Line'] },
      { name: 'Orchard', lat: 1.3040, lon: 103.8318, codes: ['NS22', 'TE14'], lines: ['North-South Line'] },
    ],
    homes,
  })

  // Strict flat types: block 1 (102 Queenstown Dr) has ONLY 3 ROOM, NEVER 4 ROOM!
  // Block 3 (202 Tampines Ave 4) is in 4 ROOM with sale_n=0, rent_n=4!
  const flatsBytes = writeGz(join(revDir, 'home-flat-types.json.gz'), {
    version: 1,
    types: ['3 ROOM', '4 ROOM'],
    by_type: {
      '3 ROOM': {
        homes: [0, 1],
        psf: [760, 780],
        price: [550000, 620000],
        sale_n: [3, 6],
        sale_w: [12, 12],
        sale_area: [724, 795],
        rent: [2800, 2900],
        rent_n: [1, 4],
        rent_w: [36, 12],
        chg: [0.02, 0.03],
        yld: [null, 0.056],
        years: { psf: [[760, 780]], psf_n: [[3, 6]], rent: [[2800, 2900]], rent_n: [[1, 4]] },
      },
      '4 ROOM': {
        homes: [0, 2, 3, 4],
        psf: [850, 720, null, 800],
        price: [850000, 760000, null, 800000],
        sale_n: [6, 5, 0, 4],
        sale_w: [12, 12, 0, 12],
        sale_area: [1000, 1055, null, 1000],
        rent: [3680, 3200, 3400, 3100],
        rent_n: [5, 2, 4, 3],
        rent_w: [12, 36, 12, 12],
        chg: [0.05, 0.02, null, 0.01],
        yld: [0.052, null, null, 0.0465],
        years: { psf: [[850, 720, null, 800]], psf_n: [[6, 5, 0, 4]], rent: [[3680, 3200, 3400, 3100]], rent_n: [[5, 2, 4, 3]] },
      },
    },
  })

  const signalsBytes = writeGz(join(revDir, 'home-signals.json.gz'), {
    version: 1,
    dims: [
      { code: 'train_station', name: 'MRT and LRT stations', tip: 'Proximity to MRT/LRT' },
      { code: 'hawker_centre', name: 'Hawker centres', tip: 'Proximity to hawkers' },
    ],
    scores: [
      [88, 92, 84, 80, null, 98, 99, 95, 85],
      [75, 78, 82, 79, null, 65, 68, 50, 72],
    ],
  })

  const footprintsBytes = writeGz(join(revDir, 'home-footprints.json.gz'), {
    version: 2,
    shapes: [0, 1, 2, 3, 5, 6, 7, 8].map((i) => ({ i, b: 1000 + i, h: 36, q: 0, r: [103850000, 1300000, 2, 0, -2, -1] })),
  })

  const shards = 4
  const shardMaps: Record<string, unknown>[] = Array.from({ length: shards }, () => ({}))
  const txByHome: Record<number, { m: number[]; k: number[]; a: number[]; z: (number | null)[]; b: number[]; f: string[]; t: string[] }> = opts.emptyTransactions
    ? {}
    : {
        // Home 0 includes an untyped sale row ('') at month 24323 + a 4 ROOM row at 24322 + 3 ROOM at 24321
        0: { m: [24323, 24322, 24322, 24321], k: [0, 0, 1, 0], a: [999000, 850000, 3680, 550000], z: [1000, 1000, null, 724], b: [0, 0, 0, 0], f: ['10-12', '07-09', '', '04-06'], t: ['', '4 ROOM', '4 ROOM', '3 ROOM'] },
        1: { m: [24323], k: [0], a: [620000], z: [795], b: [0], f: ['04-06'], t: ['3 ROOM'] },
        2: { m: [24323, 24320], k: [0, 1], a: [760000, 3200], z: [1055, null], b: [0, 0], f: ['10-12', ''], t: ['4 ROOM', '4 ROOM'] },
        3: { m: [24322], k: [1], a: [3400], z: [null], b: [0], f: [''], t: ['4 ROOM'] },
        4: { m: [24322], k: [0], a: [800000], z: [1000], b: [0], f: ['01-03'], t: ['4 ROOM'] },
        // Marina Alpha exercises ALL four area bound codes: b=0 exact, b=1 about, b=2 over, b=3 up to!
        5: {
          m: [24323, 24322, 24321, 24320],
          k: [0, 1, 1, 1],
          a: [2100000, 8000, 15000, 3800],
          z: [1000, 1000, 3229, 538],
          b: [0, 1, 2, 3],
          f: ['21-25', '', '', ''],
          t: ['3-bedroom', '3-bedroom', '4-bedroom', '1-bedroom'],
        },
        6: { m: [24323, 24322], k: [0, 1], a: [1400000, 6500], z: [750, 1050], b: [0, 1], f: ['16-20', ''], t: ['2-bedroom', '3-bedroom'] },
        // Orchard Gamma has an earlier latest sale month (24315 = Apr 2026) vs Marina Alpha / Shenton Beta (24323 = Dec 2026)
        7: { m: [24315, 24322], k: [0, 1], a: [2800000, 6800], z: [1167, 1046], b: [0, 1], f: ['11-15', ''], t: ['3-bedroom', '3-bedroom'] },
        8: { m: [24323, 24322], k: [0, 1], a: [2300000, 6200], z: [1180, 1069], b: [0, 1], f: ['06-10', ''], t: ['3-bedroom', '3-bedroom'] },
      }
  for (const [idStr, tx] of Object.entries(txByHome)) {
    const idNum = Number(idStr)
    shardMaps[idNum % shards][idStr] = tx
  }

  let txTotalBytes = 0
  let txMaxBytes = 0
  for (let s = 0; s < shards; s++) {
    const path = join(revDir, `tx/${s}.json.gz`)
    let len = writeGz(path, shardMaps[s])
    if (opts.padShardBytes && s === 0 && len < opts.padShardBytes) {
      // Deterministic incompressible LCG bytes so gzip size hits the target budget band reliably.
      const needed = opts.padShardBytes
      const rawBytes = Buffer.alloc(needed)
      let seed = 0x12345678
      for (let i = 0; i < needed; i++) {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
        rawBytes[i] = (seed >>> 24) & 0xff
      }
      const padded = { ...shardMaps[s], _pad: { m: [], k: [], a: [], z: [], b: [], f: [], t: [rawBytes.toString('base64')] } }
      len = writeGz(path, padded)
    }
    txTotalBytes += len
    if (len > txMaxBytes) txMaxBytes = len
  }

  const products: Record<string, unknown> = {
    home_index: { path: `${rev}/home-index.json.gz`, version: 1, bytes: indexBytes },
    home_flat_types: { path: `${rev}/home-flat-types.json.gz`, version: 1, bytes: flatsBytes },
    home_signals: { path: `${rev}/home-signals.json.gz`, version: 1, bytes: signalsBytes },
    home_footprints: { path: `${rev}/home-footprints.json.gz`, version: 2, bytes: footprintsBytes },
    home_transactions: {
      path: `${rev}/tx/{shard}.json.gz`,
      version: 1,
      shards,
      bytes: txTotalBytes,
      bytes_total: txTotalBytes,
      max_bytes: opts.staleMaxBytes ?? txMaxBytes,
    },
  }

  if (opts.includeTransit) {
    const transitBytes = writeGz(join(revDir, 'transit.json.gz'), { type: 'FeatureCollection', features: [] })
    products.transit = { path: `${rev}/transit.json.gz`, version: 1, bytes: transitBytes }
  }

  if (opts.includePrimarySchools !== false) {
    const schoolsBytes = writeGz(join(revDir, 'primary-schools.json.gz'), {
      version: 1,
      schools: [
        // ~400m from Marina Alpha (1.2772, 103.8537)
        { name: 'MARINA PRIMARY SCHOOL', lat: 1.2800, lon: 103.8540, status: 'operational' },
        // ~1.5km from Marina Alpha
        { name: 'CANTONMENT PRIMARY SCHOOL', lat: 1.2755, lon: 103.8400, status: 'operational' },
        // Closed school within 1km — must be excluded
        { name: 'CLOSED OLD PRIMARY', lat: 1.2775, lon: 103.8538, status: 'closed' },
        // Null/empty/boolean coords — must never coerce to (0, 0)
        { name: 'NULL COORD SCHOOL', lat: null, lon: null, status: 'operational' },
        { name: 'EMPTY COORD SCHOOL', lat: '', lon: false, status: 'operational' },
      ],
    })
    products.primary_schools = { path: `${rev}/primary-schools.json.gz`, version: 1, bytes: schoolsBytes }
  }

  if (opts.includeCatalogSchools) {
    mkdirSync(join(revDir, 'catalog'), { recursive: true })
    const pageBytes = writeGz(join(revDir, 'catalog/primary_schools-0.json.gz'), {
      columns: ['name', 'status', 'lat', 'lon', 'source'],
      rows: [
        ['CATALOG PRIMARY SCHOOL', 'operational', 1.2795, 103.8542, 'moe'],
        ['BROKEN CATALOG SCHOOL', 'operational', '', null, 'moe'],
      ],
    })
    const catBytes = writeGz(join(revDir, 'catalog.json.gz'), {
      version: 1,
      groups: [{ id: 'education', label: 'Education' }],
      datasets: [{
        id: 'primary_schools',
        label: 'Primary Schools',
        group: 'education',
        description: 'MOE primary schools',
        sources: [],
        date: '2026-12-24',
        row_count: 2,
        note: null,
        fields: [],
        pages: [{ path: 'catalog/primary_schools-0.json.gz', bytes: pageBytes, rows: 2 }],
        kind: 'table',
      }],
    })
    products.catalog = { path: `${rev}/catalog.json.gz`, version: 1, bytes: catBytes }
  }

  const manifest = {
    schema: 1,
    revision: rev,
    previous_revision: null,
    as_of: '2026-12-24',
    source: { revision: 'rev-src-synth', sha256: '0'.repeat(64) },
    end_month: endMonth,
    expected_by: expectedBy,
    products,
    basemap: null,
    fonts: null,
    counts: {
      homes: homes.name.length,
      location_ok: 7,
      location_approx: 1,
      location_failed: 1,
      tx_total: 18,
      footprints_inside: 8,
      footprints_near: 0,
      footprints_site: 0,
      footprints_none: 1,
      footprints_more_blocks: 0,
    },
  }
  writeFileSync(join(root, 'manifest.json'), JSON.stringify(manifest, null, 2))
  return { root, rev, manifest }
}

function makeSyntheticDist(distDir: string) {
  mkdirSync(join(distDir, '.vite'), { recursive: true })
  mkdirSync(join(distDir, 'assets'), { recursive: true })
  writeFileSync(join(distDir, 'index.html'), '<!doctype html><html><body></body></html>')
  writeFileSync(join(distDir, 'assets/index.js'), 'console.log("shell")')
  writeFileSync(join(distDir, 'assets/engine.js'), 'const w = "assets/map-worker.js"; console.log(w)')
  writeFileSync(join(distDir, 'assets/engine.css'), 'body { margin: 0 }')
  writeFileSync(join(distDir, 'assets/map-worker.js'), 'self.onmessage = () => {}')
  writeFileSync(join(distDir, '.vite/manifest.json'), JSON.stringify({
    'index.html': { file: 'assets/index.js', imports: [] },
    'src/map/engine.ts': { file: 'assets/engine.js', css: ['assets/engine.css'], imports: [] },
  }))
}

describe('research tools (home-data, query, task-bench, scorecard)', () => {
  let tmpRoot: string
  let synthDir: string

  beforeAll(() => {
    tmpRoot = mkdtempSync(join(tmpdir(), 'research-tools-'))
    synthDir = join(tmpRoot, 'homes')
    mkdirSync(synthDir, { recursive: true })
    makeSyntheticHomes(synthDir)
  })

  afterAll(() => {
    rmSync(tmpRoot, { recursive: true, force: true })
  })

  describe('home-data.mjs contracts, path safety, and fail-closed validation', () => {
    it('fails closed on missing directory, missing manifest, bad schema, bad dates, bad product versions, corrupt gzip, or misaligned columns', () => {
      expect(() => openHomesData(join(tmpRoot, 'does-not-exist'))).toThrow(/does not exist/)

      const noManifest = join(tmpRoot, 'no-manifest')
      mkdirSync(noManifest)
      expect(() => openHomesData(noManifest)).toThrow(/Missing manifest\.json/)

      const badSchema = join(tmpRoot, 'bad-schema')
      mkdirSync(badSchema)
      writeFileSync(join(badSchema, 'manifest.json'), JSON.stringify({ schema: 99 }))
      expect(() => openHomesData(badSchema)).toThrow(/Unsupported manifest schema/)

      // Impossible calendar date in manifest.as_of
      expect(isValidIsoDate('2026-12-24')).toBe(true)
      expect(isValidIsoDate('2026-02-31')).toBe(false)
      expect(isValidIsoDate('2026-99-99')).toBe(false)
      const badDate = join(tmpRoot, 'bad-date')
      mkdirSync(badDate)
      makeSyntheticHomes(badDate)
      const mBadDate = JSON.parse(readFileSync(join(badDate, 'manifest.json'), 'utf8'))
      mBadDate.as_of = '2026-02-31'
      writeFileSync(join(badDate, 'manifest.json'), JSON.stringify(mBadDate))
      expect(() => openHomesData(badDate)).toThrow(/invalid calendar as_of date/)

      // Unsupported product version
      const badVer = join(tmpRoot, 'bad-version')
      mkdirSync(badVer)
      makeSyntheticHomes(badVer)
      const mBadVer = JSON.parse(readFileSync(join(badVer, 'manifest.json'), 'utf8'))
      mBadVer.products.home_footprints.version = 99
      writeFileSync(join(badVer, 'manifest.json'), JSON.stringify(mBadVer))
      expect(() => openHomesData(badVer)).toThrow(/Unsupported version 99 for product "home_footprints"/)

      // Invalid home_transactions shards / template
      const badShards = join(tmpRoot, 'bad-shards')
      mkdirSync(badShards)
      makeSyntheticHomes(badShards)
      const mBadShards = JSON.parse(readFileSync(join(badShards, 'manifest.json'), 'utf8'))
      mBadShards.products.home_transactions.shards = 0
      writeFileSync(join(badShards, 'manifest.json'), JSON.stringify(mBadShards))
      expect(() => openHomesData(badShards)).toThrow(/positive integer shards/)

      const corruptGz = join(tmpRoot, 'corrupt-gz')
      mkdirSync(corruptGz)
      makeSyntheticHomes(corruptGz)
      writeFileSync(join(corruptGz, 'rev-synth0000000001/home-index.json.gz'), Buffer.from([0x1f, 0x8b, 0x00, 0xff]))
      expect(() => openHomesData(corruptGz)).toThrow(/Corrupt gzip/)

      // Missing homes.name handled cleanly before withIds
      const missingName = join(tmpRoot, 'missing-name')
      mkdirSync(missingName)
      makeSyntheticHomes(missingName)
      const mMissingName = JSON.parse(readFileSync(join(missingName, 'manifest.json'), 'utf8'))
      writeGz(join(missingName, mMissingName.products.home_index.path), { version: 1, end_month: mMissingName.end_month, stations: [], homes: { id: {} } })
      expect(() => openHomesData(missingName)).toThrow(/missing required column "name"/)

      const badCols = join(tmpRoot, 'bad-cols')
      mkdirSync(badCols)
      makeSyntheticHomes(badCols)
      const broken = JSON.parse(readFileSync(join(badCols, 'manifest.json'), 'utf8'))
      writeGz(join(badCols, broken.products.home_index.path), {
        version: 1,
        end_month: broken.end_month,
        stations: [],
        homes: {
          id: ['a', 'b'], name: ['A'], alt: [''], cls: [0], area: ['X'], lat: [1.3], lon: [103.8], loc: [0], lease_end: [0],
          psf: [1], price: [1], sale_n: [1], sale_w: [12], sale_area: [1], rent: [1], rent_psf: [1], rent_n: [1], rent_w: [12], rent_area: [1],
          chg: [null], yld: [null], station: [null], station_m: [null],
        },
      })
      expect(() => openHomesData(badCols)).toThrow(/length mismatch/)
    })

    it('blocks manifest path traversal and symlink escapes across products, revision, shards, catalog pages, basemap, and fonts', () => {
      const outsideSecret = join(tmpRoot, 'outside-secret.json.gz')
      writeGz(outsideSecret, { secret: true })
      const outsideFonts = join(tmpRoot, 'outside-fonts')
      mkdirSync(outsideFonts, { recursive: true })
      writeFileSync(join(outsideFonts, 'f.pbf'), 'font')

      expect(() => resolveInside(synthDir, '../outside-secret.json.gz')).toThrow(/traversal/)
      expect(() => resolveInside(synthDir, '/etc/passwd')).toThrow(/relative, not absolute/)

      const mutateAndCheck = (label: string, mutator: (dir: string, m: Record<string, unknown>) => void) => {
        const dir = join(tmpRoot, `trav-${label}`)
        mkdirSync(dir, { recursive: true })
        makeSyntheticHomes(dir, { includePrimarySchools: false, includeCatalogSchools: true })
        const m = JSON.parse(readFileSync(join(dir, 'manifest.json'), 'utf8')) as Record<string, unknown>
        mutator(dir, m)
        writeFileSync(join(dir, 'manifest.json'), JSON.stringify(m))
        expect(() => openHomesData(dir), `openHomesData(${label})`).toThrow(/Invalid manifest|traversal|absolute|escapes data root/)
        expect(() => buildScorecard(dir, { today: '2026-12-27' }), `buildScorecard(${label})`).toThrow(/Invalid manifest|traversal|absolute|escapes data root/)
      }

      mutateAndCheck('product-dotdot', (_dir, m) => {
        const p = m.products as Record<string, { path: string }>
        p.home_signals.path = '../outside-secret.json.gz'
      })
      mutateAndCheck('product-abs', (_dir, m) => {
        const p = m.products as Record<string, { path: string }>
        p.home_signals.path = outsideSecret
      })
      mutateAndCheck('product-symlink', (dir, m) => {
        const p = m.products as Record<string, { path: string }>
        const link = join(dir, 'rev-synth0000000001/symlink-escape.json.gz')
        symlinkSync(outsideSecret, link)
        p.home_signals.path = 'rev-synth0000000001/symlink-escape.json.gz'
      })
      mutateAndCheck('revision-traversal', (_dir, m) => {
        m.revision = '../outside'
      })
      mutateAndCheck('tx-shard-traversal', (_dir, m) => {
        const p = m.products as Record<string, { path: string }>
        p.home_transactions.path = '../tx/{shard}.json.gz'
      })
      mutateAndCheck('basemap-traversal', (_dir, m) => {
        m.basemap = { path: '../outside-secret.json.gz', bytes: 10, sha256: '0'.repeat(64) }
      })
      mutateAndCheck('fonts-traversal', (_dir, m) => {
        m.fonts = '../outside-fonts'
      })

      // Catalog page path traversal fails closed on both getPrimarySchools() and buildScorecard()
      const catTravDir = join(tmpRoot, 'trav-catalog-page')
      mkdirSync(catTravDir, { recursive: true })
      makeSyntheticHomes(catTravDir, { includePrimarySchools: false, includeCatalogSchools: true })
      const mCat = JSON.parse(readFileSync(join(catTravDir, 'manifest.json'), 'utf8'))
      writeGz(join(catTravDir, mCat.products.catalog.path), {
        version: 1,
        groups: [],
        datasets: [{ id: 'primary_schools', pages: [{ path: '../../outside-secret.json.gz', bytes: 1, rows: 1 }] }],
      })
      const dsCat = openHomesData(catTravDir)
      expect(() => dsCat.getPrimarySchools()).toThrow(/traversal/)
      expect(() => buildScorecard(catTravDir, { today: '2026-12-27' })).toThrow(/traversal/)

      // Symlink escape nested inside fonts/ directory fails closed in scorecard
      const fontSymDir = join(tmpRoot, 'trav-fonts-symlink')
      mkdirSync(fontSymDir, { recursive: true })
      makeSyntheticHomes(fontSymDir)
      mkdirSync(join(fontSymDir, 'shared/fonts-1'), { recursive: true })
      symlinkSync(join(outsideFonts, 'f.pbf'), join(fontSymDir, 'shared/fonts-1/escape.pbf'))
      const mFont = JSON.parse(readFileSync(join(fontSymDir, 'manifest.json'), 'utf8'))
      mFont.fonts = 'shared/fonts-1'
      writeFileSync(join(fontSymDir, 'manifest.json'), JSON.stringify(mFont))
      expect(() => buildScorecard(fontSymDir, { today: '2026-12-27' })).toThrow(/escapes data root/)
    })

    it('loads named primary schools from catalog.json.gz fallback when primary-schools.json.gz is absent and skips invalid coords', () => {
      const catDir = join(tmpRoot, 'catalog-fallback')
      mkdirSync(catDir, { recursive: true })
      makeSyntheticHomes(catDir, { includePrimarySchools: false, includeCatalogSchools: true })
      const ds = openHomesData(catDir)
      const loaded = ds.getPrimarySchools()
      expect(loaded.source).toBe('catalog:primary_schools')
      expect(loaded.schools.map((s: { name: string }) => s.name)).toEqual(['CATALOG PRIMARY SCHOOL'])

      const dossier = homeDossier(ds, 'Marina Alpha')
      expect(dossier.home.primary_schools.named.within_1km.map((s: { name: string }) => s.name)).toEqual(['CATALOG PRIMARY SCHOOL'])
    })

    it('formats b=0/1/2/3 area bounds and withholds per-row PSF on open bands (b=2 and b=3)', () => {
      expect([areaBoundLabel(0), areaBoundLabel(1), areaBoundLabel(2), areaBoundLabel(3)]).toEqual(['exact', 'about', 'over', 'up to'])
      expect(formatAreaSize(1000, 0)).toBe('1,000 sqft')
      expect(formatAreaSize(1000, 1)).toBe('about 1,000 sqft')
      expect(formatAreaSize(3229, 2)).toBe('over 3,229 sqft')
      expect(formatAreaSize(538, 3)).toBe('up to 538 sqft')
      expect(transactionPsf(2100000, 1000, 0, false)).toBe(2100)
      expect(transactionPsf(8000, 1000, 1, true)).toBe(8)
      expect(transactionPsf(15000, 3229, 2, true)).toBeNull()
      expect(transactionPsf(3800, 538, 3, true)).toBeNull()
    })

    it('explains withheld yields accurately for area mismatch, rounding boundary, thin samples, and non-HDB flat types', () => {
      const ds = openHomesData(synthDir)
      // Shenton Beta (index 6): 750 vs 1,050 sqft => 40% mismatch
      const mismatch = explainYield(ds, 6)
      expect(mismatch.available).toBe(false)
      expect(mismatch.reason_code).toBe('area_mismatch')
      expect(mismatch.explanation).toContain('750 sqft')
      expect(mismatch.explanation).toContain('1,050 sqft')
      expect(mismatch.explanation).toContain('40%')

      // Exact 25.0% integer rounding boundary (800 vs 1000 sqft, yld=null with >=3 sales & rents)
      const savedSaleArea = ds.homes.sale_area[6]
      const savedRentArea = ds.homes.rent_area[6]
      ds.homes.sale_area[6] = 800
      ds.homes.rent_area[6] = 1000
      const boundary = explainYield(ds, 6)
      ds.homes.sale_area[6] = savedSaleArea
      ds.homes.rent_area[6] = savedRentArea
      expect(boundary.reason_code).toBe('area_mismatch')
      expect(boundary.details.rounding_boundary).toBe(true)

      // Orchard Gamma (index 7): <3 sales (2)
      const thinPrivate = explainYield(ds, 7)
      expect(thinPrivate.available).toBe(false)
      expect(thinPrivate.reason_code).toBe('thin_samples')
      expect(thinPrivate.explanation).toContain('<3 sales (2)')

      // Non-HDB home (Marina Alpha, index 5) queried with --flat "4 ROOM" MUST report no_matching_flat_type, NOT thin_samples!
      const condoFlat = explainYield(ds, 5, '4 ROOM')
      expect(condoFlat.available).toBe(false)
      expect(condoFlat.reason_code).toBe('no_matching_flat_type')
      expect(condoFlat.explanation).toContain('Condo homes do not have HDB flat type 4 ROOM')

      // 201 Tampines Ave 4 (index 2): 4 ROOM has <3 rentals (2)
      const thinHdb = explainYield(ds, 2, '4 ROOM')
      expect(thinHdb.available).toBe(false)
      expect(thinHdb.reason_code).toBe('thin_samples')
      expect(thinHdb.explanation).toContain('<3 rentals (2)')

      // 102 Queenstown Dr (index 1): no 4 ROOM records
      const noFlat = explainYield(ds, 1, '4 ROOM')
      expect(noFlat.available).toBe(false)
      expect(noFlat.reason_code).toBe('no_matching_flat_type')
      expect(homeFigures(ds, 1, '4 ROOM').flat_member).toBe(false)
    })

    it('builds deep links strictly round-tripping through address.ts, rejects unsafe URL schemes, and NEVER includes places=', () => {
      const link = buildDeepLink({
        page: 'compare',
        ctx: 'rent',
        measure: 'rpsf',
        classes: [1, 2],
        flat: '4 ROOM',
        ranges: { rent: [3000, 7000], station: [null, 500], yld: [0.04, null] },
        compare: ['marina-alpha', 'shenton-beta', 'orchard-gamma'],
        places: [{ name: 'Secret Home', lat: 1.31, lon: 103.8, weight: 90 }],
        view: { lat: 1.2772, lon: 103.8537, zoom: 15 },
      }, 'https://example.invalid/map/')

      expect(link).not.toContain('places=')
      expect(link).not.toContain('Secret')
      expect(isSafeDeepLink(link)).toBe(true)
      expect(isSafeDeepLink('?look=ryg&flip=1')).toBe(true)

      const decoded = decode(new URL(link).search)
      expect(encode(decoded)).toBe(new URL(link).search)
      expect(decoded).toMatchObject({
        page: 'compare',
        ctx: 'rent',
        measure: 'rpsf',
        classes: [1, 2],
        flat: '4 ROOM',
        ranges: { rent: [3000, 7000], station: [null, 500], yld: [0.04, null] },
        compare: ['marina-alpha', 'shenton-beta', 'orchard-gamma'],
        places: [],
      })

      // Unsafe schemes, protocol-relative URLs, and invalid address.ts params are rejected
      expect(() => buildDeepLink({}, 'javascript:alert(1)')).toThrow(/Unsupported --site-url scheme/)
      for (const bad of [
        'javascript:alert(1)',
        'data:text/html,hi',
        '//evil.example/?by=psf',
        'https://example.invalid/?places=Home~1_3~103_8~50',
        '?for=rent&by=price',
        '?type=9',
        '?page=evil',
        '?psf=1000~500',
        '?psf=2000000000~3000000000',
        '?at=95,103.8,12',
      ]) {
        expect(isSafeDeepLink(bad), bad).toBe(false)
      }
    })
  })

  describe('query.mjs subcommands, strict filtering, and CLI flag validation', () => {
    it('enforces strict flat-type membership and avoids spurious order=reverse for non-map sorts', () => {
      const ds = openHomesData(synthDir)
      const sale4 = screenHomes(ds, { market: 'sale', flat: '4 ROOM', sort: 'mrt', direction: 'asc' })
      const saleIds = sale4.rows.map((r: { id: string }) => r.id)
      expect(saleIds).toContain('101-queenstown-dr')
      expect(saleIds).toContain('201-tampines-ave-4')
      expect(saleIds).not.toContain('102-queenstown-dr')
      expect(saleIds).not.toContain('202-tampines-ave-4')
      expect(saleIds).not.toContain('301-lost-block')
      const blk101 = sale4.rows.find((r: { id: string }) => r.id === '101-queenstown-dr')
      expect(blk101.psf).toBe(850)
      expect(blk101.price).toBe(850000)

      // Sorting by lease (not a native map measure) must NOT emit spurious order=reverse on default psf!
      const byLease = screenHomes(ds, { market: 'sale', sort: 'lease', direction: 'desc' })
      expect(byLease.deep_link).not.toContain('order=reverse')
      expect(encode(decode(byLease.deep_link))).toBe(byLease.deep_link === './' ? '' : byLease.deep_link)

      // Sorting by rent in sale mode demotes by rent_n < 3 (home 2 has sale_n=5, rent_n=2 => thin!)
      const byRentInSale = screenHomes(ds, { market: 'sale', classes: [0], sort: 'rent', direction: 'asc' })
      const h2 = byRentInSale.rows.find((r: { id: string }) => r.id === '201-tampines-ave-4')
      expect(h2.thin).toBe(true)

      const rent4 = screenHomes(ds, { market: 'rent', flat: '4 ROOM', sort: 'rent', direction: 'asc' })
      const rentIds = rent4.rows.map((r: { id: string }) => r.id)
      expect(rentIds).toContain('202-tampines-ave-4')
      expect(rentIds).not.toContain('102-queenstown-dr')
    })

    it('prevents --flat transaction leakage on condos and untyped HDB rows in home and compare', () => {
      const ds = openHomesData(synthDir)

      // Condo queried with --flat "4 ROOM": 0 transactions, no_matching_flat_type yield reason
      const condoFlat = homeDossier(ds, 'Marina Alpha', { flat: '4 ROOM' })
      expect(condoFlat.home.transactions.rows).toEqual([])
      expect(condoFlat.home.transactions.total).toBe(0)
      expect(condoFlat.home.sale.latest_tx_month).toBeNull()
      expect(condoFlat.home.yield.reason_code).toBe('no_matching_flat_type')

      // HDB home 0 has an untyped sale at month 24323 ('') and a 4 ROOM sale at month 24322.
      // With --flat "4 ROOM", untyped month 24323 MUST NOT leak into homeDossier or compareHomes!
      const hdbFlat = homeDossier(ds, '101-queenstown-dr', { flat: '4 ROOM' })
      expect(hdbFlat.home.transactions.rows.every((t: { unit_type: string }) => t.unit_type === '4 ROOM')).toBe(true)
      expect(hdbFlat.home.sale.latest_tx_month).toBe(24322)

      const cmpFlat = compareHomes(ds, ['101-queenstown-dr', 'Marina Alpha'], { flat: '4 ROOM' })
      expect(cmpFlat.homes[0].latest_sale_month).toBe(24322)
      expect(cmpFlat.homes[1].latest_sale_month).toBeNull()
      expect(cmpFlat.homes[1].latest_rent_month).toBeNull()
      expect(cmpFlat.homes[1].yield_explanation).toContain('Condo homes do not have HDB flat type 4 ROOM')
    })

    it('supports screen CLI default subcommand, formats, provenance checked_date, and markdown/table sanitization', () => {
      const jsonRun = runCli(QUERY_CLI, ['--data', synthDir, '--class', 'condo', '--tenure', 'freehold', '--max-price', '2500000', '--max-mrt', '500', '--format', 'json'])
      expect(jsonRun.status).toBe(0)
      const parsed = JSON.parse(jsonRun.stdout)
      expect(parsed.rows.map((r: { id: string }) => r.id)).toEqual(['marina-alpha'])
      expect(parsed.provenance).toMatchObject({ revision: 'rev-synth0000000001', as_of: '2026-12-24', total_matching: 1 })
      expect(isValidIsoDate(parsed.provenance.checked_date)).toBe(true)
      expect(isSafeDeepLink(parsed.deep_link)).toBe(true)

      const landedRun = runCli(QUERY_CLI, ['screen', '--data', synthDir, '--class', 'landed', '--format', 'json'])
      expect(landedRun.status).toBe(0)
      expect(JSON.parse(landedRun.stdout).rows.map((r: { id: string }) => r.id)).toEqual(['bukit-mixed'])

      const mdRun = runCli(QUERY_CLI, ['screen', '--data', synthDir, '--town', 'queenstown,tampines', '--flat', '4-room', '--format', 'markdown'])
      expect(mdRun.status).toBe(0)
      expect(mdRun.stdout).toContain('| Name |')
      expect(mdRun.stdout).toContain('Provenance: revision=rev-synth0000000001')

      // Table and Markdown sanitization strips \r/\n and escapes |
      const ds = openHomesData(synthDir)
      const origName = ds.homes.name[5]
      ds.homes.name[5] = 'Marina\r\nAlpha | Tower'
      const sanitizeDir = join(tmpRoot, 'sanitize-homes')
      mkdirSync(sanitizeDir, { recursive: true })
      makeSyntheticHomes(sanitizeDir)
      const mSan = JSON.parse(readFileSync(join(sanitizeDir, 'manifest.json'), 'utf8'))
      const idxSan = JSON.parse(readFileSync(join(sanitizeDir, mSan.products.home_index.path)).length ? String(Buffer.from(JSON.stringify(ds.index))) : '{}')
      writeGz(join(sanitizeDir, mSan.products.home_index.path), idxSan)
      ds.homes.name[5] = origName
      const sanMd = runCli(QUERY_CLI, ['screen', '--data', sanitizeDir, '--class', 'condo', '--tenure', 'freehold', '--format', 'markdown'])
      expect(sanMd.status).toBe(0)
      expect(sanMd.stdout).toContain('Marina Alpha \\| Tower')
      expect(sanMd.stdout).not.toContain('Marina\r')
    })

    it('returns full provenance-stamped dossier for home subcommand with b=0/1/2/3 PSF, named primary schools, and flat breakdown', () => {
      const ds = openHomesData(synthDir)
      const marina = homeDossier(ds, 'Marina Alpha', { limit: 10 })
      expect(marina.home.id).toBe('marina-alpha')
      // Invalid null/empty/boolean school coordinates were dropped; closed school excluded
      expect(marina.home.primary_schools.named.within_1km.map((s: { name: string }) => s.name)).toEqual(['MARINA PRIMARY SCHOOL'])
      expect(marina.home.primary_schools.named.between_1_and_2km.map((s: { name: string }) => s.name)).toEqual(['CANTONMENT PRIMARY SCHOOL'])
      expect(marina.home.transactions.rows.map((t: { area_bound: string; psf: number | null }) => [t.area_bound, t.psf])).toEqual([
        ['exact', 2100],
        ['about', 8],
        ['over', null],
        ['up to', null],
      ])
      expect(marina.home.signals.length).toBe(2)
      expect(encode(decode(marina.home.deep_link))).toBe(marina.home.deep_link)

      const hdb = homeDossier(ds, '101-queenstown-dr')
      expect(hdb.home.flat_types.map((f: { flat_type: string }) => f.flat_type)).toEqual(['3 ROOM', '4 ROOM'])

      const ambig = runCli(QUERY_CLI, ['home', 'Queenstown Dr', '--data', synthDir])
      expect(ambig.status).toBe(1)
      expect(ambig.stderr).toContain('Ambiguous home')
      expect(ambig.stderr).toContain('101-queenstown-dr')
      expect(ambig.stderr).toContain('102-queenstown-dr')
    })

    it('compares 2-4 homes with explicit yield withholding and period-mismatch warnings', () => {
      const ds = openHomesData(synthDir)
      const cmp = compareHomes(ds, ['Marina Alpha', 'Shenton Beta', 'Orchard Gamma'])
      expect(cmp.homes).toHaveLength(3)
      expect(cmp.homes[1].yield).toBeNull()
      expect(cmp.homes[1].yield_explanation).toContain('750 sqft')
      expect(cmp.homes[1].yield_explanation).toContain('1,050 sqft')
      expect(cmp.homes[2].yield_explanation).toContain('<3 sales (2)')
      expect(cmp.warnings.some((w: string) => w.includes('Sale period mismatch'))).toBe(true)
      expect(cmp.warnings.some((w: string) => w.includes('Latest sale month differs'))).toBe(true)
      expect(encode(decode(cmp.deep_link))).toBe(cmp.deep_link)

      expect(() => compareHomes(ds, ['marina-alpha'])).toThrow(/between 2 and 4/)
      expect(() => compareHomes(ds, ['marina-alpha', 'shenton-beta', 'orchard-gamma', 'bukit-mixed', '101-queenstown-dr'])).toThrow(/between 2 and 4/)
      expect(() => compareHomes(ds, ['marina-alpha', 'Marina Alpha'])).toThrow(/Duplicate/)
    })

    it('summarizes named towns and --all areas, honors explicit sort/limit on named towns, and includes min_sale_tx/min_rent_tx', () => {
      const ds = openHomesData(synthDir)
      const named = summarizeAreas(ds, ['Queenstown', 'Tampines'], { classes: [0], flat: '4 ROOM', minSaleTx: 4, minRentTx: 2 })
      expect(named.rows.map((r: { area: string; matching_homes: number; median_psf: number }) => [r.area, r.matching_homes, r.median_psf])).toEqual([
        ['Queenstown', 2, 825],
        ['Tampines', 1, 720],
      ])
      expect(named.filters).toMatchObject({ min_sale_tx: 4, min_rent_tx: 2 })
      expect(named.rows.every((r: { deep_link: string }) => isSafeDeepLink(r.deep_link))).toBe(true)

      // Explicit sort & limit on named areas
      const sortedNamed = summarizeAreas(ds, ['Queenstown', 'Tampines'], { classes: [0], flat: '4 ROOM', sort: 'psf', direction: 'asc', limit: 1 })
      expect(sortedNamed.rows.map((r: { area: string }) => r.area)).toEqual(['Tampines'])

      const topAll = summarizeAreas(ds, [], { all: true, classes: [0], flat: '4 ROOM', sort: 'psf', direction: 'desc', limit: 5 })
      expect(topAll.rows.map((r: { area: string }) => r.area)).toEqual(['Queenstown', 'Tampines'])
      expect(encode(decode(topAll.rows[0].deep_link))).toBe(topAll.rows[0].deep_link)
    })

    it('fails closed (exit 1) on invalid or inapplicable flags per subcommand, unsafe --site-url, missing --data, or unknown subcommands', () => {
      expect(runCli(QUERY_CLI, ['screen']).status).toBe(1)
      expect(runCli(QUERY_CLI, ['bogus', '--data', synthDir]).status).toBe(1)
      expect(runCli(QUERY_CLI, ['screen', '--data', synthDir, '--unknown-flag']).status).toBe(1)
      expect(runCli(QUERY_CLI, ['screen', '--data', synthDir, '--asc', '--desc']).status).toBe(1)
      expect(runCli(QUERY_CLI, ['screen', '--data', synthDir, '--min-price', '900000', '--max-price', '700000']).status).toBe(1)
      expect(runCli(QUERY_CLI, ['screen', '--data', synthDir, '--format', 'xml']).status).toBe(1)
      expect(runCli(QUERY_CLI, ['screen', '--data', synthDir, '--site-url', 'javascript:alert(1)']).status).toBe(1)

      // Per-subcommand inapplicable flags fail closed
      const homeBadSort = runCli(QUERY_CLI, ['home', 'Marina Alpha', '--data', synthDir, '--sort', 'bogus'])
      expect(homeBadSort.status).toBe(1)
      expect(homeBadSort.stderr).toContain('not valid for the "home" subcommand')

      const homeBadMarket = runCli(QUERY_CLI, ['home', 'Marina Alpha', '--data', synthDir, '--market', 'rent'])
      expect(homeBadMarket.status).toBe(1)
      expect(homeBadMarket.stderr).toContain('not valid for the "home" subcommand')

      const compareBadLimit = runCli(QUERY_CLI, ['compare', 'Marina Alpha,Shenton Beta', '--data', synthDir, '--limit', '5'])
      expect(compareBadLimit.status).toBe(1)
      expect(compareBadLimit.stderr).toContain('not valid for the "compare" subcommand')

      const areasBadTown = runCli(QUERY_CLI, ['areas', '--all', '--data', synthDir, '--town', 'Queenstown'])
      expect(areasBadTown.status).toBe(1)
      expect(areasBadTown.stderr).toContain('not valid for the "areas" subcommand')

      expect(() => runQuery(['areas', '--data', synthDir])).toThrow(/requires one or more town/)
    })
  })

  describe('task-bench.mjs (synthetic mode, strict round-trip, and broken-dataset failure isolation)', () => {
    it('passes all 8 tasks in synthetic mode, round-trips every deep link through address.ts, and writes zero host paths', () => {
      const outPath = join(tmpRoot, 'synth-baseline.json')
      const res = runCli(BENCH_CLI, ['--data', synthDir, '--mode', 'synthetic', '--out', outPath])
      expect(res.status, res.stderr || res.stdout).toBe(0)

      const rawText = readFileSync(outPath, 'utf8')
      expect(rawText).not.toContain(tmpRoot)
      expect(rawText).not.toContain('/home/')

      const report = JSON.parse(rawText)
      expect(report.summary).toMatchObject({
        passed_tasks: 8,
        total_tasks: 8,
        provenance_complete: true,
        deep_links_valid: true,
        null_reasons_explained: true,
      })
      expect(report.tasks).toHaveLength(8)
      for (const task of report.tasks) {
        expect(task.passed, task.id).toBe(true)
        expect(isSafeDeepLink(task.deep_link), task.id).toBe(true)
        // Strict round-trip parity with web/src/core/address.ts (not merely !toThrow)
        expect(encode(decode(task.deep_link)), task.id).toBe(task.deep_link === './' ? '' : task.deep_link)
        expect(task.null_alternative.baseline_kind).toBe('documented_manual_null_alternative')
      }
    })

    it('isolates task failures cleanly without crashing and fails T2/T8 on a broken dataset', () => {
      const brokenDir = join(tmpRoot, 'broken-bench-homes')
      mkdirSync(brokenDir, { recursive: true })
      makeSyntheticHomes(brokenDir, { allNullCondoYields: true, emptyTransactions: true })

      const res = runCli(BENCH_CLI, ['--data', brokenDir, '--mode', 'synthetic'])
      expect(res.status).toBe(1)
      const report = JSON.parse(res.stdout)
      expect(report.tasks).toHaveLength(8)
      const t2 = report.tasks.find((t: { id: string }) => t.id === 'T2')
      const t8 = report.tasks.find((t: { id: string }) => t.id === 'T8')
      expect(t2.passed).toBe(false)
      expect(t2.checks.at_least_one_positive_yield).toBe(false)
      expect(t8.passed).toBe(false)
      expect(t8.checks.shard_transactions_loaded).toBe(false)

      // Running singapore mode on synthetic dataset must not crash; records failures cleanly in JSON
      const sgOnSynth = runCli(BENCH_CLI, ['--data', synthDir, '--mode', 'singapore'])
      expect(sgOnSynth.status).toBe(1)
      const sgReport = JSON.parse(sgOnSynth.stdout)
      expect(sgReport.tasks).toHaveLength(8)
      expect(sgReport.tasks.find((t: { id: string }) => t.id === 'T2').passed).toBe(false)
      expect(sgReport.tasks.find((t: { id: string }) => t.id === 'T8').passed).toBe(false)
    })

    it('fails closed on missing --data or invalid --mode', () => {
      expect(runCli(BENCH_CLI, []).status).toBe(1)
      expect(runCli(BENCH_CLI, ['--data', synthDir, '--mode', 'invalid']).status).toBe(1)
    })
  })

  describe('scorecard.mjs (budgets, --dist real-shard check, corrupt JSON, invalid --today, alerts, missing files)', () => {
    it('reports byte counts, class/location/footprint/thin metrics, and freshness accurately in json and markdown', () => {
      const okRun = runCli(SCORECARD_CLI, ['--data', synthDir, '--today', '2026-12-27', '--format', 'json'])
      expect(okRun.status).toBe(0)
      const sc = JSON.parse(okRun.stdout)
      expect(sc.freshness.stale).toBe(false)
      expect(sc.inventory.homes_total).toBe(9)
      expect(sc.inventory.homes_by_class.HDB.count).toBe(5)
      expect(sc.inventory.homes_by_class.Condo.count).toBe(3)
      expect(sc.inventory.homes_by_class.Mixed.count).toBe(1)
      expect(sc.inventory.locations).toMatchObject({ verified: 7, approximate: 1, failed: 1, unverified: 2 })
      expect(sc.inventory.footprints).toMatchObject({ available: true, matched_homes: 8, unmatched_homes: 1 })
      expect(sc.inventory.thin_evidence.sale.thin_count).toBe(1)
      expect(sc.inventory.thin_evidence.rent.thin_count).toBe(1)
      expect(sc.artifacts.home_index.gzip_bytes).toBeGreaterThan(0)
      expect(sc.artifacts.home_index.raw_bytes).toBeGreaterThan(sc.artifacts.home_index.gzip_bytes)

      const staleSc = buildScorecard(synthDir, { today: '2027-03-01' })
      expect(staleSc.freshness.stale).toBe(true)
      expect(staleSc.freshness.stale_sources).toEqual(['sale_hdb', 'sale_private', 'rent_hdb', 'rent_private'])
      expect(staleSc.alerts.some((a: { code: string }) => a.code === 'data_stale')).toBe(true)

      const mdRun = runCli(SCORECARD_CLI, ['--data', synthDir, '--today', '2026-12-27', '--format', 'markdown'])
      expect(mdRun.status).toBe(0)
      expect(mdRun.stdout).toContain('# Operational Health Scorecard')
      expect(mdRun.stdout).toContain('## Budgets')
      expect(mdRun.stdout).toContain('## Alerts')
    })

    it('rejects impossible --today calendar dates and corrupt JSON inside valid .json.gz files', () => {
      expect(runCli(SCORECARD_CLI, ['--data', synthDir, '--today', '2026-02-31']).status).toBe(1)
      expect(runCli(SCORECARD_CLI, ['--data', synthDir, '--today', '2026-99-99']).status).toBe(1)

      const corruptJsonDir = join(tmpRoot, 'corrupt-json-gz')
      mkdirSync(corruptJsonDir, { recursive: true })
      makeSyntheticHomes(corruptJsonDir, { includeTransit: true })
      // Valid gzip stream wrapping invalid JSON inside transit.json.gz
      writeFileSync(join(corruptJsonDir, 'rev-synth0000000001/transit.json.gz'), gzipSync(Buffer.from('{not valid json', 'utf8')))
      const res = runCli(SCORECARD_CLI, ['--data', corruptJsonDir, '--today', '2026-12-27'])
      expect(res.status).toBe(1)
      expect(res.stderr).toContain('Corrupt JSON artifact (transit)')
    })

    it('fires an actionable 80% budget_near_limit alert (exit 0), fails over 100%, and overrides stale manifest max_bytes under --dist', () => {
      const nearDir = join(tmpRoot, 'near-budget')
      mkdirSync(nearDir, { recursive: true })
      makeSyntheticHomes(nearDir, { padShardBytes: 56000 })
      const nearRun = runCli(SCORECARD_CLI, ['--data', nearDir, '--today', '2026-12-27', '--format', 'json'])
      expect(nearRun.status).toBe(0)
      const nearSc = JSON.parse(nearRun.stdout)
      const txBudget = nearSc.budgets.items.find((b: { name: string }) => b.name === 'homeTransactions')
      expect(txBudget.utilization_pct).toBeGreaterThanOrEqual(80)
      expect(txBudget.utilization_pct).toBeLessThanOrEqual(100)
      expect(txBudget.warn).toBe(true)
      expect(nearSc.alerts.some((a: { code: string; subject: string }) => a.code === 'budget_near_limit' && a.subject === 'homeTransactions')).toBe(true)

      // Over 100% of 64 KiB limit WITH stale manifest max_bytes: 1000 under --dist => MUST STILL FAIL exit 1!
      const overDir = join(tmpRoot, 'over-budget-dist')
      const distDir = join(tmpRoot, 'synth-dist')
      mkdirSync(overDir, { recursive: true })
      makeSyntheticHomes(overDir, { padShardBytes: 72000, staleMaxBytes: 1000, includeTransit: true })
      makeSyntheticDist(distDir)

      const overDistRun = runCli(SCORECARD_CLI, ['--data', overDir, '--dist', distDir, '--today', '2026-12-27', '--format', 'json'])
      expect(overDistRun.status).toBe(1)
      const overSc = JSON.parse(overDistRun.stdout)
      expect(overSc.ok).toBe(false)
      expect(overSc.status).toBe('fail')
      expect(overSc.budgets.dist_checked).toBe(true)
      const overTx = overSc.budgets.items.find((b: { name: string }) => b.name === 'homeTransactions')
      expect(overTx.ok).toBe(false)
      expect(overTx.utilization_pct).toBeGreaterThan(100)
      expect(overSc.alerts.some((a: { code: string; subject: string }) => a.code === 'budget_exceeded' && a.subject === 'homeTransactions')).toBe(true)
    })

    it('fails closed (exit 1) when any declared product or transaction shard is missing', () => {
      const missingShardDir = join(tmpRoot, 'missing-shard')
      mkdirSync(missingShardDir, { recursive: true })
      makeSyntheticHomes(missingShardDir)
      unlinkSync(join(missingShardDir, 'rev-synth0000000001/tx/2.json.gz'))
      const res = runCli(SCORECARD_CLI, ['--data', missingShardDir, '--today', '2026-12-27'])
      expect(res.status).toBe(1)
      expect(res.stderr).toContain('Missing declared transaction shard 2')
    })
  })
})
