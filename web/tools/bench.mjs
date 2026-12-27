#!/usr/bin/env node
// Times the production build against the speed limits. Not part of the gate: timing depends on the machine.
//   npm run bench -- --data DIR [--profile desktop|phone] [--runs 25]
import { execFileSync } from 'node:child_process'
import { join, resolve } from 'node:path'
import { parseArgs } from 'node:util'
import { launch, openPage, report, ROOT, save, serve, settle } from './lib.mjs'

const { values: a } = parseArgs({ options: { data: { type: 'string' }, profile: { type: 'string', default: 'desktop' }, runs: { type: 'string', default: '25' }, out: { type: 'string' }, url: { type: 'string' } } })
const PROFILES = {
  desktop: { size: 'desktop', cpu: 1, mbps: 30, delay: 20, limits: { homes: 1000, map: 2500, revisit: 1500, action: 100, frame: 20 } },
  phone: { size: 'phone', cpu: 4, mbps: 4, delay: 75, limits: { homes: 2500, map: 5000, revisit: 2500, action: 100, frame: 34 } },
}
const p = PROFILES[a.profile], runs = Number(a.runs)
const at = (v, q) => [...v].sort((x, y) => x - y)[Math.min(v.length - 1, Math.ceil(v.length * q) - 1)]
const server = a.url ? null : await serve({ data: resolve(a.data) }), url = a.url ?? server.url
const browser = await launch({ gpu: true })
const raw = { homes: [], map: [], revisit: [], action: {}, everyHome: {}, frame: [], street: {}, streetFrame: [], transfer: [] }
const marks = (page) => page.evaluate(() => Object.fromEntries(['homes-shown', 'map-shown'].map((n) => [n, performance.getEntriesByName(n)[0]?.startTime])))
/** Drags the map in circles and returns the time between frames. */
async function pan(page) {
  await page.evaluate(() => { window.frames_ = []; let t = performance.now(); const f = (n) => { window.frames_.push(n - t); t = n; window.raf_ = requestAnimationFrame(f) }; window.raf_ = requestAnimationFrame(f) })
  const { width, height } = page.viewportSize(), cx = width > 700 ? 800 : width / 2, cy = width > 700 ? height / 2 : height * 0.3
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  for (let s = 0; s < 60; s++) { await page.mouse.move(cx + Math.sin(s / 6) * 110, cy + Math.cos(s / 6) * 50); await page.waitForTimeout(12) }
  await page.mouse.up()
  return page.evaluate(() => { cancelAnimationFrame(window.raf_); return window.frames_.slice(2) })
}
let last
for (let k = 0; k < runs; k++) {
  const page = await openPage(browser, new URL(url).origin, { size: p.size, motion: 'no-preference' })
  const cdp = await page.context().newCDPSession(page)
  let bytes = 0
  await cdp.send('Network.enable')
  cdp.on('Network.loadingFinished', (e) => { bytes += e.encodedDataLength })
  await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: p.delay, downloadThroughput: (p.mbps * 1e6) / 8, uploadThroughput: (p.mbps * 1e6) / 8 })
  await cdp.send('Emulation.setCPUThrottlingRate', { rate: p.cpu })
  await page.goto(url)
  await page.waitForFunction(() => performance.getEntriesByName('map-shown').length, null, { timeout: 60000 })
  const m = await marks(page)
  raw.homes.push(m['homes-shown'])
  raw.map.push(m['map-shown'])
  raw.transfer.push(bytes)
  await settle(page, 60000)
  last = await report(page)
  if (/swiftshader|llvmpipe|software/i.test(last.map.renderer)) { console.error(`Refusing: graphics are drawn in software (${last.map.renderer}), so frame times would describe the CPU.`); process.exit(2) }
  await page.reload()
  await page.waitForFunction(() => performance.getEntriesByName('map-shown').length, null, { timeout: 60000 })
  raw.revisit.push((await marks(page))['map-shown'])
  await settle(page, 60000)
  const act = () => page.evaluate(async () => {
    const click = (n) => [...document.querySelectorAll('.explore button')].find((b) => b.textContent === n).click()
    const out = {}
    for (const n of ['Typical price', '12-month change', 'Distance to station', 'HDB', 'HDB', 'Rent', 'Buy', 'Price per sq ft']) {
      await new Promise((r) => setTimeout(r, 120))
      const t = performance.now()
      click(n)
      await new Promise((done) => { const look = () => (window.propertyMap.status() === 'working' ? requestAnimationFrame(look) : done()); requestAnimationFrame(look) })
      ;(out[n] ??= []).push(performance.now() - t)
    }
    return out
  })
  const keep = (into, acts) => { for (const [n, v] of Object.entries(acts)) (into[n] ??= []).push(...v) }
  keep(raw.action, await act())
  // Every home, whole island: the case that was slow.
  await page.evaluate(() => { const box = document.querySelector('.filters:not(.colours)'); box.open = true; box.querySelector('input[type=checkbox]').click() })
  await settle(page, 60000)
  keep(raw.everyHome, await act())
  raw.frame.push(...(await pan(page)))
  // Street level, tilted over the city centre: every building around the homes stands in 3D.
  await page.goto(new URL('?at=1.2785,103.8515,15.6,55,-20', url).href)
  await page.waitForFunction(() => window.propertyMap?.report().map.surroundings > 50, null, { timeout: 60000 })
  await settle(page, 60000)
  await page.waitForTimeout(500)
  keep(raw.street, await act())
  raw.streetFrame.push(...(await pan(page)))
  await page.context().close()
}
const actions = Object.values(raw.action).flat(), every = Object.values(raw.everyHome).flat(), street = Object.values(raw.street).flat()
const result = {
  profile: a.profile, settings: p, runs, revision: last.revision, commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT }).toString().trim(), dirty: execFileSync('git', ['status', '--porcelain', '--', '.', ':!evidence'], { cwd: ROOT }).toString() !== '',
  renderer: last.map.renderer, served: a.url ? 'public site' : 'this machine, with the profile’s network limits', phone: 'No real phone was measured.',
  p75: { homes: at(raw.homes, 0.75), map: at(raw.map, 0.75), revisit: at(raw.revisit, 0.75), action: at(actions, 0.75), everyHome: at(every, 0.75), street: at(street, 0.75) }, frame: { p95: at(raw.frame, 0.95), max: Math.max(...raw.frame) }, streetFrame: { p95: at(raw.streetFrame, 0.95), max: Math.max(...raw.streetFrame) },
  slowestAction: Object.entries(raw.everyHome).map(([n, v]) => [n, Math.round(at(v, 0.75))]).sort((x, y) => y[1] - x[1])[0], transferToMap: Math.round(at(raw.transfer, 0.75)), raw,
}
const limit = (k) => p.limits[k.split(' ')[0]]
const verdict = { homes: result.p75.homes, map: result.p75.map, revisit: result.p75.revisit, action: result.p75.action, 'action with every home drawn': result.p75.everyHome, frame: result.frame.p95, 'action at street level': result.p75.street, 'frame at street level': result.streetFrame.p95 }
const missed = Object.entries(verdict).filter(([k, v]) => v > limit(k))
Object.assign(result, { limits: p.limits, missed: missed.map(([k, v]) => `${k}: ${v.toFixed(0)} ms, limit ${limit(k)}`) })
save(a.out ?? join(ROOT, `.out/bench-${a.profile}.json`), JSON.stringify(result, null, 1))
for (const [k, v] of Object.entries(verdict)) console.log(`${v <= limit(k) ? 'ok  ' : 'MISS'} ${k}: ${v.toFixed(0)} ms, limit ${limit(k)}`)
console.log(`${a.profile}, ${runs} runs, ${result.renderer}\nslowest action ${result.slowestAction.join(' ')} ms, longest frame ${result.frame.max.toFixed(0)} ms, ${(result.transferToMap / 1024).toFixed(0)} KiB to first map. ${result.phone}`)
await browser.close()
await server?.close()
process.exit(missed.length ? 1 : 0)
