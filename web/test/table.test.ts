import { describe, expect, it, vi } from 'vitest'
import { csvCell } from '../src/core/csv'
import {
  describeActiveFilters,
  distinctColumnValues,
  downloadTableCsv,
  filterAndSortRows,
  isoMonth,
  parseNumericInput,
  slugifyFilename,
  summarizeNumericColumns,
  tableToCsv,
  type TableFilterState,
  type TableSpec,
} from '../src/core/table'

const emptyFilter = (overrides: Partial<TableFilterState> = {}): TableFilterState => ({
  text: '',
  categories: {},
  range: null,
  sort: null,
  ...overrides,
})

function makeRentalsSpec(): TableSpec {
  return {
    title: 'Rentals',
    subtitle: 'Marina Bay Suites · Condo, D01',
    filename: 'Marina Bay Suites — Rentals',
    source: 'URA Private Residential Rentals',
    revision: 'rev-test-001',
    note: 'Open-ended rental bands leave PSF blank.',
    defaultSort: { col: 0, down: true },
    columns: [
      { key: 'month', label: 'Month' },
      { key: 'unit', label: 'Unit', filterable: true },
      { key: 'size', label: 'Size (sqft)', numeric: true, summary: true, formatSummary: (v) => `${v} sqft` },
      { key: 'size_basis', label: 'Size basis', filterable: true },
      { key: 'rent', label: 'Rent', numeric: true, summary: true, formatSummary: (v) => `$${v}` },
      { key: 'psf', label: 'PSF', numeric: true, summary: true, formatSummary: (v) => `$${v.toFixed(2)}` },
    ],
    rows: [
      {
        id: 'r1',
        cells: ['Apr 2026', '3-bedroom', 'about 1,600', 'midpoint estimate', '$9,500', '$5.94'],
        raw: [24315, '3-bedroom', 1600, 'midpoint estimate', 9500, 5.94],
        csv: [isoMonth(24315)],
      },
      {
        id: 'r2',
        cells: ['Nov 2026', '4-bedroom', 'over 3,229', 'open-ended lower bound', '$18,000', '–'],
        raw: [24322, '4-bedroom', 3229, 'open-ended lower bound', 18000, null],
        csv: [isoMonth(24322)],
      },
      {
        id: 'r3',
        cells: ['Jan 2025', '3-bedroom', 'about 1,600', 'midpoint estimate', '$10,500', '$6.56'],
        raw: [24300, '3-bedroom', 1600, 'midpoint estimate', 10500, 6.56],
        csv: [isoMonth(24300)],
      },
      {
        id: 'r4',
        cells: ['Aug 2026', '2-bedroom', 'about 1,100', 'midpoint estimate', '$6,800', '$6.18'],
        raw: [24319, '2-bedroom', 1100, 'midpoint estimate', 6800, 6.18],
        csv: [isoMonth(24319)],
      },
      {
        id: 'r5',
        cells: ['Dec 2026', '–', '–', '–', '$7,200', '–'],
        raw: [24323, null, null, null, 7200, null],
        csv: [isoMonth(24323)],
      },
    ],
  }
}

describe('table helpers: filename, month & numeric parsing', () => {
  it('slugifies filenames safely and falls back when empty', () => {
    expect(slugifyFilename('Marina Bay Suites — Rentals (2026)')).toBe('marina-bay-suites-rentals-2026')
    expect(slugifyFilename('Café & Résidences.csv')).toBe('cafe-residences')
    expect(slugifyFilename('   ---   ')).toBe('table')
    expect(slugifyFilename('a'.repeat(120)).length).toBeLessThanOrEqual(80)
  })

  it('formats integer months as ISO YYYY-MM', () => {
    expect(isoMonth(24312)).toBe('2026-01')
    expect(isoMonth(24315)).toBe('2026-04')
    expect(isoMonth(24322)).toBe('2026-11')
    expect(isoMonth(24323)).toBe('2026-12')
  })

  it('parses numeric filter inputs cleanly ignoring currency symbols and commas', () => {
    expect(parseNumericInput('')).toBeNull()
    expect(parseNumericInput('   ')).toBeNull()
    expect(parseNumericInput('$9,500')).toBe(9500)
    expect(parseNumericInput(' 10,500.50 ')).toBe(10500.5)
    expect(parseNumericInput('−4.2%')).toBe(-4.2)
    expect(Number.isNaN(parseNumericInput('abc'))).toBe(true)
    expect(Number.isNaN(parseNumericInput('-'))).toBe(true)
  })
})

