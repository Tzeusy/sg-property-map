import { useEffect, useId, useRef, useState } from 'react'
import type { Hit } from '../core/search'
import { useApp, useShown } from './hooks'

export function SearchBox({ label, placeholder, global, allow, onChoose }: { label: string; placeholder: string; global?: boolean; allow?: (hit: Hit) => boolean; onChoose: (hit: Hit) => void }) {
  const app = useApp(), { phase } = useShown()
  const id = useId(), input = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState(''), [active, setActive] = useState(0), [open, setOpen] = useState(false)
  const hits = open && query.trim() ? app.search(query, allow ? 24 : 8).filter((h) => !allow || allow(h)).slice(0, 8) : []

  useEffect(() => {
    if (!global) return
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && (e.target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))
      if ((e.key === '/' && !typing) || (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey))) {
        e.preventDefault()
        // On another page this box is hidden, and that page's own search takes the key.
        const box = input.current?.offsetParent ? input.current : document.querySelector<HTMLInputElement>('.page input[type=text]')
        box?.focus()
        box?.select()
      }
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [global])

  const choose = (hit: Hit) => { setQuery(''); setOpen(false); input.current?.blur(); onChoose(hit) }
  return (
    <div className="search">
      <input
        ref={input} type="text" role="combobox" aria-label={label} aria-expanded={hits.length > 0} aria-controls={id} autoComplete="off" spellCheck={false}
        aria-activedescendant={hits[active] ? `${id}-${active}` : undefined} placeholder={placeholder} value={query}
        onChange={(e) => { setQuery(e.target.value); setActive(0); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(0, Math.min(hits.length - 1, a + (e.key === 'ArrowDown' ? 1 : -1)))) }
          if (e.key === 'Enter' && hits[active]) { e.preventDefault(); choose(hits[active]) }
          if (e.key === 'Escape') { setQuery(''); setOpen(false); input.current?.blur() }
        }}
      />
      {global && !query && !open && <kbd className="kbd" aria-hidden="true">/</kbd>}
      {open && query.trim() !== '' && (
        <ul id={id} role="listbox" aria-label={`${label} results`}>
          {hits.map((h, k) => (
            <li key={`${h.kind}${h.index}`} id={`${id}-${k}`} role="option" aria-selected={k === active} onMouseDown={(e) => e.preventDefault()} onClick={() => choose(h)}>
              <span>{h.label}</span><small>{h.detail}</small>
            </li>
          ))}
          {!hits.length && <li className="none">{phase === 'ready' ? `Nothing named “${query.trim()}”` : 'Homes are still loading'}</li>}
        </ul>
      )}
    </div>
  )
}
