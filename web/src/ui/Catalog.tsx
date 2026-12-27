import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { isValidSgCoord } from '../core/address'
import { pick, toCsv, type Query } from '../core/csv'
import { count, dated, megabytes } from '../core/format'
import type { TableColumn, TableSpec } from '../core/table'
import type { Catalog as CatalogData, CatalogDataset, CatalogField } from '../core/types'
import { useOpenHome } from './Explore'
import { useApp, useShown } from './hooks'
import { TableActions, type TableExportContext } from './TableTools'
import './panels.css'

type Row = (string | number | null)[]
/** Search, order and position per revision + dataset, so going back returns to the same row. */
const memory = new Map<string, { query: Query; limit: number; top: number; all: boolean }>()
const PAGE = 100
const show = (v: string | number | null, f: CatalogField | undefined, cents: boolean) => {
  if (v == null || v === '') return '–'
  if (f?.key === 'lease_end' && typeof v === 'number') return v === 0 ? 'Freehold' : v >= 9999 ? '900+ yrs' : String(v)
  if (f?.type === 'date' && typeof v === 'string') return dated(v)
  if (typeof v === 'number') {
    if (f?.type === 'money') return `$${cents ? v.toFixed(2) : count(v)}`
    if (Number.isInteger(v)) return f?.type === 'number' && Math.abs(v) >= 10000 ? count(v) : String(v)
    return String(Number(v.toFixed(5)))
  }
  return v
}

export default function Catalog() {
  const app = useApp(), { state, revision, phase } = useShown()
  const [catalog, setCatalog] = useState<CatalogData | null>(null), [failed, setFailed] = useState(false), [turn, setTurn] = useState(0)
  useEffect(() => {
    if (!revision) return
    let live = true
    app.loader()!.catalog().then(
      (c) => { if (live) { setCatalog(c); setFailed(false); app.problem('catalog', null) } },
      () => { if (live) { setFailed(true); app.problem('catalog', 'The catalog could not be loaded.') } },
    )
    return () => { live = false; app.problem('catalog', null) }
  }, [app, revision, turn])
  const chosen = catalog?.datasets.find((d) => d.id === state.dataset)
  const retry = () => {
    setFailed(false)
    if (!revision) app.retry()
    else setTurn(turn + 1)
  }
  return (
    <main className="page catalog">
      <header>
        <button type="button" onClick={() => app.update({ page: 'map' }, 'push')}>Back to map</button>
        <h1>Data catalog</h1>
      </header>
      {(failed || (phase === 'failed' && !revision)) && <div className="empty" role="alert"><p>The catalog could not be loaded.</p><button type="button" onClick={retry}>Try again</button></div>}
      {!catalog && !failed && phase !== 'failed' && <p>Loading the catalog</p>}
      {catalog && (
        <div className="columns" data-open={chosen ? true : undefined}>
          <nav aria-label="Datasets">
            {catalog.groups.map((g) => (
              <section key={g.id}><h2>{g.label}</h2>
                <ul>{catalog.datasets.filter((d) => d.group === g.id).map((d) => (
                  <li key={d.id}><button type="button" aria-current={d.id === state.dataset || undefined} onClick={() => app.update({ dataset: d.id }, 'push')}>{d.label}<small>{count(d.row_count)}</small></button></li>
                ))}</ul>
              </section>
            ))}
          </nav>
          {chosen ? <Dataset key={`${revision ?? ''}:${chosen.id}`} d={chosen} revision={revision} /> : <p className="empty">{state.dataset ? 'That dataset is not in this release.' : `${catalog.datasets.length} datasets. Choose one to read its rows and definitions.`}</p>}
        </div>
      )}
    </main>
  )
}

