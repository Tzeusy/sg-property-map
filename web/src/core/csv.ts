import type { CatalogDataset } from './types'

export type Cell = string | number | null
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' })
/** Text starting with these (even after leading whitespace) can run as a formula in a spreadsheet. */
export const csvCell = (v: Cell): string => {
  if (v == null) return ''
  const s = typeof v === 'string' && (/^\s*[=+\-@]/.test(v) || /^[\t\r\n]/.test(v)) ? `'${v}` : String(v)
  return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s
}
export function toCsv(d: CatalogDataset, columns: string[], rows: Cell[][], text = '', revision?: string | null): string {
  const head = columns.map((c) => { const f = d.fields.find((x) => x.key === c); return f ? `${f.label}${f.unit ? ` (${f.unit})` : ''}` : c })
  const about: Cell[][] = [
    ['Dataset', d.label],
    ['Source', d.sources.map((s) => `${s.label} ${s.url}`).join('; ')],
    ['Data date', d.date ?? 'unknown'],
  ]
  if (revision) about.push(['Revision', revision])
  if (d.note) about.push(['Note', d.note])
  about.push(['Rows', `${rows.length} of ${d.row_count}${text.trim() ? `, matching: ${text.trim()}` : ''}`])
  return [...about, [], head, ...rows].map((r) => r.map(csvCell).join(',')).join('\r\n')
}
export interface Query { text: string; sort: number | null; down: boolean }
export function pick(rows: Cell[][], q: Query): Cell[][] {
  const words = q.text.toLowerCase().split(/\s+/).filter(Boolean)
  let out = words.length ? rows.filter((r) => { const t = r.join(' ').toLowerCase(); return words.every((w) => t.includes(w)) }) : rows
  if (q.sort != null) {
    const k = q.sort, sign = q.down ? -1 : 1
    // Missing values stay last in either direction.
    out = [...out].sort((a, b) => {
      const x = a[k], y = b[k]
      if (x == null || y == null) return Number(x == null) - Number(y == null)
      return sign * (typeof x === 'number' && typeof y === 'number' ? x - y : collator.compare(String(x), String(y)))
    })
  }
  return out
}
