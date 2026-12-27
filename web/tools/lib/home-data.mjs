// Pure-Node deterministic reader and analytical helpers for published `homes` directories.
// Zero external dependencies (Node 22 stdlib only). Mirrors web/src/core/ evidence & URL contracts.
import { existsSync, readFileSync, realpathSync, statSync } from 'node:fs'
import { dirname, isAbsolute, resolve, sep } from 'node:path'
import { gunzipSync } from 'node:zlib'

export const CLASS_NAMES = ['HDB', 'Condo', 'Landed', 'Mixed']
export const CLASS_BY_KEY = { hdb: 0, condo: 1, landed: 2, mixed: 3 }
export const LOCATION_NAMES = ['verified', 'approximate', 'failed']
export const SOURCE_KEYS = ['sale_hdb', 'sale_private', 'rent_hdb', 'rent_private']
export const AREA_BOUND_LABELS = { 0: 'exact', 1: 'about', 2: 'over', 3: 'up to' }
export const MIN_SAMPLE = 3
export const YIELD_AREA_MISMATCH_LIMIT = 0.25
export const HOME_VIEW = { lat: 1.3521, lon: 103.8198, zoom: 10.6, pitch: 0, bearing: 0 }
export const MAX_COMPARE = 4
export const PRODUCT_VERSIONS = {
  home_index: 1,
  home_signals: 1,
  home_trends: 1,
  home_transactions: 1,
  home_flat_types: 1,
  home_footprints: 2,
  transit: 1,
  catalog: 1,
  primary_schools: 1,
}

const VALID_REVISION_RE = /^[A-Za-z0-9._-]+$/
const RANGE_KEYS = ['psf', 'price', 'chg', 'yld', 'psf_yr', 'station', 'match', 'rent', 'rpsf', 'area', 'lease', 'n']
const RANGE_KEY_SET = new Set(RANGE_KEYS)
const SALE_MEASURES = ['psf', 'price', 'chg', 'yld', 'lease', 'psf_yr', 'station', 'match']
const RENT_MEASURES = ['rent', 'rpsf', 'yld', 'station', 'match']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const ID_RE = /^[\p{L}\p{N}][\p{L}\p{N}-]{0,120}$/u
const FLAT_RE = /^[A-Z0-9 -]{1,30}$/
const DATASET_RE = /^[a-z_]{1,60}$/
const LOOK_SET = new Set(['teal', 'heat', 'violet', 'spectrum', 'ryg'])
const RAD = Math.PI / 180

const SHORT_WORDS = {
  AVENUE: 'AVE', STREET: 'ST', ROAD: 'RD', DRIVE: 'DR', CRESCENT: 'CRES', CENTRAL: 'CTRL',
  CENTRE: 'CTR', CENTER: 'CTR', CLOSE: 'CL', NORTH: 'NTH', SOUTH: 'STH', UPPER: 'UPP',
  LORONG: 'LOR', JALAN: 'JLN', BUKIT: 'BT', TERRACE: 'TER', PLACE: 'PL', GARDENS: 'GDNS',
  GARDEN: 'GDN', HEIGHTS: 'HTS', PARK: 'PK', TANJONG: 'TG', KAMPONG: 'KG', KAMPUNG: 'KG',
  COMMONWEALTH: 'CWEALTH', SAINT: 'ST', MOUNT: 'MT', SQUARE: 'SQ',
}
const LONG_WORDS = new Map(Object.entries(SHORT_WORDS).map(([long, short]) => [short, long]))

export const groupInt = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
export const count = (n) => (n == null || Number.isNaN(n) ? '–' : groupInt(n))

export function isValidIsoDate(str) {
  if (typeof str !== 'string') return false
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(str)
  if (!m) return false
  const y = Number(m[1])
  const mo = Number(m[2])
  const d = Number(m[3])
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return false
  const dt = new Date(Date.UTC(y, mo - 1, d))
  return dt.getUTCFullYear() === y && dt.getUTCMonth() === mo - 1 && dt.getUTCDate() === d
}

/**
 * Resolves a relative path strictly inside `root`, rejecting absolute paths, `..` traversal,
 * null bytes, and symlink escapes (verified via `realpathSync`).
 */
export function resolveInside(root, ...parts) {
  if (!root || typeof root !== 'string') throw new Error('Invalid root directory')
  if (!parts.length) throw new Error('Missing relative path segment')
  const rootReal = realpathSync(resolve(root))
  const cleaned = []
  for (const raw of parts) {
    if (typeof raw !== 'string' || !raw.length) throw new Error('Manifest path segment must be a non-empty string')
    if (raw.includes('\0')) throw new Error(`Invalid null byte in manifest path: "${raw}"`)
    if (isAbsolute(raw) || raw.startsWith('/') || raw.startsWith('\\') || /^[A-Za-z]:/.test(raw)) {
      throw new Error(`Manifest path must be relative, not absolute: "${raw}"`)
    }
    const segments = raw.split(/[/\\]+/)
    for (const seg of segments) {
      if (seg === '..') throw new Error(`Manifest path traversal ("..") is forbidden: "${raw}"`)
    }
    cleaned.push(raw)
  }

  const candidate = resolve(rootReal, ...cleaned)
  const isContained = (target) => target !== rootReal && target.startsWith(rootReal + sep)
  if (!isContained(candidate)) {
    throw new Error(`Manifest path escapes data root: "${cleaned.join('/')}"`)
  }

  if (existsSync(candidate)) {
    const real = realpathSync(candidate)
    if (!isContained(real)) {
      throw new Error(`Manifest path escapes data root via symlink: "${cleaned.join('/')}"`)
    }
    return real
  }

  // Even when the leaf does not exist yet, ensure no existing ancestor symlink escapes root.
  let probe = dirname(candidate)
  while (probe !== rootReal && probe.startsWith(rootReal + sep)) {
    if (existsSync(probe)) {
      const realParent = realpathSync(probe)
      if (realParent !== rootReal && !realParent.startsWith(rootReal + sep)) {
        throw new Error(`Manifest path ancestor escapes data root via symlink: "${cleaned.join('/')}"`)
      }
      break
    }
    const next = dirname(probe)
    if (next === probe) break
    probe = next
  }

  return candidate
}