describe('table helpers: distinctColumnValues', () => {
  it('returns natural-sorted non-empty values when 2..40 distinct values exist', () => {
    const spec = makeRentalsSpec()
    expect(distinctColumnValues(spec, 1)).toEqual(['2-bedroom', '3-bedroom', '4-bedroom'])
    expect(distinctColumnValues(spec, 99)).toEqual([])
  })

  it('returns [] when fewer than 2 or more than 40 distinct values exist, and includes boundaries 2 and 40', () => {
    const make = (n: number): TableSpec => ({
      title: 'T',
      filename: 't',
      columns: [{ key: 'c', label: 'C', filterable: true }],
      rows: Array.from({ length: n }, (_, k) => ({ id: `${k}`, cells: [`Item ${k + 1}`], raw: [`Item ${k + 1}`] })),
    })
    expect(distinctColumnValues(make(1), 0)).toEqual([])
    expect(distinctColumnValues(make(2), 0)).toEqual(['Item 1', 'Item 2'])
    const at40 = distinctColumnValues(make(40), 0)
    expect(at40).toHaveLength(40)
    expect(at40.slice(0, 3)).toEqual(['Item 1', 'Item 2', 'Item 3'])
    expect(at40[9]).toBe('Item 10')
    expect(distinctColumnValues(make(41), 0)).toEqual([])
  })
})

describe('table helpers: filterAndSortRows', () => {
  it('sorts chronologically by raw month integer and numerically by raw Rent (not string)', () => {
    const spec = makeRentalsSpec()
    const newestFirst = filterAndSortRows(spec, emptyFilter({ sort: { col: 0, down: true } }))
    expect(newestFirst.map((r) => r.id)).toEqual(['r5', 'r2', 'r4', 'r1', 'r3'])

    const oldestFirst = filterAndSortRows(spec, emptyFilter({ sort: { col: 0, down: false } }))
    expect(oldestFirst.map((r) => r.id)).toEqual(['r3', 'r1', 'r4', 'r2', 'r5'])

    // Numeric sort: $18,000 > $10,500 > $9,500 > $7,200 > $6,800 (string sort would wrongly put $9,500 > $10,500)
    const rentDesc = filterAndSortRows(spec, emptyFilter({ sort: { col: 4, down: true } }))
    expect(rentDesc.map((r) => r.raw[4])).toEqual([18000, 10500, 9500, 7200, 6800])
  })

  it('always places null and empty values last in both ascending and descending sort', () => {
    const spec = makeRentalsSpec()
    // PSF (col 5): r2 and r5 are null
    const psfAsc = filterAndSortRows(spec, emptyFilter({ sort: { col: 5, down: false } }))
    expect(psfAsc.map((r) => r.raw[5])).toEqual([5.94, 6.18, 6.56, null, null])

    const psfDesc = filterAndSortRows(spec, emptyFilter({ sort: { col: 5, down: true } }))
    expect(psfDesc.map((r) => r.raw[5])).toEqual([6.56, 6.18, 5.94, null, null])

    // Unit (col 1 string): r5 is null
    const unitAsc = filterAndSortRows(spec, emptyFilter({ sort: { col: 1, down: false } }))
    expect(unitAsc.at(-1)!.id).toBe('r5')
    const unitDesc = filterAndSortRows(spec, emptyFilter({ sort: { col: 1, down: true } }))
    expect(unitDesc.at(-1)!.id).toBe('r5')
  })

  it('supports multi-word search across display, raw, and CSV values without leaking internal raw month codes', () => {
    const spec = makeRentalsSpec()
    expect(filterAndSortRows(spec, emptyFilter({ text: '3-bedroom 2025' })).map((r) => r.id)).toEqual(['r3'])
    // Matches ISO YYYY-MM in csv override
    expect(filterAndSortRows(spec, emptyFilter({ text: '2026-11' })).map((r) => r.id)).toEqual(['r2'])
    // Does NOT match hidden internal month integer (e.g. 24315 / 24322) when csv override exists
    expect(filterAndSortRows(spec, emptyFilter({ text: '243' }))).toEqual([])
    // Still matches raw unformatted number on columns without csv overrides
    expect(filterAndSortRows(spec, emptyFilter({ text: '10500' })).map((r) => r.id)).toEqual(['r3'])
  })

  it('applies exact categorical filters, numeric range filters, and combined filters cleanly', () => {
    const spec = makeRentalsSpec()
    const threeBed = filterAndSortRows(spec, emptyFilter({ categories: { 1: '3-bedroom' } }))
    expect(threeBed.map((r) => r.id)).toEqual(['r1', 'r3'])

    const rentRange = filterAndSortRows(spec, emptyFilter({
      range: { col: 4, min: '$7,000', max: '11,000' },
      sort: { col: 4, down: false },
    }))
    expect(rentRange.map((r) => r.id)).toEqual(['r5', 'r1', 'r3'])

    // Open-ended null PSF rows excluded when filtering on PSF range
    const psfMin = filterAndSortRows(spec, emptyFilter({ range: { col: 5, min: '6', max: '' } }))
    expect(psfMin.map((r) => r.id)).toEqual(['r3', 'r4'])

    // min > max gracefully yields 0 rows
    expect(filterAndSortRows(spec, emptyFilter({ range: { col: 4, min: '12000', max: '9000' } }))).toEqual([])

    // Combined search + category + range + sort
    const combined = filterAndSortRows(spec, {
      text: 'midpoint',
      categories: { 1: '3-bedroom' },
      range: { col: 4, min: '10000', max: '' },
      sort: { col: 0, down: true },
    })
    expect(combined.map((r) => r.id)).toEqual(['r3'])
  })
})

