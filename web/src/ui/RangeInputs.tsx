import { useState } from 'react'
import type { Range, RangeKey } from '../core/types'
import { parseAmount, showAmount } from './numbers'

const PLAIN_INT = new Set<RangeKey>(['area', 'lease', 'n'])

function Amount({ label, value, field, onCommit }: { label: string; value: number | null; field: RangeKey; onCommit: (v: number | null) => void }) {
  const [draft, setDraft] = useState<string | null>(null)
  const [invalid, setInvalid] = useState(false)
  const extKey = `${field}:${value ?? ''}`
  const [prevKey, setPrevKey] = useState(extKey)
  if (extKey !== prevKey) {
    setPrevKey(extKey)
    setDraft(null)
    setInvalid(false)
  }
  const commit = () => {
    if (draft == null) return
    const parsed = parseAmount(draft, field)
    if (parsed === undefined) { setInvalid(true); return }
    setDraft(null)
    setInvalid(false)
    if (parsed !== value) onCommit(parsed)
  }
  return (
    <input
      aria-label={label} aria-invalid={invalid || undefined} inputMode={PLAIN_INT.has(field) ? 'numeric' : 'text'} autoComplete="off" placeholder="any"
      value={draft ?? showAmount(value, field)}
      onChange={(e) => { setDraft(e.target.value); if (invalid) setInvalid(false) }}
      onBlur={commit}
      onKeyDown={(e) => { if (e.key === 'Enter') commit(); if (e.key === 'Escape') { setDraft(null); setInvalid(false) } }}
    />
  )
}

export function RangeInputs({ name, field, range, onChange }: { name: string; field: RangeKey; range: Range | undefined; onChange: (r: Range | null) => void }) {
  const [lo, hi] = range ?? [null, null]
  const set = (a: number | null, b: number | null) => onChange(a == null && b == null ? null : a != null && b != null && a > b ? [b, a] : [a, b])
  return (
    <span className="range-inputs">
      <Amount label={`${name}, from`} value={lo} field={field} onCommit={(v) => set(v, hi)} />
      <span aria-hidden="true">to</span>
      <Amount label={`${name}, to`} value={hi} field={field} onCommit={(v) => set(lo, v)} />
    </span>
  )
}