export function validateRevisionToken(rev, fieldName = 'revision') {
  if (typeof rev !== 'string' || !rev || rev === '.' || rev === '..' || !VALID_REVISION_RE.test(rev)) {
    throw new Error(`Invalid manifest ${fieldName}: ${String(rev)}`)
  }
}

export function validateSiteUrl(siteUrl) {
  if (siteUrl == null || siteUrl === '') return ''
  if (typeof siteUrl !== 'string') throw new Error('Invalid --site-url: expected string')
  const trimmed = siteUrl.trim()
  if (!trimmed) return ''
  if (/[\r\n\t]/.test(trimmed)) throw new Error('Invalid --site-url: control characters are not allowed')
  if (trimmed.startsWith('//')) throw new Error(`Invalid --site-url "${trimmed}": protocol-relative URLs are not allowed`)
  if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(trimmed)) {
    let parsed
    try {
      parsed = new URL(trimmed)
    } catch {
      throw new Error(`Invalid --site-url "${trimmed}"`)
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      throw new Error(`Unsupported --site-url scheme "${parsed.protocol}": only http(s) or relative paths are allowed`)
    }
    return trimmed
  }
  return trimmed
}

export function money(v) {
  if (v == null || Number.isNaN(v)) return '–'
  if (v >= 1e6) return `$${(v / 1e6).toFixed(2)}M`
  if (v >= 1e5) return `$${Math.round(v / 1e3)}k`
  return `$${groupInt(v)}`
}