describe('table helpers: summarizeNumericColumns & describeActiveFilters', () => {
  it('computes exact median (odd & even), min, max, ignores nulls, and caps at 3 columns', () => {
    const spec = makeRentalsSpec()
    // All 5 rows: Size has 4 non-null [1100, 1600, 1600, 3229] (even -> median 1600),
    // Rent has 5 non-null [6800, 7200, 9500, 10500, 18000] (odd -> median 9500),
    // PSF has 3 non-null [5.94, 6.18, 6.56] (odd -> median 6.18).
    const all = summarizeNumericColumns(spec, spec.rows)
    expect(all.map((s) => ({ key: s.key, count: s.count, median: s.median, min: s.min, max: s.max }))).toEqual([
      { key: 'size', count: 4, median: 1600, min: 1100, max: 3229 },
      { key: 'rent', count: 5, median: 9500, min: 6800, max: 18000 },
      { key: 'psf', count: 3, median: 6.18, min: 5.94, max: 6.56 },
    ])

    // Even count with distinct middle values: r1 (9500, 5.94) and r4 (6800, 6.18) -> median Rent = 8150, PSF = 6.06
    const pair = summarizeNumericColumns(spec, [spec.rows[0], spec.rows[3]])
    expect(pair.find((s) => s.key === 'rent')?.median).toBe(8150)
    expect(pair.find((s) => s.key === 'psf')?.median).toBeCloseTo(6.06, 6)

    // Only null PSF rows -> PSF chip omitted cleanly
    const nullOnly = summarizeNumericColumns(spec, [spec.rows[1], spec.rows[4]])
    expect(nullOnly.map((s) => s.key)).toEqual(['size', 'rent'])

    // 4 summary-flagged columns -> capped at 3
    const fourCol: TableSpec = {
      title: 'Four',
      filename: 'four',
      columns: [1, 2, 3, 4].map((n) => ({ key: `c${n}`, label: `C${n}`, numeric: true, summary: true })),
      rows: [{ id: '1', cells: ['1', '2', '3', '4'], raw: [1, 2, 3, 4] }],
    }
    expect(summarizeNumericColumns(fourCol, fourCol.rows)).toHaveLength(3)
  })

  it('describes active filters concisely, omits invalid numeric bounds, and returns empty string at default state', () => {
    const spec = makeRentalsSpec()
    expect(describeActiveFilters(spec, emptyFilter({ sort: { col: 0, down: true } }))).toBe('')
    expect(
      describeActiveFilters(spec, {
        text: 'midpoint',
        categories: { 1: '3-bedroom' },
        range: { col: 4, min: '8000', max: '12000' },
        sort: { col: 4, down: true },
      }),
    ).toBe('Search: "midpoint"; Unit: 3-bedroom; Rent: 8000–12000; Sort: Rent (desc)')
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: '8000', max: '' }, sort: spec.defaultSort }))).toBe('Rent >= 8000')
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: '', max: '12000' }, sort: spec.defaultSort }))).toBe('Rent <= 12000')
    // Invalid numeric range inputs must never be written into CSV provenance
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: 'abc', max: '' }, sort: spec.defaultSort }))).toBe('')
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: 'abc', max: 'xyz' }, sort: spec.defaultSort }))).toBe('')
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: '650000', max: 'abc' }, sort: spec.defaultSort }))).toBe('Rent >= 650000')
    expect(describeActiveFilters(spec, emptyFilter({ range: { col: 4, min: 'abc', max: '10000' }, sort: spec.defaultSort }))).toBe('Rent <= 10000')
  })
})

