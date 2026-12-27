const small = async ({ page, check }) => {
  const bad = await page.evaluate(() => {
    const out = []
    for (const e of document.querySelectorAll('button, input, select, summary, a[href]')) {
      if (e.closest('.maplibregl-control-container, details:not([open]) > :not(summary)') || e.matches('input[type=checkbox]')) continue
      const b = e.getBoundingClientRect(), scroller = e.closest('.measures, .tools, .scroll')
      if (!b.width || getComputedStyle(e).visibility === 'hidden') continue
      if (b.width < 43.5 || b.height < 43.5) out.push(`${e.textContent || e.ariaLabel} ${b.width}x${b.height}`)
      if (!scroller && (b.left < -0.5 || b.right > innerWidth + 0.5)) out.push(`${e.textContent || e.ariaLabel} is off-screen`)
    }
    if (document.documentElement.scrollWidth > innerWidth) out.push('the page scrolls sideways')
    return out
  })
  check(!bad.length, 'phone controls', bad)
}
const unique = async ({ page, check }) => {
  const clash = await page.evaluate(() => {
    const seen = new Map(), out = []
    for (const e of document.querySelectorAll('button, input, select, summary, a[href]')) {
      if (!e.checkVisibility() || e.closest('.maplibregl-control-container, .homes, table, .search ul')) continue
      const name = e.getAttribute('aria-label') ?? e.labels?.[0]?.textContent ?? e.textContent
      const region = e.closest('[role=region], nav, article, section')
      const key = `${e.tagName}/${name}`
      if (!name?.trim()) out.push(`unnamed ${e.outerHTML.slice(0, 80)}`)
      if (seen.get(key)?.has(region)) out.push(key)
      seen.set(key, (seen.get(key) ?? new Set()).add(region))
    }
    return out
  })
  check(!clash.length, 'control names', clash)
}
const luminance = async ({ page, check }) => {
  const low = await page.evaluate(() => {
    const ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
    const rgb = (c) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1); return [...ctx.getImageData(0, 0, 1, 1).data] }
    const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
    const out = new Set()
    for (const e of document.querySelectorAll('.panel *, .tools *, .bottom *, .page *')) {
      if (!e.checkVisibility() || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || e.matches(':disabled')) continue
      let p = e, bg = [0, 0, 0, 0]
      while (p && bg[3] < 250) { bg = rgb(getComputedStyle(p).backgroundColor); p = p.parentElement }
      const a = lum(rgb(getComputedStyle(e).color)), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
      if (ratio < 4.5) out.add(`${e.textContent.slice(0, 30)} ${ratio.toFixed(2)}`)
    }
    return [...out]
  })
  check(!low.length, 'contrast', low)
}
const DETAIL = '?at=1.336,103.853,14&home=cedar-heights&year=2024'