export function distance(m) {
  if (m == null || Number.isNaN(m)) return '–'
  return m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m / 10) * 10} m`
}

export function formatPsf(v, decimals = 0) {
  if (v == null || Number.isNaN(v)) return '–'
  return decimals > 0 ? `$${Number(v).toFixed(decimals)}` : `$${groupInt(v)}`
}

export function formatPct(ratio, signed = true) {
  if (ratio == null || Number.isNaN(ratio)) return '–'
  const sign = signed ? (ratio > 0 ? '+' : ratio < 0 ? '-' : '') : ''
  return `${sign}${Math.abs(ratio * 100).toFixed(1)}%`
}

export function formatYield(ratio) {
  if (ratio == null || Number.isNaN(ratio)) return '–'
  return `${(ratio * 100).toFixed(2)}%`
}

export function monthLabel(m) {
  if (m == null || !Number.isFinite(m)) return null
  return `${MONTHS[m % 12]} ${Math.floor(m / 12)}`
}

export function monthIso(m) {
  if (m == null || !Number.isFinite(m)) return null
  return `${Math.floor(m / 12)}-${String((m % 12) + 1).padStart(2, '0')}`
}

export function leaseYearsLeft(leaseEnd, asOfYear) {
  if (leaseEnd == null) return null
  if (leaseEnd === 0 || leaseEnd >= 9999) return 999
  return Math.max(0, leaseEnd - asOfYear)
}

export function psfPerLeaseYear(psf, leaseEnd, asOfYear) {
  if (psf == null || leaseEnd == null || leaseEnd <= 0 || leaseEnd >= 9999) return null
  const left = leaseEnd - asOfYear
  return left < 1 ? null : psf / left
}

export function formatPsfPerLeaseYr(v) {
  if (v == null || !Number.isFinite(v)) return '–'
  return `$${v >= 99.95 ? groupInt(v) : Number(v).toFixed(1)}/yr`
}

export function leaseLabel(leaseEnd, asOfYear) {
  if (leaseEnd == null) return 'Unknown'
  if (leaseEnd === 0) return 'Freehold'
  if (leaseEnd >= 9999) return '999-year lease'
  return `${Math.max(0, leaseEnd - asOfYear)} yrs left (${leaseEnd})`
}

export function normalizeFlatType(raw) {
  if (raw == null) return null
  const text = String(raw).trim().toUpperCase().replace(/-/g, ' ').replace(/\s+/g, ' ')
  return text || null
}

export function formatAreaSize(areaSqft, boundCode = 0) {
  if (areaSqft == null || !Number.isFinite(areaSqft)) return '–'
  const formatted = `${groupInt(areaSqft)} sqft`
  if (boundCode === 1) return `about ${formatted}`
  if (boundCode === 2) return `over ${formatted}`
  if (boundCode === 3) return `up to ${formatted}`
  return formatted
}

export function areaBoundLabel(boundCode) {
  return AREA_BOUND_LABELS[boundCode] ?? 'exact'
}

/**
 * Computes per-row transaction PSF.
 * Open-ended floor-area bands (`b=2` "over", `b=3` "up to") never have a reliable midpoint,
 * so PSF is withheld (`null`). Exact (`b=0`) and midpoint (`b=1`) bands compute `amount / area`.
 */
export function transactionPsf(amount, areaSqft, boundCode = 0, isRent = false) {
  if (amount == null || areaSqft == null || areaSqft <= 0) return null
  if (boundCode === 2 || boundCode === 3) return null
  const raw = amount / areaSqft
  return isRent ? Math.round(raw * 100) / 100 : Math.round(raw)
}

export function metres(lat1, lon1, lat2, lon2) {
  const x = (lon2 - lon1) * Math.cos(((lat1 + lat2) / 2) * RAD) * 111320
  return Math.hypot(x, (lat2 - lat1) * 110574)
}

export function median(values) {
  const present = values.filter((v) => v != null && Number.isFinite(v)).sort((a, b) => a - b)
  if (!present.length) return null
  const mid = present.length >> 1
  return present.length % 2 ? present[mid] : (present[mid - 1] + present[mid]) / 2
}

export const slug = (name) =>
  String(name).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')

export function withIds(data) {
  if (!data || typeof data !== 'object' || !data.homes || typeof data.homes !== 'object') {
    throw new Error('home_index is missing homes columns')
  }
  if (!Array.isArray(data.homes.name)) {
    throw new Error('home_index is missing required column "name"')
  }
  const odd = data.homes.id
  if (Array.isArray(odd)) return data
  if (odd == null || typeof odd !== 'object') throw new Error('home_index is missing homes.id')
  return {
    ...data,
    homes: {
      ...data.homes,
      id: data.homes.name.map((n, i) => odd[i] ?? odd[String(i)] ?? slug(n)),
    },
  }
}

export function checkIndex(data) {
  if (!data || typeof data !== 'object' || !data.homes || typeof data.homes !== 'object') {
    throw new Error('home_index is missing homes columns')
  }
  const requiredCols = ['id', 'name', 'alt', 'cls', 'area', 'lat', 'lon', 'loc', 'lease_end', 'psf', 'price', 'sale_n', 'sale_w', 'sale_area', 'rent', 'rent_psf', 'rent_n', 'rent_w', 'rent_area', 'chg', 'yld', 'station', 'station_m']
  const n = data.homes.id?.length
  if (!Array.isArray(data.homes.id) || !n) throw new Error('home_index is empty')
  for (const col of requiredCols) {
    if (!Array.isArray(data.homes[col])) throw new Error(`home_index is missing required column "${col}"`)
  }
  for (const [key, column] of Object.entries(data.homes)) {
    if (!Array.isArray(column) || column.length !== n) {
      throw new Error(`home_index column "${key}" length mismatch (expected ${n}, got ${Array.isArray(column) ? column.length : typeof column})`)
    }
  }
  if (!Array.isArray(data.stations)) throw new Error('home_index is missing stations array')
}

export function readCompressedJson(filePath, label = filePath) {
  if (!existsSync(filePath)) throw new Error(`Missing required data file (${label}): ${filePath}`)
  let buf
  try {
    buf = readFileSync(filePath)
  } catch (err) {
    throw new Error(`Failed to read ${label}: ${err.message}`)
  }
  let rawBytes = buf
  if (buf.length >= 2 && buf[0] === 0x1f && buf[1] === 0x8b) {
    try {
      rawBytes = gunzipSync(buf)
    } catch (err) {
      throw new Error(`Corrupt gzip archive (${label}): ${err.message}`)
    }
  }
  try {
    return {
      data: JSON.parse(rawBytes.toString('utf8')),
      gzipBytes: buf.length,
      rawBytes: rawBytes.length,
      compressed: buf !== rawBytes,
    }
  } catch (err) {
    throw new Error(`Corrupt JSON (${label}): ${err.message}`)
  }
}

export function validateTransactionsProduct(entry) {
  if (!entry || typeof entry !== 'object') throw new Error('Manifest product "home_transactions" is invalid')
  if (typeof entry.path !== 'string' || !entry.path.includes('{shard}')) {
    throw new Error(`Manifest product "home_transactions" path must contain "{shard}" (got ${String(entry.path)})`)
  }
  if (!Number.isInteger(entry.shards) || entry.shards < 1 || entry.shards > 100000) {
    throw new Error(`Manifest product "home_transactions" must declare a positive integer shards count (got ${String(entry.shards)})`)
  }
}

function validateManifest(manifest) {
  if (!manifest || typeof manifest !== 'object') throw new Error('manifest.json must be a JSON object')
  if (manifest.schema !== 1) throw new Error(`Unsupported manifest schema: ${String(manifest.schema)} (expected 1)`)
  validateRevisionToken(manifest.revision, 'revision')
  if (manifest.previous_revision != null) validateRevisionToken(manifest.previous_revision, 'previous_revision')
  if (!isValidIsoDate(manifest.as_of)) {
    throw new Error(`manifest.json has invalid calendar as_of date: ${String(manifest.as_of)}`)
  }
  if (!manifest.products || typeof manifest.products !== 'object') throw new Error('manifest.json is missing products')
  if (!manifest.products.home_index?.path) throw new Error('manifest.json is missing required product "home_index"')
  if (!manifest.end_month || typeof manifest.end_month !== 'object') throw new Error('manifest.json is missing end_month')
  if (!manifest.expected_by || typeof manifest.expected_by !== 'object') throw new Error('manifest.json is missing expected_by')

  for (const key of SOURCE_KEYS) {
    const exp = manifest.expected_by[key]
    if (exp != null && !isValidIsoDate(exp)) {
      throw new Error(`manifest.json has invalid expected_by date for ${key}: ${String(exp)}`)
    }
  }

  for (const [name, entry] of Object.entries(manifest.products)) {
    if (!entry || typeof entry !== 'object' || typeof entry.path !== 'string' || !entry.path) {
      throw new Error(`Manifest product "${name}" has invalid path`)
    }
    if (name in PRODUCT_VERSIONS && entry.version !== PRODUCT_VERSIONS[name]) {
      throw new Error(`Unsupported version ${String(entry.version)} for product "${name}" (expected ${PRODUCT_VERSIONS[name]})`)
    }
    if (name === 'home_transactions') validateTransactionsProduct(entry)
  }
}

function parseCoord(val, lo, hi) {
  if (val === null || val === undefined || typeof val === 'boolean') return null
  if (typeof val === 'string' && val.trim() === '') return null
  const num = Number(val)
  return Number.isFinite(num) && num >= lo && num <= hi ? num : null
}

function parsePrimarySchoolsPayload(payload) {
  if (!payload) return null
  const out = []
  const push = (name, latRaw, lonRaw, status = 'operational') => {
    const lat = parseCoord(latRaw, -90, 90)
    const lon = parseCoord(lonRaw, -180, 180)
    if (typeof name === 'string' && name.trim() && lat != null && lon != null) {
      out.push({ name: name.trim(), lat, lon, status: String(status || 'operational') })
    }
  }
  const fromRows = (rows) => {
    for (const r of rows) {
      if (!r || typeof r !== 'object') continue
      push(r.name, r.lat, r.lon, r.status ?? 'operational')
    }
  }
  const fromColumns = (cols) => {
    const names = cols.name, lats = cols.lat, lons = cols.lon, statuses = cols.status
    if (!Array.isArray(names) || !Array.isArray(lats) || !Array.isArray(lons)) return false
    for (let i = 0; i < names.length; i++) {
      push(names[i], lats[i], lons[i], Array.isArray(statuses) ? statuses[i] : 'operational')
    }
    return true
  }

  if (Array.isArray(payload)) {
    fromRows(payload)
  } else if (typeof payload === 'object') {
    if (Array.isArray(payload.schools)) fromRows(payload.schools)
    else if (payload.schools && typeof payload.schools === 'object') fromColumns(payload.schools)
    else if (Array.isArray(payload.items)) fromRows(payload.items)
    else if (Array.isArray(payload.columns) && Array.isArray(payload.rows)) {
      const ni = payload.columns.indexOf('name')
      const lati = payload.columns.indexOf('lat')
      const loni = payload.columns.indexOf('lon')
      const si = payload.columns.indexOf('status')
      if (ni >= 0 && lati >= 0 && loni >= 0) {
        for (const r of payload.rows) push(r[ni], r[lati], r[loni], si >= 0 ? r[si] : 'operational')
      }
    } else {
      fromColumns(payload)
    }
  }
  return out
}

/**
 * Opens and validates a published `homes` directory read-only.
 * Fails closed if the directory, manifest, paths, versions, or any declared product is missing/corrupt.
 */
export function openHomesData(dataDir) {
  if (!dataDir || typeof dataDir !== 'string') throw new Error('Missing --data directory path')
  const resolved = resolve(dataDir)
  if (!existsSync(resolved) || !statSync(resolved).isDirectory()) {
    throw new Error(`Data directory does not exist or is not a directory: ${dataDir}`)
  }
  const root = realpathSync(resolved)
  const manifestPath = resolveInside(root, 'manifest.json')
  if (!existsSync(manifestPath)) throw new Error(`Missing manifest.json in ${dataDir}`)

  let manifest
  try {
    manifest = JSON.parse(readFileSync(manifestPath, 'utf8'))
  } catch (err) {
    throw new Error(`Invalid manifest.json: ${err.message}`)
  }
  validateManifest(manifest)

  // Validate containment of ALL declared product paths up front so traversal fails closed immediately.
  for (const [name, entry] of Object.entries(manifest.products)) {
    if (name === 'home_transactions') {
      resolveInside(root, entry.path.replace('{shard}', '0'))
    } else {
      resolveInside(root, entry.path)
    }
  }
  if (manifest.basemap?.path) resolveInside(root, manifest.basemap.path)
  if (manifest.fonts) resolveInside(root, manifest.fonts)

  const readProduct = (name, required = false) => {
    const entry = manifest.products[name]
    if (!entry) {
      if (required) throw new Error(`Manifest does not declare required product "${name}"`)
      return null
    }
    const fullPath = resolveInside(root, entry.path)
    return readCompressedJson(fullPath, name).data
  }

  const index = withIds(readProduct('home_index', true))
  checkIndex(index)
  const flats = readProduct('home_flat_types', false)
  if (flats && (!Array.isArray(flats.types) || !flats.by_type || typeof flats.by_type !== 'object')) {
    throw new Error('Corrupt home_flat_types: missing types/by_type')
  }
  const signals = readProduct('home_signals', false)
  if (signals && (!Array.isArray(signals.dims) || !Array.isArray(signals.scores))) {
    throw new Error('Corrupt home_signals: missing dims/scores')
  }
  const trends = readProduct('home_trends', false)
  const footprints = readProduct('home_footprints', false)
  const catalog = readProduct('catalog', false)

  // Validate declared primary_schools product if present in manifest; also check revision file & catalog fallback lazily.
  let primarySchools = null
  let primarySchoolsSource = null
  if (manifest.products.primary_schools) {
    const parsed = parsePrimarySchoolsPayload(readProduct('primary_schools', true))
    primarySchools = parsed ?? []
    primarySchoolsSource = 'primary_schools'
  } else {
    const revisionFile = resolveInside(root, manifest.revision, 'primary-schools.json.gz')
    if (existsSync(revisionFile)) {
      primarySchools = parsePrimarySchoolsPayload(readCompressedJson(revisionFile, 'primary_schools').data) ?? []
      primarySchoolsSource = 'primary_schools'
    }
  }

  const idToIndex = new Map()
  const nameToIndices = new Map()
  const altToIndices = new Map()
  for (let i = 0; i < index.homes.id.length; i++) {
    idToIndex.set(index.homes.id[i].toLowerCase(), i)
    const nameKey = index.homes.name[i].trim().toLowerCase()
    const list = nameToIndices.get(nameKey) ?? []
    list.push(i)
    nameToIndices.set(nameKey, list)
    const alt = (index.homes.alt[i] || '').trim().toLowerCase()
    if (alt) {
      const aList = altToIndices.get(alt) ?? []
      aList.push(i)
      altToIndices.set(alt, aList)
    }
  }

  const shardCache = new Map()
  const getShard = (shardNum) => {
    const prod = manifest.products.home_transactions
    if (!prod) return null
    if (shardCache.has(shardNum)) return shardCache.get(shardNum)
    const rel = prod.path.replace('{shard}', String(shardNum))
    const fullPath = resolveInside(root, rel)
    const parsed = readCompressedJson(fullPath, `home_transactions shard ${shardNum}`).data
    shardCache.set(shardNum, parsed)
    return parsed
  }

  const getTransactions = (homeIndex) => {
    const prod = manifest.products.home_transactions
    if (!prod) return { m: [], k: [], a: [], z: [], b: [], f: [], t: [] }
    const shard = getShard(homeIndex % prod.shards)
    return shard[String(homeIndex)] ?? { m: [], k: [], a: [], z: [], b: [], f: [], t: [] }
  }

  let catalogPrimarySchoolsLoaded = false
  const getPrimarySchools = () => {
    if (primarySchools !== null) return { schools: primarySchools, source: primarySchoolsSource }
    if (!catalogPrimarySchoolsLoaded && catalog?.datasets) {
      catalogPrimarySchoolsLoaded = true
      const entry = catalog.datasets.find((d) => d.id === 'primary_schools')
      if (entry?.pages?.length) {
        const collected = []
        for (const page of entry.pages) {
          const pagePath = resolveInside(root, manifest.revision, page.path)
          const rows = parsePrimarySchoolsPayload(readCompressedJson(pagePath, `catalog:${page.path}`).data)
          if (rows) collected.push(...rows)
        }
        if (collected.length) {
          primarySchools = collected
          primarySchoolsSource = 'catalog:primary_schools'
        }
      }
    }
    return primarySchools ? { schools: primarySchools, source: primarySchoolsSource } : null
  }

  const flatMaps = new Map()
  const getFlatTypeEntry = (flatType) => {
    const norm = normalizeFlatType(flatType)
    if (!norm || !flats?.by_type?.[norm]) return null
    if (!flatMaps.has(norm)) {
      const bucket = flats.by_type[norm]
      const indexByHome = new Map()
      for (let k = 0; k < bucket.homes.length; k++) indexByHome.set(bucket.homes[k], k)
      flatMaps.set(norm, { flatType: norm, data: bucket, indexByHome })
    }
    return flatMaps.get(norm)
  }

  const asOfYear = Number(manifest.as_of.slice(0, 4))

  return {
    root,
    manifest,
    asOfYear,
    index,
    homes: index.homes,
    stations: index.stations,
    flats,
    signals,
    trends,
    footprints,
    catalog,
    idToIndex,
    nameToIndices,
    altToIndices,
    getTransactions,
    getFlatTypeEntry,
    getPrimarySchools,
  }
}

/** Matches web/src/core/evidence.ts::ofClass: mixed (3) belongs to both condo (1) and landed (2). */
export function matchesClasses(cls, selectedClasses) {
  if (!selectedClasses?.length) return true
  return selectedClasses.includes(cls) || (cls === 3 && (selectedClasses.includes(1) || selectedClasses.includes(2)))
}

/**
 * Returns the active metrics for home `i` under optional `flatType`.
 * Strict flat-type membership: if `flatType` is set and home `i` is not HDB or is absent from
 * `home-flat-types.json.gz` for that type, `flat_member` is `false` and ALL flat metrics are `null` / `0`.
 */
export function homeFigures(dataset, i, flatType = null) {
  const h = dataset.homes
  const normFlat = normalizeFlatType(flatType)
  if (!normFlat) {
    return {
      flat: null,
      flat_member: true,
      psf: h.psf[i],
      price: h.price[i],
      sale_n: h.sale_n[i],
      sale_w: h.sale_w[i],
      sale_area: h.sale_area[i],
      rent: h.rent[i],
      rent_psf: h.rent_psf[i],
      rent_n: h.rent_n[i],
      rent_w: h.rent_w[i],
      rent_area: h.rent_area[i],
      chg: h.chg[i],
      yld: h.yld[i],
    }
  }
  if (h.cls[i] !== 0) {
    return {
      flat: normFlat,
      flat_member: false,
      psf: null, price: null, sale_n: 0, sale_w: 0, sale_area: null,
      rent: null, rent_psf: null, rent_n: 0, rent_w: 0, rent_area: null,
      chg: null, yld: null,
    }
  }
  const entry = dataset.getFlatTypeEntry(normFlat)
  const k = entry?.indexByHome.get(i)
  if (k === undefined) {
    return {
      flat: normFlat,
      flat_member: false,
      psf: null, price: null, sale_n: 0, sale_w: 0, sale_area: null,
      rent: null, rent_psf: null, rent_n: 0, rent_w: 0, rent_area: null,
      chg: null, yld: null,
    }
  }
  const t = entry.data
  return {
    flat: normFlat,
    flat_member: true,
    psf: t.psf[k],
    price: t.price[k],
    sale_n: t.sale_n[k],
    sale_w: t.sale_w[k],
    sale_area: t.sale_area[k],
    rent: t.rent[k],
    rent_psf: null,
    rent_n: t.rent_n[k],
    rent_w: t.rent_w[k],
    rent_area: null,
    chg: t.chg[k],
    yld: t.yld[k],
  }
}

/**
 * Explains why a home's gross yield is present or withheld, mirroring src/main/home_products/rules.py.
 */
export function explainYield(dataset, i, flatType = null) {
  const h = dataset.homes
  const fig = homeFigures(dataset, i, flatType)
  if (fig.yld != null) {
    return {
      available: true,
      value: fig.yld,
      reason_code: null,
      explanation: null,
      details: {
        sale_n: fig.sale_n,
        rent_n: fig.rent_n,
        sale_area_sqft: fig.sale_area,
        rent_area_sqft: fig.rent_area,
      },
    }
  }

  const isHdb = h.cls[i] === 0
  const normFlat = normalizeFlatType(flatType)

  if (normFlat && !fig.flat_member) {
    return {
      available: false,
      value: null,
      reason_code: 'no_matching_flat_type',
      explanation: isHdb
        ? `withheld: block has no ${normFlat} flat records`
        : `withheld: ${CLASS_NAMES[h.cls[i]]} homes do not have HDB flat type ${normFlat}`,
      details: { flat_type: normFlat, class: CLASS_NAMES[h.cls[i]], sale_n: 0, rent_n: 0, min_required: MIN_SAMPLE },
    }
  }

  if (isHdb) {
    if (normFlat) {
      const lacksSale = fig.sale_n < MIN_SAMPLE
      const lacksRent = fig.rent_n < MIN_SAMPLE
      if (lacksSale || lacksRent) {
        const parts = []
        if (lacksSale) parts.push(`<${MIN_SAMPLE} sales (${fig.sale_n})`)
        if (lacksRent) parts.push(`<${MIN_SAMPLE} rentals (${fig.rent_n})`)
        return {
          available: false,
          value: null,
          reason_code: 'thin_samples',
          explanation: `withheld: ${normFlat} has ${parts.join(' and ')}`,
          details: { flat_type: normFlat, sale_n: fig.sale_n, rent_n: fig.rent_n, min_required: MIN_SAMPLE },
        }
      }
      return {
        available: false,
        value: null,
        reason_code: 'missing_price_or_rent',
        explanation: `withheld: ${normFlat} is missing median sale price or monthly rent`,
        details: { flat_type: normFlat, sale_n: fig.sale_n, rent_n: fig.rent_n },
      }
    }

    if (!dataset.flats) {
      return {
        available: false,
        value: null,
        reason_code: 'flat_types_unavailable',
        explanation: 'withheld: flat-type product unavailable (HDB yield is never computed across mixed flat types)',
        details: { sale_n: fig.sale_n, rent_n: fig.rent_n, min_required: MIN_SAMPLE },
      }
    }

    const breakdown = getHomeFlatBreakdown(dataset, i)
    if (!breakdown.length) {
      return {
        available: false,
        value: null,
        reason_code: 'thin_samples',
        explanation: `withheld: no flat-type transaction records available (HDB yield requires >=${MIN_SAMPLE} sales and >=${MIN_SAMPLE} rentals within one flat type)`,
        details: { sale_n: fig.sale_n, rent_n: fig.rent_n, min_required: MIN_SAMPLE },
      }
    }
    const summary = breakdown.map((b) => `${b.flat_type}: ${b.sale_n} sales, ${b.rent_n} rentals`).join('; ')
    return {
      available: false,
      value: null,
      reason_code: 'thin_samples',
      explanation: `withheld: no single HDB flat type has >=${MIN_SAMPLE} sales and >=${MIN_SAMPLE} rentals (${summary})`,
      details: {
        sale_n: fig.sale_n,
        rent_n: fig.rent_n,
        min_required: MIN_SAMPLE,
        flat_types: breakdown.map((b) => ({ flat_type: b.flat_type, sale_n: b.sale_n, rent_n: b.rent_n })),
      },
    }
  }

  // Private (Condo, Landed, Mixed)
  const lacksSale = fig.sale_n < MIN_SAMPLE
  const lacksRent = fig.rent_n < MIN_SAMPLE
  if (lacksSale || lacksRent) {
    const parts = []
    if (lacksSale) parts.push(`<${MIN_SAMPLE} sales (${fig.sale_n})`)
    if (lacksRent) parts.push(`<${MIN_SAMPLE} rentals (${fig.rent_n})`)
    return {
      available: false,
      value: null,
      reason_code: 'thin_samples',
      explanation: `withheld: ${parts.join(' and ')}`,
      details: { sale_n: fig.sale_n, rent_n: fig.rent_n, min_required: MIN_SAMPLE },
    }
  }

  if (fig.sale_area != null && fig.rent_area != null && fig.sale_area > 0) {
    const diffRatio = Math.abs(fig.rent_area / fig.sale_area - 1)
    if (diffRatio > YIELD_AREA_MISMATCH_LIMIT) {
      const mismatchPct = Math.round(diffRatio * 1000) / 10
      return {
        available: false,
        value: null,
        reason_code: 'area_mismatch',
        explanation: `withheld: >25% sale-vs-rent median floor-area mismatch (sold ${groupInt(fig.sale_area)} sqft vs rented ${groupInt(fig.rent_area)} sqft, ${mismatchPct}% difference)`,
        details: {
          sale_area_sqft: fig.sale_area,
          rent_area_sqft: fig.rent_area,
          mismatch_pct: mismatchPct,
          threshold_pct: 25,
          sale_n: fig.sale_n,
          rent_n: fig.rent_n,
        },
      }
    }
  }

  if (fig.rent_psf == null) {
    return {
      available: false,
      value: null,
      reason_code: 'missing_rent_psf',
      explanation: 'withheld: rental PSF unavailable (rental floor areas are open-ended or missing)',
      details: { sale_n: fig.sale_n, rent_n: fig.rent_n, sale_area_sqft: fig.sale_area, rent_area_sqft: fig.rent_area },
    }
  }

  // Handle exact 25.0% integer-area rounding boundary: exact unrounded medians exceeded 25% while rounded integers hit ~25.0%.
  if (fig.psf != null && fig.sale_area != null && fig.rent_area != null && fig.sale_area > 0) {
    const hiRatio = Math.abs((fig.rent_area + 0.5) / Math.max(1, fig.sale_area - 0.5) - 1)
    const loRatio = Math.abs((fig.rent_area - 0.5) / (fig.sale_area + 0.5) - 1)
    if (hiRatio > YIELD_AREA_MISMATCH_LIMIT || loRatio > YIELD_AREA_MISMATCH_LIMIT) {
      const mismatchPct = Math.round(Math.abs(fig.rent_area / fig.sale_area - 1) * 1000) / 10
      return {
        available: false,
        value: null,
        reason_code: 'area_mismatch',
        explanation: `withheld: >25% sale-vs-rent median floor-area mismatch (sold ${groupInt(fig.sale_area)} sqft vs rented ${groupInt(fig.rent_area)} sqft, ~${mismatchPct}% rounded difference)`,
        details: {
          sale_area_sqft: fig.sale_area,
          rent_area_sqft: fig.rent_area,
          mismatch_pct: mismatchPct,
          threshold_pct: 25,
          rounding_boundary: true,
          sale_n: fig.sale_n,
          rent_n: fig.rent_n,
        },
      }
    }
  }

  return {
    available: false,
    value: null,
    reason_code: 'missing_psf_or_area',
    explanation: 'withheld: missing sale PSF or comparable floor area',
    details: { sale_n: fig.sale_n, rent_n: fig.rent_n, sale_area_sqft: fig.sale_area, rent_area_sqft: fig.rent_area },
  }
}

export function getHomeFlatBreakdown(dataset, i) {
  if (!dataset.flats || dataset.homes.cls[i] !== 0) return []
  const out = []
  for (const ft of dataset.flats.types) {
    const entry = dataset.getFlatTypeEntry(ft)
    const k = entry?.indexByHome.get(i)
    if (k === undefined) continue
    const t = entry.data
    const yldInfo = explainYield(dataset, i, ft)
    out.push({
      flat_type: ft,
      psf: t.psf[k],
      price: t.price[k],
      sale_n: t.sale_n[k],
      sale_w: t.sale_w[k],
      sale_area: t.sale_area[k],
      rent: t.rent[k],
      rent_n: t.rent_n[k],
      rent_w: t.rent_w[k],
      change_12m: t.chg[k],
      yield: t.yld[k],
      yield_explanation: yldInfo.explanation,
    })
  }
  return out
}

export function nearbyPrimarySchools(dataset, i) {
  const h = dataset.homes
  if (h.loc[i] === 2) return null
  const loaded = dataset.getPrimarySchools()
  if (!loaded) return null
  const lat = h.lat[i], lon = h.lon[i]
  const within1km = []
  const between1And2km = []
  for (const s of loaded.schools) {
    if (s.status && s.status !== 'operational') continue
    const d = metres(lat, lon, s.lat, s.lon)
    if (d <= 1000) within1km.push({ name: s.name, distance_m: Math.round(d / 10) * 10 })
    else if (d <= 2000) between1And2km.push({ name: s.name, distance_m: Math.round(d / 10) * 10 })
  }
  const byDist = (a, b) => a.distance_m - b.distance_m || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0)
  within1km.sort(byDist)
  between1And2km.sort(byDist)
  return {
    source: loaded.source,
    within_1km: within1km,
    between_1_and_2km: between1And2km,
  }
}

// Search normalization mirroring web/src/core/search.ts.
const plainText = (s) =>
  String(s).replace(/@/g, ' at ').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toUpperCase().replace(/['’`]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().replace(/^(BLK|BLOCK) /, '')
