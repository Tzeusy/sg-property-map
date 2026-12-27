// Compares a build and its data with budgets.json. Returns the items over their limit.
import { existsSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'

export function measure(site, data, limits) {
  const manifest = JSON.parse(readFileSync(join(site, '.vite/manifest.json'), 'utf8')), size = (f) => gzipSync(readFileSync(join(site, f))).length
  const files = (key, seen = new Set()) => {
    const e = manifest[key]
    if (!e || seen.has(e.file)) return seen
    seen.add(e.file)
    for (const f of [...(e.css ?? []), ...(e.assets ?? [])]) seen.add(f)
    for (const k of e.imports ?? []) files(k, seen)
    return seen
  }
  const total = (set) => [...set].reduce((n, f) => n + size(f), 0)
  const shell = files('index.html'), engine = [...files(Object.keys(manifest).find((k) => k.endsWith('map/engine.ts')))].filter((f) => !shell.has(f))
  const text = engine.filter((f) => f.endsWith('.js')).map((f) => readFileSync(join(site, f), 'utf8')).join('')
  for (const m of text.matchAll(/assets\/[\w.-]*worker[\w.-]*\.js/g)) if (existsSync(join(site, m[0])) && !engine.includes(m[0])) engine.push(m[0])
  if (engine.length < 3) throw new Error('The map worker was not found in the build, so its size cannot be judged')
  const d = JSON.parse(readFileSync(join(data, 'manifest.json'), 'utf8')), on = (n) => (d.products[n] ? statSync(join(data, d.products[n].path)).size : 0)
  const homes = on('home_index') + statSync(join(data, 'manifest.json')).size
  const first = total(shell) + size('index.html') + total(engine) + homes + on('transit')
  const items = { shell: total(shell) + size('index.html'), engine: total(engine), startupHomes: homes, firstMap: first, homeTransactions: d.products.home_transactions.max_bytes }
  return Object.entries(items).map(([name, bytes]) => ({ name, kib: Math.round(bytes / 102.4) / 10, limit: limits[name], ok: bytes <= limits[name] * 1024 }))
}
if (process.argv[1] === import.meta.filename) {
  const [site, data] = process.argv.slice(2), limits = JSON.parse(readFileSync(join(import.meta.dirname, '../budgets.json'), 'utf8'))
  const rows = measure(site, data, limits)
  for (const r of rows) console.log(`${r.ok ? 'ok  ' : 'OVER'} ${r.name}: ${r.kib} KiB, limit ${r.limit}`)
  process.exit(rows.every((r) => r.ok) ? 0 : 1)
}
