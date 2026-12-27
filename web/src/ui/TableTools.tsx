import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { count } from '../core/format'
import {
  describeActiveFilters,
  distinctColumnValues,
  downloadTableCsv,
  filterAndSortRows,
  parseNumericInput,
  sameSort,
  summarizeNumericColumns,
  type TableFilterState,
  type TableRow,
  type TableSort,
  type TableSpec,
} from '../core/table'
import './panels.css'

const PAGE_SIZE = 200

function PopOutIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" focusable="false">
      <path d="M9.5 2.5h4v4M13.5 2.5L8 8M6.5 3.5H3.5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function ExportIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 16 16" fill="none" aria-hidden="true" focusable="false">
      <path d="M8 2.5v7.5m0 0l-2.75-2.75M8 10l2.75-2.75M2.5 11.5v1a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1v-1" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export interface TableExportContext {
  rows: TableRow[]
  filterSummary: string
  filtered: boolean
}

export type TableExportHandler = (ctx: TableExportContext) => string | boolean | void | Promise<string | boolean | void>

export interface TableActionsProps {
  /** Concrete table specification. Alternatively pass `title` + `buildSpec` for lazy construction. */
  spec?: TableSpec
  /** Title used for accessible button names when `buildSpec` is passed instead of `spec`. */
  title?: string
  /** Optional lazy builder invoked only while the modal is open or when Export is clicked. */
  buildSpec?: () => TableSpec
  /** Optional custom export handler (e.g., Catalog CSV download). Return `false` on failure. */
  onExport?: TableExportHandler
  /** Hide the inline Export button when the surrounding toolbar already provides one. */
  hideInlineExport?: boolean
  /** Disable export controls while an external download is in progress. */
  exportDisabled?: boolean
  /** Optional label (or dynamic builder) for the modal Export button. */
  modalExportLabel?: string | ((ctx: TableExportContext) => string)
}

export function TableActions({
  spec,
  title,
  buildSpec,
  onExport,
  hideInlineExport = false,
  exportDisabled = false,
  modalExportLabel,
}: TableActionsProps) {
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState<{ text: string; warn?: boolean } | null>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      clearTimeout(timerRef.current)
    }
  }, [])

  const label = spec?.title ?? title ?? 'table'
  const activeSpec = useMemo<TableSpec | null>(() => {
    if (!open) return null
    return spec ?? (buildSpec ? buildSpec() : null)
  }, [open, spec, buildSpec])

  const flashStatus = (text: string, warn = false) => {
    if (!mountedRef.current) return
    setStatus({ text, warn })
    clearTimeout(timerRef.current)
    timerRef.current = setTimeout(() => { if (mountedRef.current) setStatus(null) }, 4000)
  }

  const handleOpen = () => {
    setOpen(true)
  }

  const handleClose = () => {
    setOpen(false)
  }

  const restoreFocus = () => {
    triggerRef.current?.focus({ preventScroll: true })
  }

  const handleInlineExport = async () => {
    const target = spec ?? buildSpec?.()
    if (!target) return
    if (onExport) {
      try {
        const result = await onExport({ rows: target.rows, filterSummary: '', filtered: false })
        if (result === false) flashStatus('Export failed', true)
        else flashStatus(typeof result === 'string' && result ? result : `Exported ${count(target.rows.length)} ${target.rows.length === 1 ? 'row' : 'rows'}`)
      } catch {
        flashStatus('Export failed', true)
      }
      return
    }
    downloadTableCsv(target, target.rows)
    flashStatus(`Exported ${count(target.rows.length)} ${target.rows.length === 1 ? 'row' : 'rows'}`)
  }

  return (
    <div className="table-actions">
      <button
        ref={triggerRef}
        type="button"
        className="table-btn"
        aria-label={`Pop out ${label}`}
        aria-haspopup="dialog"
        onClick={handleOpen}
      >
        <PopOutIcon />
        <span>Pop out</span>
      </button>
      {!hideInlineExport && (
        <button
          type="button"
          className="table-btn"
          aria-label={`Export ${label} as CSV`}
          disabled={exportDisabled}
          onClick={() => void handleInlineExport()}
        >
          <ExportIcon />
          <span>Export</span>
        </button>
      )}
      {status && (
        <span className={status.warn ? 'table-status warn' : 'table-status'} role="status" aria-live="polite">
          {status.text}
        </span>
      )}
      {open && activeSpec && (
        <TableModal
          spec={activeSpec}
          onClose={handleClose}
          restoreFocus={restoreFocus}
          onExport={onExport}
          exportDisabled={exportDisabled}
          modalExportLabel={modalExportLabel}
        />
      )}
    </div>
  )
}