describe('table helpers: CSV serialization, OWASP formula escaping & download', () => {
  it('escapes formula-injection triggers and RFC 4180 special characters in csvCell', () => {
    expect(csvCell('=SUM(A1:A2)')).toBe("'=SUM(A1:A2)")
    expect(csvCell('+CMD|1')).toBe("'+CMD|1")
    expect(csvCell('-2+3')).toBe("'-2+3")
    expect(csvCell('@HYPERLINK("x")')).toBe(`"'@HYPERLINK(""x"")"`)
    expect(csvCell('   =1+1')).toBe("'   =1+1")
    expect(csvCell('\t=1+1')).toBe("'\t=1+1")
    expect(csvCell('\r=1+1')).toBe(`"'\r=1+1"`)
    expect(csvCell('\n=1+1')).toBe(`"'\n=1+1"`)
    // Real numeric values (including negatives & zero) remain unprefixed numbers for formulas
    expect(csvCell(-5)).toBe('-5')
    expect(csvCell(0)).toBe('0')
    expect(csvCell(null)).toBe('')
    expect(csvCell('Hello, "world"\nline2')).toBe('"Hello, ""world""\nline2"')
  })

  it('writes provenance headers, ISO month csv overrides, raw numbers, and blank nulls with CRLF', () => {
    const spec = makeRentalsSpec()
    // Add a formula-injection payload in a unit cell to confirm end-to-end escaping
    const malicious: TableSpec = {
      ...spec,
      rows: [
        spec.rows[0],
        spec.rows[1],
        {
          id: 'r-evil',
          cells: ['May 2026', '=1+1', '1,000', 'exact', '$5,000', '$5.00'],
          raw: [24316, '=1+1', 1000, 'exact', 5000, 5],
          csv: [isoMonth(24316)],
        },
      ],
    }
    const csv = tableToCsv(malicious, malicious.rows, 'Unit: 3-bedroom')
    const lines = csv.split('\r\n')
    expect(lines[0]).toBe('Table,Rentals')
    expect(lines[1]).toBe('"Context","Marina Bay Suites · Condo, D01"'.replace('"Context",', 'Context,'))
    expect(lines[2]).toBe('Source,URA Private Residential Rentals')
    expect(lines[3]).toBe('Revision,rev-test-001')
    expect(lines[4]).toBe('Filters,Unit: 3-bedroom')
    expect(lines[5]).toBe('Rows,3 of 3')
    expect(lines[6]).toBe('Note,Open-ended rental bands leave PSF blank.')
    expect(lines[7]).toBe('')
    expect(lines[8]).toBe('Month,Unit,Size (sqft),Size basis,Rent,PSF')
    expect(lines[9]).toBe('2026-04,3-bedroom,1600,midpoint estimate,9500,5.94')
    // Open-ended row leaves PSF blank (empty cell after trailing comma)
    expect(lines[10]).toBe('2026-11,4-bedroom,3229,open-ended lower bound,18000,')
    // Formula payload is neutralized with leading apostrophe
    expect(lines[11]).toBe("2026-05,'=1+1,1000,exact,5000,5")
  })

  it('triggers a UTF-8 BOM Blob download with slugified filename and schedules URL revocation', async () => {
    vi.useFakeTimers()
    let capturedBlob: Blob | null = null
    const createObjUrl = vi.spyOn(URL, 'createObjectURL').mockImplementation((b) => {
      capturedBlob = b as Blob
      return 'blob:test-csv'
    })
    const revokeObjUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const clicked: { href?: string; download?: string; clicks: number } = { clicks: 0 }
    const origDoc = globalThis.document
    globalThis.document = {
      createElement: () => ({
        set href(v: string) { clicked.href = v },
        set download(v: string) { clicked.download = v },
        click() { clicked.clicks++ },
      }),
    } as unknown as Document

    try {
      const spec = makeRentalsSpec()
      const filename = downloadTableCsv(spec, spec.rows.slice(0, 2), 'Search: "bedroom"')
      expect(filename).toBe('marina-bay-suites-rentals.csv')
      expect(clicked).toEqual({ href: 'blob:test-csv', download: 'marina-bay-suites-rentals.csv', clicks: 1 })
      expect(capturedBlob).not.toBeNull()
      const bytes = new Uint8Array(await capturedBlob!.arrayBuffer())
      // UTF-8 BOM: EF BB BF
      expect([...bytes.slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
      const decoded = new TextDecoder().decode(bytes.slice(3))
      expect(decoded.startsWith('Table,Rentals\r\n')).toBe(true)
      expect(decoded).toContain('Rows,2 of 5')
      vi.advanceTimersByTime(10000)
      expect(revokeObjUrl).toHaveBeenCalledWith('blob:test-csv')
    } finally {
      globalThis.document = origDoc
      createObjUrl.mockRestore()
      revokeObjUrl.mockRestore()
      vi.useRealTimers()
    }
  })
})
