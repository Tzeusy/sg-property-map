import { csvCell, type Cell } from './csv'

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })

export const MIN_CATEGORY_OPTIONS = 2
export const MAX_CATEGORY_OPTIONS = 40
export const MAX_SUMMARY_COLUMNS = 3

export interface TableColumn {
  key: string
  label: string
  /** Numeric columns sort numerically, right-align, and appear in the range filter. */
  numeric?: boolean
  /** Categorical columns with 2..40 distinct non-empty values get a dropdown filter. */
  filterable?: boolean
  /** Numeric columns flagged summary appear in the live summary strip (up to 3). */
  summary?: boolean
  /** Optional formatter for summary chips (median / min–max). */
  formatSummary?: (v: number) => string
}

export interface TableRow {
  id: string
  /** Display strings shown in the table (one per column). */
  cells: string[]
  /** Raw typed values used for sorting, numeric filtering, summary stats, and CSV export. */
  raw: Cell[]
  /** Optional CSV-only overrides (e.g. ISO YYYY-MM for months). Falls back to raw[k] when undefined. */
  csv?: (Cell | undefined)[]
}

export interface TableSort {
  col: number
  down: boolean
}

export interface TableRangeFilter {
  col: number
  min: string
  max: string
}

export interface TableFilterState {
  text: string
  categories: Record<number, string>
  range: TableRangeFilter | null
  sort: TableSort | null
}

export interface TableSpec {
  title: string
  subtitle?: string
  filename: string
  source?: string
  revision?: string | null
  note?: string
  columns: TableColumn[]
  rows: TableRow[]
  defaultSort?: TableSort | null
}

export interface ColumnSummary {
  col: number
  key: string
  label: string
  count: number
  median: number
  min: number
  max: number
  format: (v: number) => string
}

/** Converts an integer month (year * 12 + zeroBasedMonth) to ISO YYYY-MM for spreadsheets. */
export function isoMonth(m: number): string {
  const year = Math.floor(m / 12)
  const mon = (m % 12) + 1
  return `${year}-${String(mon).padStart(2, '0')}`
}

/** Safe lowercase hyphenated filename stem (without .csv extension). */
export function slugifyFilename(name: string): string {
  const stem = name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\.csv$/i, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80)
    .replace(/-+$/g, '')
  return stem || 'table'
}

/** Parses a numeric range bound string, ignoring $, commas, %, and whitespace. Empty -> null; invalid -> NaN. */
export function parseNumericInput(raw: string): number | null {
  const trimmed = raw.trim()
  if (!trimmed) return null
  const cleaned = trimmed.replace(/[$,%\s]/g, '').replaceAll('−', '-')
  if (!cleaned || cleaned === '-' || cleaned === '.' || cleaned === '+') return Number.NaN
  const n = Number(cleaned)
  return Number.isFinite(n) ? n : Number.NaN
}

function categoryValue(row: TableRow, colIdx: number): string {
  const raw = row.raw[colIdx]
  if (raw == null || raw === '') return ''
  const shown = row.cells[colIdx]?.trim()
  if (shown && shown !== '–') return shown
  return String(raw).trim()
}

/**
 * Natural-sorted unique non-empty values for a categorical filterable column.
 * Returns options cleanly only when count is within [min, max] (default 2..40).
 */
export function distinctColumnValues(
  spec: TableSpec,
  colIdx: number,
  { min = MIN_CATEGORY_OPTIONS, max = MAX_CATEGORY_OPTIONS } = {},
): string[] {
  if (colIdx < 0 || colIdx >= spec.columns.length) return []
  const seen = new Set<string>()
  for (const row of spec.rows) {
    const val = categoryValue(row, colIdx)
    if (val) seen.add(val)
  }
  if (seen.size < min || seen.size > max) return []
  return [...seen].sort(collator.compare)
}

function isMissing(v: Cell): boolean {
  return v == null || v === '' || (typeof v === 'number' && !Number.isFinite(v))
}

export function sameSort(a: TableSort | null | undefined, b: TableSort | null | undefined): boolean {
  if (!a && !b) return true
  if (!a || !b) return false
  return a.col === b.col && a.down === b.down
}

/**
 * Applies multi-word text search (across display, raw, and CSV values), exact per-column
 * category filters, optional numeric min/max range filter, and typed sorting (missing last).
 */
export function filterAndSortRows(spec: TableSpec, state: TableFilterState): TableRow[] {
  let out = spec.rows

  const words = state.text.toLowerCase().trim().split(/\s+/).filter(Boolean)
  if (words.length) {
    out = out.filter((row) => {
      const parts: string[] = [...row.cells]
      const width = Math.max(row.raw.length, row.csv?.length ?? 0)
      for (let k = 0; k < width; k++) {
        const csvVal = row.csv?.[k]
        if (csvVal !== undefined) {
          if (csvVal != null) parts.push(String(csvVal))
        } else if (row.raw[k] != null) {
          parts.push(String(row.raw[k]))
        }
      }
      const hay = parts.join(' ').toLowerCase()
      return words.every((w) => hay.includes(w))
    })
  }

  const catEntries = Object.entries(state.categories).filter(([, v]) => v !== '')
  if (catEntries.length) {
    out = out.filter((row) =>
      catEntries.every(([colStr, wanted]) => categoryValue(row, Number(colStr)) === wanted),
    )
  }

  if (state.range) {
    const { col } = state.range
    const min = parseNumericInput(state.range.min)
    const max = parseNumericInput(state.range.max)
    const hasMin = min != null && !Number.isNaN(min)
    const hasMax = max != null && !Number.isNaN(max)
    if (hasMin && hasMax && min > max) return []
    if (hasMin || hasMax) {
      out = out.filter((row) => {
        const v = row.raw[col]
        if (typeof v !== 'number' || !Number.isFinite(v)) return false
        if (hasMin && v < min) return false
        if (hasMax && v > max) return false
        return true
      })
    }
  }

  if (state.sort != null && state.sort.col >= 0 && state.sort.col < spec.columns.length) {
    const k = state.sort.col
    const sign = state.sort.down ? -1 : 1
    out = [...out].sort((a, b) => {
      const x = a.raw[k] ?? null
      const y = b.raw[k] ?? null
      const xm = isMissing(x)
      const ym = isMissing(y)
      if (xm || ym) return Number(xm) - Number(ym)
      if (typeof x === 'number' && typeof y === 'number') return sign * (x - y)
      return sign * collator.compare(String(x), String(y))
    })
  }

  return out
}

