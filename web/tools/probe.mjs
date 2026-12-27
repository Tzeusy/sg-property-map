#!/usr/bin/env node
// Opens the built app at an address, performs steps, checks expectations, and writes result.json with a screenshot.
//   npm run probe -- --at '?by=yld' --do 'click:button:Rent' --expect 'state.ctx=rent' [--data DIR] [--size phone] [--url URL]
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
import { launch, openPage, report, ROOT, save, serve, settle, visit } from './lib.mjs'

const { values: a } = parseArgs({ options: {
  at: { type: 'string', default: '' }, do: { type: 'string', multiple: true, default: [] }, expect: { type: 'string', multiple: true, default: [] },
  data: { type: 'string', default: join(ROOT, '.out/city') }, url: { type: 'string' }, size: { type: 'string', default: 'desktop' }, scheme: { type: 'string', default: 'light' },
  out: { type: 'string' }, gpu: { type: 'boolean', default: false }, help: { type: 'boolean', default: false },
} })
if (a.help) {
  console.log(`Steps (--do, in order):
  click:ROLE:NAME      click a control by its accessible role and name
  type:NAME=TEXT       fill a text field by its accessible name
  press:KEY            press a key, such as Enter or Control+k
  back                 go back
Expectations (--expect): PATH=VALUE or PATH~TEXT, read from the agent report, e.g. inView.count=12, messages~loaded, status=settled`)
  process.exit(0)
}
const out = a.out ? resolve(a.out) : mkdtempSync(join(tmpdir(), 'property-map-probe-'))
const result = { ok: false, step: 'start', address: null, report: null, screenshot: join(out, 'screen.png'), errors: [], failure: null }
let server, browser, page
try {
  server = a.url ? null : await serve({ data: resolve(a.data) })
  const origin = a.url ?? server.url
  browser = await launch({ gpu: a.gpu })
  page = await openPage(browser, new URL(origin).origin, { size: a.size, scheme: a.scheme })
  result.step = `open ${a.at || '/'}`
  await visit(page, new URL(a.at, origin).href)
  for (const step of a.do) {
    result.step = step
    const [verb, ...rest] = step.split(':'), arg = rest.join(':')
    if (verb === 'click') { const k = arg.indexOf(':'); await page.getByRole(arg.slice(0, k), { name: arg.slice(k + 1), exact: true }).first().click({ timeout: 5000 }) }
    else if (verb === 'type') { const k = arg.indexOf('='); await page.getByLabel(arg.slice(0, k), { exact: true }).fill(arg.slice(k + 1), { timeout: 5000 }) }
    else if (verb === 'press') await page.keyboard.press(arg)
    else if (verb === 'back') await page.goBack()
    else throw new Error(`Unknown step: ${verb}. See --help`)
    await settle(page)
  }
  result.report = await report(page)
  for (const e of a.expect) {
    result.step = `expect ${e}`
    const [, path, op, want] = /^([\w.]+)([=~])(.*)$/s.exec(e) ?? []
    if (!path) throw new Error('Expectations look like PATH=VALUE or PATH~TEXT')
    const got = path.split('.').reduce((v, k) => v?.[k], result.report), text = typeof got === 'object' ? JSON.stringify(got) : String(got)
    if (op === '=' ? text !== want : !text.includes(want)) throw Object.assign(new Error(`${path}: expected ${op === '~' ? 'to contain ' : ''}${want}, got ${text}`), { expected: want, actual: got })
  }
  if (page.errors.length) { result.step = 'page errors'; throw new Error(page.errors.join('; ')) }
  result.ok = true
} catch (e) {
  result.failure = { message: e.message, expected: e.expected, actual: e.actual }
}
if (page) {
  result.report ??= await report(page).catch(() => null)
  result.address = page.url()
  result.errors = page.errors
  await page.waitForFunction(() => { const m = window.propertyMap.report().map; return m.status !== 'ready' || m.background }, null, { timeout: 5000 }).catch(() => undefined)
  await page.screenshot({ path: result.screenshot }).catch(() => { result.screenshot = null })
}
await browser?.close()
await server?.close()
save(join(out, 'result.json'), JSON.stringify(result, null, 2))
console.log(JSON.stringify(result, null, 2))
process.exit(result.ok ? 0 : 1)
