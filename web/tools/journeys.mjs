#!/usr/bin/env node
// Drives the built app over the synthetic city. Every journey runs; one failure fails the command.
// Usage: npm run journeys [-- --only TEXT] [--url URL]   (--url runs the public subset against a published site)
import { readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { parseArgs } from 'node:util'
import { launch, openPage, report, ROOT, save, serve, settle, visit } from './lib.mjs'

const { values: a } = parseArgs({ options: { only: { type: 'string' }, url: { type: 'string' }, data: { type: 'string', default: join(ROOT, '.out/city') }, out: { type: 'string', default: join(ROOT, '.out/journeys') }, jobs: { type: 'string', default: '2' }, gpu: { type: 'boolean', default: false } } })
const all = []
for (const f of readdirSync(join(ROOT, 'journeys')).sort()) if (f.endsWith('.mjs')) all.push(...(await import(pathToFileURL(join(ROOT, 'journeys', f)).href)).default)
const names = new Set(all.map((j) => j.name))
if (names.size !== all.length) throw new Error('Two journeys share a name')
const chosen = all.filter((j) => (!a.only || j.name.includes(a.only)) && (a.url ? j.live : j.live !== 'only'))
if (!chosen.length) { console.error('No journeys matched'); process.exit(1) }

const server = a.url ? null : await serve({ data: resolve(a.data) }), base = a.url ?? server.url
const workers = Math.max(1, Math.min(Number(a.jobs) || 2, chosen.length))
const noWebglBrowser = chosen.some((j) => j.webgl === false) ? await launch({ webgl: false }) : null
const results = [], queue = [...chosen]
const check = (ok, what, detail) => { if (!ok) throw new Error(`${what}${detail === undefined ? '' : `: ${JSON.stringify(detail)}`}`) }
const same = (got, want, what) => check(JSON.stringify(got) === JSON.stringify(want), what, { expected: want, actual: got })

// Give each SwiftShader worker its own browser process so concurrent WebGL contexts do not starve one GPU process.
async function work() {
  const browser = await launch({ gpu: a.gpu })
  try {
    for (let j = queue.shift(); j; j = queue.shift()) {
      const started = performance.now()
      let page, error = null
      const limit = setTimeout(() => page?.context().close(), 150000)
      try {
        page = await openPage(j.webgl === false ? noWebglBrowser : browser, new URL(base).origin, j)
        await j.before?.(page)
        if (j.at !== undefined) await visit(page, new URL(j.at, base).href)
        const button = (name, scope = page) => scope.getByRole('button', { name, exact: true })
        const press = async (name, scope) => { await button(name, scope).click({ timeout: 5000 }); return settle(page) }
        await j.run({ page, base, check, same, press, button, report: () => report(page), settle: () => settle(page), visit: (u) => visit(page, new URL(u, base).href), panel: page.getByRole('region', { name: 'Explore homes' }), detail: page.getByRole('region', { name: 'Selected home' }) })
        check(!page.errors.length, 'page errors', page.errors)
      } catch (e) { error = e.message.split('\n').slice(0, 6).join('\n') }
      clearTimeout(limit)
      const shot = join(a.out, `${j.name.replace(/[^a-z0-9]+/gi, '-')}.png`)
      if (error) { save(shot, ''); await page?.screenshot({ path: shot }).catch(() => undefined) }
      await page?.context().close().catch(() => undefined)
      results.push({ name: j.name, spec: j.spec, ok: !error, error, ms: Math.round(performance.now() - started) })
      console.log(`${error ? 'FAIL' : 'ok  '} ${j.name} (${results.at(-1).ms} ms)${error ? `\n     ${error}\n     ${shot}` : ''}`)
    }
  } finally {
    await browser.close()
  }
}
await Promise.all(Array.from({ length: workers }, work))
await noWebglBrowser?.close()
await server?.close()
const failed = results.filter((r) => !r.ok).length
save(join(a.out, 'results.json'), JSON.stringify({ complete: results.length === chosen.length, expected: chosen.length, failed, results }, null, 2))
console.log(`${results.length} of ${chosen.length} journeys ran, ${failed} failed`)
process.exit(failed || results.length !== chosen.length ? 1 : 0)