const defaultNumberFormat = (v: number): string => {
  if (Number.isInteger(v)) return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return Number(v.toFixed(2)).toLocaleString('en-US', { maximumFractionDigits: 2 })
}

/** Computes exact count, median, min, and max for up to 3 numeric columns flagged summary: true. */
export function summarizeNumericColumns(spec: TableSpec, rows: TableRow[]): ColumnSummary[] {
  const out: ColumnSummary[] = []
  for (let colIdx = 0; colIdx < spec.columns.length && out.length < MAX_SUMMARY_COLUMNS; colIdx++) {
    const col = spec.columns[colIdx]
    if (!col.numeric || !col.summary) continue
    const vals: number[] = []
    for (const row of rows) {
      const v = row.raw[colIdx]
      if (typeof v === 'number' && Number.isFinite(v)) vals.push(v)
    }
    if (!vals.length) continue
    vals.sort((a, b) => a - b)
    const mid = vals.length >> 1
    const med = vals.length % 2 === 1 ? vals[mid] : (vals[mid - 1] + vals[mid]) / 2
    out.push({
      col: colIdx,
      key: col.key,
      label: col.label,
      count: vals.length,
      median: med,
      min: vals[0],
      max: vals[vals.length - 1],
      format: col.formatSummary ?? defaultNumberFormat,
    })
  }
  return out
}

/** Human-readable description of active search, categorical, range, and non-default sort state. */
export function describeActiveFilters(spec: TableSpec, state: TableFilterState): string {
  const parts: string[] = []
  const text = state.text.trim()
  if (text) parts.push(`Search: "${text}"`)

  const catKeys = Object.keys(state.categories)
    .map(Number)
    .filter((k) => Number.isInteger(k) && state.categories[k])
    .sort((a, b) => a - b)
  for (const k of catKeys) {
    const label = spec.columns[k]?.label ?? `Column ${k + 1}`
    parts.push(`${label}: ${state.categories[k]}`)
  }

  if (state.range) {
    const minVal = parseNumericInput(state.range.min)
    const maxVal = parseNumericInput(state.range.max)
    const hasMin = minVal != null && !Number.isNaN(minVal)
    const hasMax = maxVal != null && !Number.isNaN(maxVal)
    if (hasMin || hasMax) {
      const label = spec.columns[state.range.col]?.label ?? 'Value'
      const minText = state.range.min.trim()
      const maxText = state.range.max.trim()
      if (hasMin && hasMax) parts.push(`${label}: ${minText}–${maxText}`)
      else if (hasMin) parts.push(`${label} >= ${minText}`)
      else parts.push(`${label} <= ${maxText}`)
    }
  }

  if (state.sort && !sameSort(state.sort, spec.defaultSort ?? null)) {
    const label = spec.columns[state.sort.col]?.label ?? `Column ${state.sort.col + 1}`
    parts.push(`Sort: ${label} (${state.sort.down ? 'desc' : 'asc'})`)
  }

  return parts.join('; ')
}

/** Serializes provenance metadata, headers, and raw/CSV-overridden rows with OWASP formula escaping. */
export function tableToCsv(spec: TableSpec, rows: TableRow[], filterSummary?: string): string {
  const about: Cell[][] = [['Table', spec.title]]
  if (spec.subtitle) about.push(['Context', spec.subtitle])
  if (spec.source) about.push(['Source', spec.source])
  if (spec.revision) about.push(['Revision', spec.revision])
  about.push(['Filters', filterSummary?.trim() || 'None'])
  about.push(['Rows', `${rows.length} of ${spec.rows.length}`])
  if (spec.note) about.push(['Note', spec.note])

  const head: Cell[] = spec.columns.map((c) => c.label)
  const body: Cell[][] = rows.map((row) =>
    spec.columns.map((_, k) => {
      const override = row.csv?.[k]
      if (override !== undefined) return override
      return row.raw[k] ?? null
    }),
  )
  return [...about, [], head, ...body].map((r) => r.map(csvCell).join(',')).join('\r\n')
}

/** Triggers a UTF-8 BOM CSV download and returns the final .csv filename. */
export function downloadTableCsv(spec: TableSpec, rows: TableRow[], filterSummary?: string): string {
  const filename = `${slugifyFilename(spec.filename || spec.title)}.csv`
  const csv = tableToCsv(spec, rows, filterSummary)
  const url = URL.createObjectURL(new Blob(['\ufeff', csv], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
  return filename
}