const shortWord = (w) => SHORT_WORDS[w] ?? w
const searchableForms = (s) => {
  const words = plainText(s).split(' ').filter(Boolean)
  const longForm = words.map((w, k) => (w === 'ST' && k > 0 && (k === words.length - 1 || /^\d/.test(words[k + 1])) ? 'STREET' : (LONG_WORDS.get(w) ?? w)))
  return ` ${words.map(shortWord).join(' ')} \n ${longForm.join(' ')} `
}

/**
 * Resolves a home target by exact id, exact name, exact estate alias, or unambiguous token search.
 * Returns `{ ok: true, index }` or `{ ok: false, reason: 'not_found' | 'ambiguous', candidates }`.
 */
export function resolveHomeTarget(dataset, rawTarget, candidateLimit = 10) {
  const target = String(rawTarget ?? '').trim()
  if (!target) return { ok: false, reason: 'not_found', candidates: [] }
  const lower = target.toLowerCase()

  if (dataset.idToIndex.has(lower)) return { ok: true, index: dataset.idToIndex.get(lower) }

  const byName = dataset.nameToIndices.get(lower)
  if (byName?.length === 1) return { ok: true, index: byName[0] }
  if (byName && byName.length > 1) {
    return { ok: false, reason: 'ambiguous', candidates: byName.slice(0, candidateLimit).map((i) => candidateSummary(dataset, i)) }
  }

  const byAlt = dataset.altToIndices.get(lower)
  if (byAlt?.length === 1) return { ok: true, index: byAlt[0] }
  if (byAlt && byAlt.length > 1) {
    return { ok: false, reason: 'ambiguous', candidates: byAlt.slice(0, candidateLimit).map((i) => candidateSummary(dataset, i)) }
  }

  const words = plainText(target).split(' ').filter(Boolean)
  if (!words.length) return { ok: false, reason: 'not_found', candidates: [] }
  const joined = ` ${words.map(shortWord).join(' ')}`
  const h = dataset.homes
  const hits = []

  for (let i = 0; i < h.id.length; i++) {
    const text = searchableForms(h.name[i]) + (h.alt[i] ? `\n${searchableForms(h.alt[i])}` : '')
    let matched = true
    for (let k = 0; k < words.length; k++) {
      const w = words[k]
      const whole = /^\d/.test(w) && k < words.length - 1
      if (!text.includes(whole ? ` ${w} ` : ` ${w}`) && !text.includes(` ${shortWord(w)} `)) {
        matched = false
        break
      }
    }
    if (!matched) continue
    const score = text.startsWith(`${joined} `) ? 4 : text.startsWith(joined) ? 3 : text.includes(joined) ? 2 : 1
    hits.push({ index: i, score, len: h.name[i].length, name: h.name[i] })
  }

  if (!hits.length) return { ok: false, reason: 'not_found', candidates: [] }
  hits.sort((a, b) => b.score - a.score || a.len - b.len || (a.name < b.name ? -1 : 1))
  if (hits.length === 1) return { ok: true, index: hits[0].index }
  return {
    ok: false,
    reason: 'ambiguous',
    candidates: hits.slice(0, candidateLimit).map((hit) => candidateSummary(dataset, hit.index)),
  }
}