export default [
  { name: 'the address reproduces a view, and back restores the last one', spec: ['REQ-property-map-explorer-013'], at: '?for=rent&type=0&at=1.336,103.853,14',
    async run({ page, panel, report, settle, visit, same, check }) {
      const before = await page.evaluate(() => history.length)
      await panel.locator('.homes button').first().click()
      const one = await settle()
      await page.mouse.move(700, 400)
      await page.mouse.down()
      await page.mouse.move(640, 380, { steps: 6 })
      await page.mouse.up()
      await settle()
      same(await page.evaluate(() => history.length), before + 1, 'moving the map adds no history')
      await page.waitForTimeout(250) // the address follows a pause in movement
      const here = await report()
      await visit(page.url())
      const again = await report()
      same([again.state, again.inView], [here.state, here.inView], 'same view after reopening')
      await page.goBack()
      await settle()
      same((await report()).state.home, null, 'selection undone')
      check(one.selected !== null, 'had a selection')
    } },
  { name: 'links and settings from the previous version carry over', spec: ['REQ-property-map-explorer-013', 'REQ-property-map-explorer-014'], at: '?m.lat=1.336&m.lon=103.853&m.z=15&m.mode=buy',
    storage: { property_agent_theme: 'dark', 'property_agent:accessibility:anonymous': '{"weights":{"train_station":70}}' },
    async run({ page, report, press, same, check, visit }) {
      const r = await report()
      same([r.state.ctx, r.state.view.zoom, r.state.weights], ['sale', 14, { train_station: 70 }], 'state')
      same(await page.evaluate(() => document.documentElement.dataset.theme), 'dark', 'theme')
      await press('Your match')
      check((await report()).inView.count > 0, 'scored')
      await visit('?by=match&want=park~30')
      await visit('?by=match')
      same((await report()).state.weights, { train_station: 70 }, 'a shared link does not replace saved priorities')
      check(await page.evaluate(() => localStorage.getItem('property_agent:accessibility:anonymous')), 'old values kept')
    } },
  { name: 'blocked storage does not matter', spec: ['REQ-property-map-explorer-014'], at: '', init: () => Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('blocked', 'SecurityError') } }),
    async run({ press, report, check }) { await press('Dark'); check((await report()).status === 'settled', 'usable') } },
  { name: 'the old offline copy is removed', spec: ['REQ-property-map-explorer-014'],
    async run({ page, base, check, visit }) {
      const old = "self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(caches.open('static-public-manifest-v1').then(c=>c.put('/x',new Response('old'))).then(()=>clients.claim())))"
      let serveOld = true
      await page.context().route('**/sw.js', (r) => (serveOld ? r.fulfill({ contentType: 'text/javascript', body: old }) : r.continue()))
      await page.goto(`${base}icon.svg`)
      await page.goto(base)
      await page.evaluate(async () => { await navigator.serviceWorker.register('/sw.js'); await navigator.serviceWorker.ready })
      check(await page.evaluate(() => caches.has('static-public-manifest-v1')), 'old copy installed')
      await page.evaluate(() => caches.open('another-project'))
      serveOld = false
      await visit('').catch(() => undefined)
      let left
      for (let n = 0; n < 40 && JSON.stringify(left) !== '[["another-project"],0]'; n++) {
        await page.waitForTimeout(200)
        // The page reloads itself once the old copy goes, which can interrupt a question.
        left = await page.evaluate(async () => [await caches.keys(), (await navigator.serviceWorker.getRegistrations()).length]).catch(() => null)
      }
      check(JSON.stringify(left) === '[["another-project"],0]', 'only the old copy is gone', left)
    } },
  { name: 'no map engine, still a property search', spec: ['REQ-property-map-explorer-016'], webgl: false, at: '',
    async run({ page, report, panel, settle, check }) {
      const r = await report()
      check(r.map.status === 'unavailable' && r.inView.count > 40, 'whole-island list', r)
      check((await page.getByText(/WebGL is off or missing/).count()) === 1, 'explained')
      await panel.locator('.homes button').first().click()
      await settle()
      check((await report()).selected, 'homes open')
    } },
  { name: 'home data that fails shows no prices and can be retried', spec: ['REQ-property-map-explorer-016', 'REQ-property-map-agent-interface-002'], ignore: ['home-index', '500'],
    async run({ page, visit, press, report, check }) {
      let fail = true
      await page.route('**/home-index*', (r) => (fail ? r.fulfill({ status: 500 }) : r.continue()))
      await visit('')
      check((await report()).status === 'failed' && (await page.getByText(/Prices are unavailable/).count()) === 1, 'explained')
      check(!/\$\d/.test(await page.locator('body').innerText()), 'no partial prices')
      fail = false
      await press('Try again')
      check((await report()).inView.count > 0, 'recovers')
    } },
  { name: 'losing an extra leaves the rest working', spec: ['REQ-property-map-agent-interface-002'], ignore: ['transit', '500'],
    async run({ page, visit, report, same }) {
      await page.route('**/transit*', (r) => r.fulfill({ status: 500 }))
      await visit('')
      const r = await report()
      same([r.status, r.messages], ['degraded', ['Train lines could not be loaded.']], 'degraded and named')
    } },
  { name: 'a missing background map leaves homes on plain ground', spec: ['REQ-property-map-data-products-006'], ignore: ['.pmtiles', '404'],
    async run({ page, visit, report, check, same }) {
      await page.route('**/manifest.json', async (r) => {
        const answer = await r.fetch(), body = await answer.json()
        await r.fulfill({ json: { ...body, basemap: { path: 'shared/none.pmtiles', bytes: 1, sha256: '', source_build: 'x', bbox: [103, 1, 104, 2] } } })
      })
      await visit('?at=1.336,103.853,14')
      await page.getByText(/background map could not be loaded/).waitFor({ timeout: 5000 })
      const r = await report()
      same(r.status, 'degraded', 'status')
      check(r.map.homesDrawn > 10, 'homes drawn', r.map)
      check(page.requests.every((u) => !/carto|mapbox|tile\.openstreetmap/.test(u)), 'own origin only')
    } },
  { name: 'the report cannot change the page', spec: ['REQ-property-map-agent-interface-001'], at: '',
    async run({ page, same }) {
      same(await page.evaluate(() => {
        const r = window.propertyMap.report()
        r.state.measure = 'x'
        r.inView.top.length = 0
        try { window.propertyMap = null } catch { /* read-only */ }
        return [window.propertyMap.report().state.measure, window.propertyMap.report().inView.top.length > 0, Object.keys(window.propertyMap).sort()]
      }), ['psf', true, ['areas', 'drawn', 'report', 'status', 'version', 'whenSettled']], 'read-only')
    } },
  { name: 'nothing is fetched before it is needed', spec: ['REQ-property-map-responsiveness-004', 'REQ-property-map-explorer-018'], at: '',
    async run({ page, report, check }) {
      const { requests } = (await report()).work
      check(Object.keys(requests).sort().join() === 'home_index,manifest,transit', 'startup products', requests)
      check(!page.requests.some((u) => /Catalog|Compare/.test(u)), 'no unopened page code')
    } },
  { name: 'phone controls fit a finger at 360 pixels', spec: ['REQ-property-map-explorer-016'], size: 'narrow', at: '', async run(t) { await small(t); for (const at of ['?home=cedar-heights&at=1.336,103.853,14', '?by=yld', '?page=catalog&data=homes', '?page=compare&compare=cedar-heights.lumen-park']) { await t.visit(at); await small(t) } } },
  { name: 'phone selection keeps the home visible and the list position', spec: ['REQ-property-map-explorer-016'], size: 'phone', at: '?at=1.336,103.853,14&type=0',
    async run({ page, panel, settle, report, check, same }) {
      await panel.evaluate((e) => { e.scrollTop = 600 })
      const item = panel.locator('.homes button').nth(4)
      await item.scrollIntoViewIfNeeded()
      const top = await panel.evaluate((e) => e.scrollTop)
      await item.click()
      await settle()
      const r = await report()
      check(r.selected && r.inView.top.length, 'opened')
      same(await panel.isVisible(), false, 'the list gives way')
      const v = r.state.view, sel = await page.evaluate(() => window.propertyMap.drawn().length)
      check(sel > 0 && v.zoom > 15, 'map moved to it', v)
      await page.goBack()
      await settle()
      const now = await panel.evaluate((e) => e.scrollTop)
      check(Math.abs(now - top) < 120, 'list position', [top, now])
      same((await report()).state.classes, [0], 'filters kept')
    } },
  { name: 'every control has its own name', spec: ['REQ-property-map-agent-interface-005', 'REQ-property-map-explorer-015'], at: DETAIL,
    async run(t) { await t.page.getByText('Filters', { exact: true }).click(); await t.settle(); await unique(t); await t.visit('?page=catalog&data=primary_schools'); await unique(t) } },
  { name: 'text is readable in the light theme', spec: ['REQ-property-map-explorer-015'], at: DETAIL, async run(t) { await luminance(t); await t.visit('?page=catalog&data=hdb_resale'); await luminance(t) } },
  { name: 'text is readable in the dark theme', spec: ['REQ-property-map-explorer-015'], scheme: 'dark', at: DETAIL, async run(t) { await luminance(t); await t.visit('?page=catalog&data=hdb_resale'); await luminance(t) } },
]