function Dataset({ d, revision }: { d: CatalogDataset; revision: string | null }) {
  const app = useApp(), open = useOpenHome(), { index } = useShown()
  const memKey = `${revision ?? ''}:${d.id}`
  const saved = memory.get(memKey)
  const [query, setQuery] = useState<Query>(saved?.query ?? { text: '', sort: null, down: false })
  const [limit, setLimit] = useState(saved?.limit ?? PAGE)
  const [loaded, setLoaded] = useState<{ columns: string[]; rows: Row[]; pages: number } | null>(null)
  const [progress, setProgress] = useState<number | null>(null), [failed, setFailed] = useState(false), [turn, setTurn] = useState(0)
  const box = useRef<HTMLDivElement>(null), restore = useRef(saved?.top ?? 0), live = useRef(true)
  const size = d.pages.reduce((a, p) => a + p.bytes, 0)
  const complete = loaded != null && loaded.pages === d.pages.length

  useEffect(() => {
    live.current = true
    return () => { live.current = false; app.problem('catalog_page', null) }
  }, [app])
  useEffect(() => {
    const loader = app.loader()!
    const wanted = saved?.all ? d.pages : d.pages.slice(0, 1)
    Promise.all(wanted.map((p) => loader.page(p.path))).then(
      (pages) => {
        if (live.current) {
          setLoaded({ columns: pages[0]?.columns ?? [], rows: pages.flatMap((p) => p.rows), pages: pages.length })
          setFailed(false)
          app.problem('catalog_page', null)
        }
      },
      () => { if (live.current) { setFailed(true); app.problem('catalog_page', 'Some catalog rows could not be loaded.') } },
    )
    // The remembered state only matters when the dataset opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app, d, turn])
  const loadAll = async () => {
    const loader = app.loader()!
    setProgress(0)
    try {
      const rows: Row[] = []
      let columns: string[] = []
      for (const [k, p] of d.pages.entries()) {
        const page = await loader.page(p.path)
        if (!live.current) return null
        columns = page.columns
        for (const r of page.rows) rows.push(r)
        setProgress(k + 1)
      }
      const all = { columns, rows, pages: d.pages.length }
      setLoaded(all)
      setFailed(false)
      app.problem('catalog_page', null)
      setProgress(null)
      return all
    } catch {
      if (live.current) {
        setFailed(true)
        app.problem('catalog_page', 'Some catalog rows could not be loaded.')
        setProgress(null)
      }
    }
    return null
  }
  const rows = useMemo(() => (loaded ? pick(loaded.rows, query) : []), [loaded, query])
  const cents = useMemo(() => loaded?.columns.map((_, k) => loaded.rows.some((r) => typeof r[k] === 'number' && !Number.isInteger(r[k]))) ?? [], [loaded])
  const keep = () => memory.set(memKey, { query, limit, top: box.current?.scrollTop ?? 0, all: complete })
  useLayoutEffect(() => { if (loaded && restore.current && box.current) { box.current.scrollTop = restore.current; restore.current = 0 } }, [loaded])

  const at = (key: string) => loaded?.columns.indexOf(key) ?? -1
  const lat = at('lat'), lon = at('lon'), home = at('home')
  const homeIdx = (r: Row) => (home >= 0 && r[home] != null ? (index?.homes.id.indexOf(String(r[home])) ?? -1) : -1)
  const validCoords = (r: Row) => lat >= 0 && lon >= 0 && isValidSgCoord(r[lat], r[lon])
  const canShow = (r: Row) => {
    if (home >= 0 && r[home] != null) {
      const i = homeIdx(r)
      return i >= 0 && index!.homes.loc[i] !== 2
    }
    return validCoords(r)
  }
  const toMap = (r: Row) => {
    keep()
    const i = homeIdx(r)
    if (i >= 0) {
      if (index!.homes.loc[i] !== 2) open(i, true)
      return
    }
    if (validCoords(r)) {
      app.update({ page: 'map', home: null, view: { ...app.shown.get().state.view, lat: Number(r[lat]), lon: Number(r[lon]), zoom: 16 } }, 'push')
    }
  }
  const triggerCsvDownload = (columns: string[], outRows: Row[], filterText: string) => {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob(['\ufeff', toCsv(d, columns, outRows, filterText, revision)], { type: 'text/csv' }))
    a.download = `${d.id}.csv`
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 10000)
  }
  const save = async (): Promise<string | false> => {
    // An export holds every matching row, so the rest is fetched first.
    const all = complete ? loaded : await loadAll()
    if (!all) return false
    const outRows = complete ? rows : pick(all.rows, query)
    triggerCsvDownload(all.columns, outRows, query.text)
    return `Exported ${count(outRows.length)} ${outRows.length === 1 ? 'row' : 'rows'} (${d.id}.csv).`
  }
  const exportFromModal = async (ctx: TableExportContext): Promise<string | false> => {
    if (!complete && !ctx.filtered) return save()
    if (!loaded) return false
    const filterParts = [query.text.trim(), ctx.filterSummary]
    if (!complete) filterParts.push(`newest ${count(loaded.rows.length)} loaded rows only`)
    const outRows = ctx.rows.map((r) => r.raw)
    triggerCsvDownload(loaded.columns, outRows, filterParts.filter(Boolean).join('; '))
    return `Exported ${count(outRows.length)} ${outRows.length === 1 ? 'row' : 'rows'} (${d.id}.csv).`
  }
  const mapped = home >= 0 || (lat >= 0 && lon >= 0)
  const buildCatalogSpec = useCallback((): TableSpec => {
    const cols = loaded?.columns ?? []
    const fieldMap = new Map(d.fields.map((f) => [f.key, f]))
    const columns: TableColumn[] = cols.map((c, k) => {
      const f = fieldMap.get(c)
      const isNum = f
        ? (f.type === 'number' || f.type === 'money') && f.key !== 'lease_end'
        : rows.some((r) => typeof r[k] === 'number')
      const isSummary =
        isNum &&
        (f?.type === 'money' ||
          (f?.type === 'number' && !['lat', 'lon', 'year', 'postal_code'].includes(f.key)))
      return {
        key: c,
        label: f ? `${f.label}${f.unit ? ` (${f.unit})` : ''}` : c,
        numeric: isNum,
        filterable: !isNum && f?.type !== 'date',
        summary: isSummary,
        formatSummary: (v: number) => show(v, f, cents[k]),
      }
    })
    const subParts = [
      complete ? `${count(rows.length)} of ${count(d.row_count)} rows` : `Showing loaded ${count(rows.length)} of ${count(d.row_count)} rows`,
      d.date ? `Data to ${dated(d.date)}` : 'Date not published',
      query.text.trim() ? `matching "${query.text.trim()}"` : '',
    ].filter(Boolean)
    const partialNote = !complete
      ? `Only the newest ${count(loaded?.rows.length ?? 0)} of ${count(d.row_count)} rows are loaded in this table view; Export without modal filters downloads all ${count(d.row_count)} rows.`
      : ''
    return {
      title: d.label,
      subtitle: subParts.join(' · '),
      filename: d.id,
      source: d.sources.map((s) => `${s.label} ${s.url}`).join('; '),
      revision,
      note: [d.note, partialNote].filter(Boolean).join(' ') || undefined,
      columns,
      defaultSort: query.sort != null ? { col: query.sort, down: query.down } : null,
      rows: rows.map((r, j) => ({
        id: `${j}`,
        cells: cols.map((c, k) => show(r[k], fieldMap.get(c), cents[k])),
        raw: r,
      })),
    }
  }, [loaded, rows, d, cents, complete, query, revision])
  return (
    <article>
      <button type="button" className="to-list" onClick={() => app.update({ dataset: null }, 'push')}>All datasets</button>
      <h2>{d.label}</h2>
      <p>{d.description}</p>
      <p className="basis">{count(d.row_count)} rows. {d.date ? `Data to ${dated(d.date)}.` : 'Date not published.'} {d.sources.map((s, k) => <span key={s.url}>{k ? ', ' : 'Source: '}<a href={s.url} target="_blank" rel="noreferrer">{s.label}</a></span>)}</p>
      {d.note && <p className="warn">{d.note}</p>}
      <details><summary>What each field means</summary><dl className="defs">{d.fields.map((f) => <div key={f.key}><dt>{f.label}{f.unit && <small> {f.unit}</small>}</dt><dd>{f.derived && <b>Calculated. </b>}{f.def}</dd></div>)}</dl></details>
      {failed && <p className="warn" role="alert">Some rows could not be loaded. <button type="button" className="link" onClick={() => { setFailed(false); setTurn(turn + 1) }}>Try again</button></p>}
      {!loaded && !failed && <div className="ghost tall" />}
      {loaded && <>
        {!complete && <div className="notice">
          <p>These are the newest {count(loaded.rows.length)} rows. Searching, sorting or exporting all {count(d.row_count)} needs a {megabytes(size)} download.</p>
          <button type="button" disabled={progress != null} onClick={() => void loadAll()}>{progress == null ? `Download all, ${megabytes(size)}` : `Downloading ${progress} of ${d.pages.length}`}</button>
        </div>}
        <div className="row">
          <input type="text" aria-label={`Search ${d.label}`} placeholder={complete ? 'Search rows' : `Search the newest ${count(loaded.rows.length)}`} value={query.text} onChange={(e) => { setQuery({ ...query, text: e.target.value }); setLimit(PAGE) }} />
          <button type="button" disabled={progress != null} onClick={() => void save()}>{complete ? `Export ${count(rows.length)} rows` : `Export all${query.text.trim() ? ' matching' : ''} rows, ${megabytes(size)} download`}</button>
          <TableActions
            hideInlineExport
            title={d.label}
            buildSpec={buildCatalogSpec}
            onExport={exportFromModal}
            exportDisabled={progress != null}
            modalExportLabel={
              complete
                ? undefined
                : (ctx) =>
                    ctx.filtered
                      ? `Export ${count(ctx.rows.length)} filtered loaded ${ctx.rows.length === 1 ? 'row' : 'rows'}`
                      : `Export all${query.text.trim() ? ' matching' : ''} rows (${megabytes(size)})`
            }
          />
        </div>
        <div className="scroll" ref={box} tabIndex={0} role="region" aria-label={`${d.label} rows`}>
          <table>
            <thead><tr>{loaded.columns.map((c, k) => {
              const f = d.fields.find((x) => x.key === c)
              return (
                <th key={c} scope="col" aria-sort={query.sort === k ? (query.down ? 'descending' : 'ascending') : undefined}>
                  <button type="button" onClick={() => setQuery({ ...query, sort: k, down: query.sort === k && !query.down })}>
                    {f?.label ?? c}{f?.unit && <small> ({f.unit})</small>}{query.sort === k && <span aria-hidden="true">{query.down ? ' ↓' : ' ↑'}</span>}
                  </button>
                </th>
              )
            })}{mapped && <th scope="col">Map</th>}</tr></thead>
            <tbody>{rows.slice(0, limit).map((r, j) => <tr key={j}>{r.map((v, k) => <td key={k}>{show(v, d.fields.find((x) => x.key === loaded.columns[k]), cents[k])}</td>)}{mapped && <td>{canShow(r) && <button type="button" className="link" onClick={() => toMap(r)}>Show on map</button>}</td>}</tr>)}</tbody>
          </table>
          {!rows.length && <p className="empty">No rows match.</p>}
        </div>
        {rows.length > limit && <button type="button" onClick={() => setLimit(limit + PAGE)}>Show {PAGE} more</button>}
      </>}
    </article>
  )
}