function candidateSummary(dataset, i) {
  const h = dataset.homes
  return { id: h.id[i], name: h.name[i], alt: h.alt[i] || null, class: CLASS_NAMES[h.cls[i]], area: h.area[i] || null }
}

const trimNum = (v, dp) => String(Number(Number(v).toFixed(dp)))

/**
 * Generates a deep-link URL strictly compatible with web/src/core/address.ts::encode/decode.
 * NEVER encodes private `places=` (hard safety invariant).
 */
export function buildDeepLink(params = {}, siteUrl = '') {
  const safeBase = validateSiteUrl(siteUrl)
  const q = []
  const page = params.page === 'compare' || params.page === 'catalog' ? params.page : 'map'
  const ctx = params.ctx === 'rent' ? 'rent' : 'sale'
  const validMeasures = ctx === 'rent' ? RENT_MEASURES : SALE_MEASURES
  const defaultMeasure = validMeasures[0]
  const measure = validMeasures.includes(params.measure) ? params.measure : defaultMeasure

  if (page !== 'map') q.push(['page', page])
  if (page === 'catalog' && params.dataset && DATASET_RE.test(params.dataset)) q.push(['data', params.dataset])
  if (ctx !== 'sale') q.push(['for', ctx])
  if (measure !== defaultMeasure) q.push(['by', measure])

  const classes = [...new Set((params.classes ?? []).filter((c) => Number.isInteger(c) && c >= 0 && c <= 3))].sort((a, b) => a - b)
  if (classes.length) q.push(['type', classes.join('.')])

  const flat = normalizeFlatType(params.flat)
  if (flat && FLAT_RE.test(flat)) q.push(['flat', flat])

  const ranges = params.ranges ?? {}
  for (const k of RANGE_KEYS) {
    const r = ranges[k]
    if (!Array.isArray(r) || r.length !== 2) continue
    const lo = r[0] != null && Number.isFinite(r[0]) && Math.abs(r[0]) <= 1e9 ? r[0] : null
    const hi = r[1] != null && Number.isFinite(r[1]) && Math.abs(r[1]) <= 1e9 ? r[1] : null
    if (lo == null && hi == null) continue
    if (lo != null && hi != null && lo > hi) continue
    q.push([k, `${lo == null ? '' : trimNum(lo, 4)}~${hi == null ? '' : trimNum(hi, 4)}`])
  }

  if (params.reverse) q.push(['order', 'reverse'])
  if (params.home && ID_RE.test(params.home)) q.push(['home', params.home])

  const compare = [...new Set((params.compare ?? []).filter((id) => typeof id === 'string' && ID_RE.test(id)))].slice(0, MAX_COMPARE)
  if (compare.length) q.push(['compare', compare.join('.')])

  if (params.view && Number.isFinite(params.view.lat) && Number.isFinite(params.view.lon) && Number.isFinite(params.view.zoom)) {
    const lat = params.view.lat, lon = params.view.lon, zoom = params.view.zoom
    if (lat >= 1.1 && lat <= 1.6 && lon >= 103.4 && lon <= 104.3 && zoom >= 8 && zoom <= 19) {
      const at = [trimNum(lat, 5), trimNum(lon, 5), trimNum(zoom, 2)]
      if (at.join() !== [HOME_VIEW.lat, HOME_VIEW.lon, HOME_VIEW.zoom].join()) q.push(['at', at.join(',')])
    }
  }

  const query = q.length
    ? `?${q.map(([k, x]) => `${k}=${encodeURIComponent(x).replace(/%2C/g, ',').replace(/%7E/g, '~')}`).join('&')}`
    : ''

  if (!safeBase) return query || './'
  const base = safeBase.replace(/[?#].*$/, '')
  return query ? `${base}${query}` : base
}

function validBound(raw, lo, hi) {
  if (raw === '') return null
  const v = Number(raw)
  return Number.isFinite(v) && v >= lo && v <= hi ? v : undefined
}

/**
 * Validates that a deep link string is strictly valid for web/src/core/address.ts,
 * uses only safe relative or http(s) URLs, and NEVER leaks `places=`.
 */
export function isSafeDeepLink(url) {
  if (typeof url !== 'string' || !url.length || /[\r\n\t]/.test(url)) return false
  if (url.startsWith('//')) return false
  if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(url)) {
    let parsed
    try {
      parsed = new URL(url)
    } catch {
      return false
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false
  }
  const hashIndex = url.indexOf('#')
  const withoutHash = hashIndex >= 0 ? url.slice(0, hashIndex) : url
  const qIndex = withoutHash.indexOf('?')
  const search = qIndex >= 0 ? withoutHash.slice(qIndex) : ''
  const params = new URLSearchParams(search)
  if (params.has('places')) return false

  const allowedKeys = new Set([
    'page', 'data', 'for', 'by', 'type', 'flat', ...RANGE_KEYS,
    'every', 'order', 'year', 'look', 'flip', 'span', 'want', 'private', 'home', 'compare', 'at',
  ])
  for (const key of params.keys()) {
    if (!allowedKeys.has(key)) return false
  }

  const page = params.get('page')
  if (page != null && page !== 'compare' && page !== 'catalog') return false
  const dataParam = params.get('data')
  if (dataParam != null && (page !== 'catalog' || !DATASET_RE.test(dataParam))) return false

  const ctxRaw = params.get('for')
  if (ctxRaw != null && ctxRaw !== 'sale' && ctxRaw !== 'rent') return false
  const ctx = ctxRaw === 'rent' ? 'rent' : 'sale'
  const validMeasures = ctx === 'rent' ? RENT_MEASURES : SALE_MEASURES
  const by = params.get('by')
  if (by != null && !validMeasures.includes(by)) return false

  const type = params.get('type')
  if (type != null) {
    const parts = type.split('.')
    if (!parts.length || parts.some((p) => !/^[0-3]$/.test(p))) return false
  }

  const flat = params.get('flat')
  if (flat != null && !FLAT_RE.test(flat)) return false

  for (const k of RANGE_KEY_SET) {
    const raw = params.get(k)
    if (raw == null) continue
    const parts = raw.split('~')
    if (parts.length !== 2) return false
    const lo = validBound(parts[0], -1e9, 1e9)
    const hi = validBound(parts[1], -1e9, 1e9)
    if (lo === undefined || hi === undefined) return false
    if (lo == null && hi == null) return false
    if (lo != null && hi != null && lo > hi) return false
  }

  const order = params.get('order')
  if (order != null && order !== 'reverse') return false
  for (const flagKey of ['every', 'flip', 'private']) {
    const fv = params.get(flagKey)
    if (fv != null && fv !== '1') return false
  }
  const look = params.get('look')
  if (look != null && !LOOK_SET.has(look)) return false
  const year = params.get('year')
  if (year != null) {
    const y = validBound(year, 1990, 2100)
    if (y == null || !Number.isInteger(y)) return false
  }

  const home = params.get('home')
  if (home != null && !ID_RE.test(home)) return false

  const compare = params.get('compare')
  if (compare != null) {
    const ids = compare.split('.')
    if (!ids.length || ids.length > MAX_COMPARE || ids.some((id) => !ID_RE.test(id))) return false
  }

  const at = params.get('at')
  if (at != null) {
    const p = at.split(',')
    if (p.length !== 3 && p.length !== 5) return false
    const lat = validBound(p[0], 1.1, 1.6)
    const lon = validBound(p[1], 103.4, 104.3)
    const zoom = validBound(p[2], 8, 19)
    if (lat == null || lon == null || zoom == null) return false
    if (p.length === 5) {
      const pitch = validBound(p[3], 0, 70)
      const bearing = validBound(p[4], -360, 360)
      if (pitch == null || bearing == null) return false
    }
  }

  return true
}

export function buildProvenance(dataset, extras = {}) {
  const m = dataset.manifest
  const checkedDate = extras.checked_date ?? new Date().toISOString().slice(0, 10)
  if (!isValidIsoDate(checkedDate)) {
    throw new Error(`Invalid checked_date: ${String(checkedDate)}`)
  }
  const sourceWindows = {}
  const staleSources = []
  for (const key of SOURCE_KEYS) {
    const end = m.end_month[key] ?? null
    const exp = m.expected_by[key] ?? null
    const stale = end == null || (exp != null && exp < checkedDate)
    if (stale) staleSources.push(key)
    sourceWindows[key] = {
      end_month: end,
      end_month_iso: monthIso(end),
      end_month_label: monthLabel(end),
      expected_by: exp,
      stale,
    }
  }
  const caveats = [
    'Published medians use the latest 12 months, or 36 months when 12 months hold fewer than 3 transactions.',
    'Station and primary school distances are straight-line estimates; confirm school admission bands with OneMap.',
    'Private rental floor areas are URA midpoints or open bands (PSF and yield are estimates and withheld when sizes mismatch >25% or samples <3).',
    ...(extras.caveats ?? []),
  ]
  const out = {
    revision: m.revision,
    as_of: m.as_of,
    checked_date: checkedDate,
    source_windows: sourceWindows,
    total_matching: extras.total_matching ?? 0,
    caveats,
  }
  if (staleSources.length) out.stale_sources = staleSources
  if (extras.shown != null) out.shown = extras.shown
  return out
}