interface TableModalProps {
  spec: TableSpec
  onClose: () => void
  restoreFocus: () => void
  onExport?: TableExportHandler
  exportDisabled?: boolean
  modalExportLabel?: string | ((ctx: TableExportContext) => string)
}

export function TableModal({
  spec,
  onClose,
  restoreFocus,
  onExport,
  exportDisabled = false,
  modalExportLabel,
}: TableModalProps) {
  const titleId = useId()
  const dialogRef = useRef<HTMLDialogElement>(null)
  const searchRef = useRef<HTMLInputElement>(null)
  const backdropDownRef = useRef(false)
  const closedRef = useRef(false)
  const mountedRef = useRef(true)
  const statusTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  const numericCols = useMemo(
    () => spec.columns.map((col, idx) => ({ col, idx })).filter((x) => x.col.numeric),
    [spec.columns],
  )
  const categoryCols = useMemo(
    () =>
      spec.columns
        .map((col, idx) => ({ col, idx, options: col.filterable ? distinctColumnValues(spec, idx) : [] }))
        .filter((x) => x.options.length > 0),
    [spec],
  )

  const specKey = `${spec.filename}|${spec.title}|${spec.columns.map((c) => c.key).join(',')}`
  const [prevSpecKey, setPrevSpecKey] = useState(specKey)
  const [text, setText] = useState('')
  const [categories, setCategories] = useState<Record<number, string>>({})
  const [rangeCol, setRangeCol] = useState<number>(() => numericCols[0]?.idx ?? -1)
  const [rangeMin, setRangeMin] = useState('')
  const [rangeMax, setRangeMax] = useState('')
  const [sort, setSort] = useState<TableSort | null>(() => spec.defaultSort ?? null)
  const [limit, setLimit] = useState(PAGE_SIZE)
  const [exporting, setExporting] = useState(false)
  const [modalStatus, setModalStatus] = useState<{ text: string; warn?: boolean } | null>(null)

  if (specKey !== prevSpecKey) {
    setPrevSpecKey(specKey)
    setText('')
    setCategories({})
    setRangeCol(numericCols[0]?.idx ?? -1)
    setRangeMin('')
    setRangeMax('')
    setSort(spec.defaultSort ?? null)
    setLimit(PAGE_SIZE)
    setModalStatus(null)
  }

  useEffect(() => {
    mountedRef.current = true
    const dialog = dialogRef.current
    if (!dialog) return
    if (!dialog.open) dialog.showModal()
    searchRef.current?.focus({ preventScroll: true })
    return () => {
      mountedRef.current = false
      clearTimeout(statusTimerRef.current)
      if (dialog.open) dialog.close()
    }
  }, [])

  const closeModal = () => {
    if (closedRef.current) return
    closedRef.current = true
    const dialog = dialogRef.current
    if (dialog?.open) dialog.close()
    restoreFocus()
    onClose()
  }

  const effectiveCategories = useMemo(() => {
    const valid = new Map(categoryCols.map((c) => [c.idx, new Set(c.options)]))
    const next: Record<number, string> = {}
    for (const [colStr, val] of Object.entries(categories)) {
      if (!val) continue
      const idx = Number(colStr)
      if (valid.get(idx)?.has(val)) next[idx] = val
    }
    return next
  }, [categories, categoryCols])

  const effectiveRangeCol = numericCols.some((x) => x.idx === rangeCol) ? rangeCol : (numericCols[0]?.idx ?? -1)
  const activeRangeColumn = numericCols.find((x) => x.idx === effectiveRangeCol)?.col ?? null
  const effectiveSort = sort != null && sort.col >= 0 && sort.col < spec.columns.length ? sort : (spec.defaultSort ?? null)

  const parsedMin = parseNumericInput(rangeMin)
  const parsedMax = parseNumericInput(rangeMax)
  const minInvalid = Number.isNaN(parsedMin)
  const maxInvalid = Number.isNaN(parsedMax)
  const rangeInverted =
    parsedMin != null && parsedMax != null && !minInvalid && !maxInvalid && parsedMin > parsedMax

  const filterState: TableFilterState = useMemo(
    () => ({
      text,
      categories: effectiveCategories,
      range:
        effectiveRangeCol >= 0 && (rangeMin.trim() !== '' || rangeMax.trim() !== '')
          ? { col: effectiveRangeCol, min: rangeMin, max: rangeMax }
          : null,
      sort: effectiveSort,
    }),
    [text, effectiveCategories, effectiveRangeCol, rangeMin, rangeMax, effectiveSort],
  )

  const filtered = useMemo(() => filterAndSortRows(spec, filterState), [spec, filterState])
  const summaries = useMemo(() => summarizeNumericColumns(spec, filtered), [spec, filtered])
  const filterSummary = useMemo(() => describeActiveFilters(spec, filterState), [spec, filterState])

  const hasActiveChanges =
    text.trim() !== '' ||
    Object.keys(effectiveCategories).length > 0 ||
    rangeMin.trim() !== '' ||
    rangeMax.trim() !== '' ||
    !sameSort(effectiveSort, spec.defaultSort ?? null)

  const hasEffectiveFilters = filterSummary !== ''

  const resetFilters = () => {
    setText('')
    setCategories({})
    setRangeMin('')
    setRangeMax('')
    setSort(spec.defaultSort ?? null)
    setLimit(PAGE_SIZE)
  }

  const toggleSort = (colIdx: number) => {
    setSort((cur) => {
      if (cur?.col === colIdx) return { col: colIdx, down: !cur.down }
      const col = spec.columns[colIdx]
      const initialDown = spec.defaultSort?.col === colIdx ? spec.defaultSort.down : Boolean(col?.numeric)
      return { col: colIdx, down: initialDown }
    })
  }

  const exportCtx: TableExportContext = {
    rows: filtered,
    filterSummary,
    filtered: hasEffectiveFilters,
  }

  const handleModalExport = async () => {
    if (exporting) return
    if (onExport) {
      setExporting(true)
      setModalStatus(null)
      try {
        const result = await onExport(exportCtx)
        if (!mountedRef.current) return
        if (result === false) {
          setModalStatus({ text: 'Export could not be completed.', warn: true })
        } else {
          setModalStatus({
            text:
              typeof result === 'string' && result
                ? result
                : `Exported ${count(filtered.length)} ${filtered.length === 1 ? 'row' : 'rows'}.`,
          })
        }
      } catch {
        if (mountedRef.current) setModalStatus({ text: 'Export could not be completed.', warn: true })
      } finally {
        if (mountedRef.current) setExporting(false)
      }
    } else {
      const filename = downloadTableCsv(spec, filtered, filterSummary)
      setModalStatus({ text: `Exported ${count(filtered.length)} ${filtered.length === 1 ? 'row' : 'rows'} (${filename}).` })
    }
    clearTimeout(statusTimerRef.current)
    statusTimerRef.current = setTimeout(() => {
      if (mountedRef.current) setModalStatus(null)
    }, 5000)
  }

  const exportButtonLabel =
    typeof modalExportLabel === 'function'
      ? modalExportLabel(exportCtx)
      : (modalExportLabel ?? `Export ${count(filtered.length)} ${filtered.length === 1 ? 'row' : 'rows'}`)

  const disableExport = exportDisabled || exporting || (filtered.length === 0 && (!onExport || hasEffectiveFilters))

  return (
    <dialog
      ref={dialogRef}
      className="table-modal"
      aria-labelledby={titleId}
      onClose={closeModal}
      onCancel={(e) => {
        e.preventDefault()
        e.stopPropagation()
        closeModal()
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          closeModal()
        }
      }}
      onPointerDown={(e) => {
        backdropDownRef.current = e.target === dialogRef.current
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && backdropDownRef.current) closeModal()
        backdropDownRef.current = false
      }}
    >
      <div className="table-modal-shell">
        <div className="table-modal-head">
          <div className="table-modal-title">
            <div className="table-modal-title-row">
              <h2 id={titleId}>{spec.title}</h2>
              <span className="table-modal-badge">
                {count(filtered.length)} {filtered.length === 1 ? 'row' : 'rows'}
              </span>
            </div>
            {spec.subtitle && <p className="table-modal-sub">{spec.subtitle}</p>}
          </div>
          <div className="table-modal-head-actions">
            <button
              type="button"
              className="table-modal-export"
              disabled={disableExport}
              onClick={() => void handleModalExport()}
            >
              <ExportIcon />
              <span>{exportButtonLabel}</span>
            </button>
            <button
              type="button"
              className="quiet table-modal-close"
              aria-label="Close table view"
              onClick={closeModal}
            >
              ×
            </button>
          </div>
        </div>

        <div className="table-modal-toolbar">
          <input
            ref={searchRef}
            type="text"
            className="table-modal-search"
            aria-label={`Search ${spec.title}`}
            placeholder="Search rows…"
            value={text}
            onChange={(e) => {
              setText(e.target.value)
              setLimit(PAGE_SIZE)
            }}
          />
          {categoryCols.map(({ col, idx, options }) => (
            <select
              key={col.key}
              className="table-modal-select"
              aria-label={`Filter by ${col.label}`}
              value={effectiveCategories[idx] ?? ''}
              onChange={(e) => {
                const nextVal = e.target.value
                setCategories((prev) => ({ ...prev, [idx]: nextVal }))
                setLimit(PAGE_SIZE)
              }}
            >
              <option value="">{col.label}: all</option>
              {options.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          ))}
          {numericCols.length > 0 && activeRangeColumn && (
            <div className="table-modal-range" role="group" aria-label="Numeric range filter">
              <select
                className="table-modal-select"
                aria-label="Filter numeric column"
                value={effectiveRangeCol}
                onChange={(e) => {
                  setRangeCol(Number(e.target.value))
                  setRangeMin('')
                  setRangeMax('')
                  setLimit(PAGE_SIZE)
                }}
              >
                {numericCols.map(({ col, idx }) => (
                  <option key={col.key} value={idx}>
                    {col.label}
                  </option>
                ))}
              </select>
              <input
                type="text"
                inputMode="decimal"
                className="table-modal-num"
                aria-label={`Minimum ${activeRangeColumn.label}`}
                aria-invalid={minInvalid || rangeInverted || undefined}
                placeholder="Min"
                value={rangeMin}
                onChange={(e) => {
                  setRangeMin(e.target.value)
                  setLimit(PAGE_SIZE)
                }}
              />
              <span className="table-modal-dash" aria-hidden="true">–</span>
              <input
                type="text"
                inputMode="decimal"
                className="table-modal-num"
                aria-label={`Maximum ${activeRangeColumn.label}`}
                aria-invalid={maxInvalid || rangeInverted || undefined}
                placeholder="Max"
                value={rangeMax}
                onChange={(e) => {
                  setRangeMax(e.target.value)
                  setLimit(PAGE_SIZE)
                }}
              />
            </div>
          )}
          <button
            type="button"
            className="table-modal-reset"
            aria-label="Reset table filters"
            disabled={!hasActiveChanges}
            onClick={resetFilters}
          >
            Reset
          </button>
        </div>

        <div className="table-modal-summary" role="status" aria-live="polite">
          <span className="table-summary-count">
            Showing <strong>{count(filtered.length)}</strong> of {count(spec.rows.length)}{' '}
            {spec.rows.length === 1 ? 'row' : 'rows'}
          </span>
          {summaries.map((s) => (
            <span key={s.key} className="table-summary-chip">
              <strong>{s.label}:</strong> median {s.format(s.median)}{' '}
              <small>({s.format(s.min)}–{s.format(s.max)})</small>
            </span>
          ))}
          {modalStatus && (
            <span className={modalStatus.warn ? 'table-summary-status warn' : 'table-summary-status'}>
              {modalStatus.text}
            </span>
          )}
        </div>

        <div
          className="scroll table-modal-scroll"
          role="region"
          tabIndex={0}
          aria-label={`${spec.title} data table`}
        >
          {filtered.length === 0 ? (
            <div className="table-modal-empty">
              <p>
                {rangeInverted
                  ? 'No rows match because the minimum is greater than the maximum.'
                  : 'No rows match the current filters.'}
              </p>
              {hasActiveChanges && (
                <button type="button" onClick={resetFilters}>
                  Reset filters
                </button>
              )}
            </div>
          ) : (
            <table className="table-modal-grid">
              <thead>
                <tr>
                  {spec.columns.map((col, k) => (
                    <th
                      key={col.key}
                      scope="col"
                      className={col.numeric ? 'num' : undefined}
                      aria-sort={
                        effectiveSort?.col === k ? (effectiveSort.down ? 'descending' : 'ascending') : undefined
                      }
                    >
                      <button type="button" onClick={() => toggleSort(k)}>
                        <span>{col.label}</span>
                        {effectiveSort?.col === k && (
                          <span aria-hidden="true">{effectiveSort.down ? ' ↓' : ' ↑'}</span>
                        )}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filtered.slice(0, limit).map((row) => (
                  <tr key={row.id}>
                    {spec.columns.map((col, k) => (
                      <td key={col.key} className={col.numeric ? 'num' : undefined}>
                        {row.cells[k] ?? '–'}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {filtered.length > limit && (
            <div className="table-modal-more">
              <button type="button" onClick={() => setLimit((n) => n + PAGE_SIZE)}>
                Show {count(Math.min(PAGE_SIZE, filtered.length - limit))} more
              </button>
              <button type="button" className="quiet" onClick={() => setLimit(filtered.length)}>
                Show all ({count(filtered.length)})
              </button>
            </div>
          )}
        </div>

        {(spec.source || spec.note) && (
          <div className="table-modal-foot">
            {spec.source && <p className="note">Source: {spec.source}{spec.revision ? ` · ${spec.revision}` : ''}</p>}
            {spec.note && <p className="note">{spec.note}</p>}
          </div>
        )}
      </div>
    </dialog>
  )
}
