import { gunzipSync, gzipSync, inflateSync } from 'node:zlib'

const TOWN = '?at=1.336,103.853,14'
const sum = (o) => Object.values(o).reduce((a, b) => a + b, 0)

/** Counts pixels in a PNG screenshot matching a predicate inside [x0..x1, y0..y1]. */
function countPngPixels(buf, [x0, y0, x1, y1], match) {
  const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20), ctype = buf[25], bpp = ctype === 6 ? 4 : 3
  const chunks = []
  for (let o = 8; o < buf.length;) {
    const len = buf.readUInt32BE(o), type = buf.toString('ascii', o + 4, o + 8)
    if (type === 'IDAT') chunks.push(buf.subarray(o + 8, o + 8 + len))
    o += 12 + len
  }
  const raw = inflateSync(Buffer.concat(chunks)), stride = w * bpp, prev = new Uint8Array(stride), cur = new Uint8Array(stride)
  const paeth = (a, b, c) => { const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c); return pa <= pb && pa <= pc ? a : pb <= pc ? b : c }
  let hits = 0
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], base = y * (stride + 1) + 1
    for (let i = 0; i < stride; i++) {
      const x = raw[base + i], a = i >= bpp ? cur[i - bpp] : 0, b = prev[i], c = i >= bpp ? prev[i - bpp] : 0
      cur[i] = (x + (f === 1 ? a : f === 2 ? b : f === 3 ? ((a + b) >> 1) : f === 4 ? paeth(a, b, c) : 0)) & 255
    }
    if (y >= y0 && y < y1) for (let x = x0; x < x1; x++) if (match(cur[x * bpp], cur[x * bpp + 1], cur[x * bpp + 2])) hits++
    prev.set(cur)
  }
  return hits
}

export default [
  { name: 'the first view shows areas, a list and the data age', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-agent-interface-002'], at: '', live: true,
    async run({ page, report, check }) {
      const r = await report()
      check(r.status === 'settled', 'settled', r)
      check(r.map.areasDrawn > 0 && r.map.homesDrawn === 0, 'areas only', r.map)
      const box = page.viewportSize()
      check(r.map.size[0] === box.width && r.map.size[1] === box.height, 'the map fills the window', r.map.size)
      check(r.inView.top.length > 0, 'homes listed', r.inView)
      await page.getByRole('button', { name: /^Sales to \w+ \d{4}/ }).waitFor({ timeout: 3000 })
    } },
  { name: 'every home can be drawn at island scale', spec: ['REQ-property-map-explorer-001'], at: '',
    async run({ page, report, settle, check }) {
      await page.getByText('Filters', { exact: true }).click()
      await page.getByLabel('Every home at any zoom').check()
      await settle()
      const r = await report()
      check(r.map.homesDrawn > r.map.areasDrawn && r.map.areasDrawn === 0, 'homes instead of areas', r.map)
    } },
  { name: 'colours on the map match the list', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-agent-interface-001'], at: TOWN,
    async run({ page, report, press, check }) {
      for (const measure of ['Typical price', 'Gross yield', 'Price per sq ft']) {
        await press(measure)
        const drawn = Object.fromEntries((await page.evaluate(() => window.propertyMap.drawn())).map((d) => [d.id, d]))
        const { top } = (await report()).inView, seen = top.filter((t) => drawn[t.id])
        check(seen.length > 3, `${measure}: listed homes are drawn`, { top, drawn: Object.keys(drawn) })
        for (const t of seen) check(drawn[t.id].value === t.value, `${measure}: ${t.id}`, [drawn[t.id], t])
        const steps = seen.filter((t) => !t.few).map((t) => drawn[t.id].step), sorted = [...steps].sort((a, b) => a - b)
        check([sorted.join(), sorted.reverse().join()].includes(steps.join()), `${measure}: colour steps follow the ranking`, steps)
      }
    } },
  { name: 'colours can be tuned, shared and remembered', spec: ['REQ-property-map-explorer-019'], at: TOWN,
    async run({ page, report, press, settle, check, same }) {
      const steps = async () => (await page.evaluate(() => window.propertyMap.drawn())).map((d) => `${d.id} ${d.step}`).sort().join()
      const before = [await steps(), (await report()).inView.count]
      await page.getByText('Colours', { exact: true }).click()
      const clipped = await page.evaluate(() => [...document.querySelectorAll('.looks button')].filter((b) => b.scrollWidth > b.clientWidth + 0.5).map((b) => b.textContent))
      same(clipped, [], 'all palette buttons fit without clipping')
      await press('Red–Green')
      same((await report()).state.look, 'ryg', 'opt-in Red–Green palette selected')
      await page.getByLabel('Reverse colours').check()
      await settle()
      same([(await report()).state.look, (await report()).state.flip], ['ryg', true], 'Red–Green reverses')
      await page.getByLabel('Reverse colours').uncheck()
      await settle()
      await press('Heat')
      await press('Fit to homes in view')
      const s = (await report()).state
      check(s.look === 'heat' && s.spans.psf.length === 2, 'palette and range chosen', s)
      check(await steps() !== before[0], 'homes recoloured')
      same((await report()).inView.count, before[1], 'no home hidden')
      const slider = page.getByRole('slider', { name: 'Last colour from' })
      await slider.press('ArrowLeft')
      await settle()
      check((await report()).state.spans.psf[1] < s.spans.psf[1], 'the end moves by keyboard', (await report()).state.spans)
      const kept = [(await report()).state.spans, await steps()]
      await page.waitForTimeout(300)
      await page.reload()
      await settle()
      same([(await report()).state.spans, await steps()], kept, 'the address restores it')
      await page.goto(page.url().replace(/[?&](look|span)=[^&]*/g, '').replace(/\/&/, '/?'))
      await settle()
      const later = (await report()).state
      same([later.look, later.spans], ['heat', {}], 'the palette is remembered, the range is not')
    } },
  { name: 'rent and sale never mix', spec: ['REQ-property-map-explorer-002'], at: `${TOWN}&home=cedar-heights&by=price`,
    async run({ page, press, detail, report, same, check }) {
      await press('Rent')
      const s = (await report()).state
      same([s.ctx, s.measure, s.home], ['rent', 'rent', 'cedar-heights'], 'context, measure and selection')
      const text = await detail.innerText()
      check(/a month/.test(text) && /Rentals/.test(text) && !/Typical price/.test(text), 'rent panel', text)
      check(await page.getByRole('button', { name: 'Typical price' }).count() === 0, 'no sale measure in rent')
    } },
  { name: 'a measure explains itself and leads to its data', spec: ['REQ-property-map-explorer-003', 'REQ-property-map-data-catalog-004'], at: '',
    async run({ page, press, check, report }) {
      await press('Gross yield')
      await press('How it works')
      check((await page.getByText(/divided by median sale price/).count()) === 1, 'definition shown')
      await press('See the data')
      check((await report()).state.page === 'catalog', 'catalog opened')
      await page.getByRole('heading', { level: 2, name: 'Home figures' }).or(page.getByRole('heading', { level: 2, name: 'Home Figures' })).waitFor({ timeout: 5000 })
    } },
  { name: 'dragging and typing a range filters map and list, and it stays', spec: ['REQ-property-map-explorer-004', 'REQ-property-map-explorer-005'], at: TOWN,
    async run({ page, report, settle, press, check, same, panel }) {
      const before = await report(), svg = panel.locator('.histogram svg'), b = await svg.boundingBox()
      await page.mouse.move(b.x + b.width * 0.5, b.y + 20)
      await page.mouse.down()
      await page.mouse.move(b.x + b.width + 5, b.y + 20, { steps: 8 })
      await page.mouse.up()
      await settle()
      const cut = await report()
      check(cut.inView.count > 0 && cut.inView.count < before.inView.count, 'fewer homes', [before.inView.count, cut.inView.count])
      check(cut.state.ranges.psf[1] === null, 'dragging to the end means no upper limit', cut.state.ranges)
      const drawn = await page.evaluate(() => window.propertyMap.drawn().length)
      check(drawn < before.map.homesDrawn, 'fewer drawn', drawn)
      await press('Typical price')
      check((await report()).state.ranges.psf, 'range kept')
      await page.getByRole('button', { name: /^Remove filter: Price per sq ft/ }).click()
      await settle()
      same((await report()).state.ranges, {}, 'range removed')
      await page.getByLabel('Typical price, to').first().fill('600k')
      await page.keyboard.press('Enter')
      await settle()
      same((await report()).state.ranges, { price: [null, 600000] }, 'typed range')
    } },
  { name: 'filters that exclude everything say so and can be cleared', spec: ['REQ-property-map-explorer-005'], at: `${TOWN}&price=1~2`,
    async run({ page, press, check, report }) {
      check((await page.getByText(/^Your filters exclude all \d+ homes here/).count()) === 1, 'explained')
      await press('Clear filters')
      check((await report()).inView.count > 0, 'homes return')
    } },
  { name: 'an empty place offers the nearest match', spec: ['REQ-property-map-explorer-005'], at: '?at=1.25,103.65,15',
    async run({ page, settle, report, check }) {
      await page.getByRole('button', { name: /^Go to the nearest match/ }).click()
      await settle()
      check((await report()).inView.count > 0, 'homes in view')
    } },
  { name: 'flat type narrows figures to that type', spec: ['REQ-property-map-explorer-005'], at: `${TOWN}&home=102-sample-lor-1`,
    async run({ page, settle, detail, report, same, check }) {
      const whole = (await report()).selected
      await page.getByText('Filters', { exact: true }).click()
      await settle()
      await page.getByLabel('HDB flat type').selectOption('4 ROOM')
      await settle()
      const r = await report()
      same([r.state.flat, r.state.classes], ['4 ROOM', [0]], 'state')
      check(r.selected.sample <= whole.sample, 'sample', [whole, r.selected])
      check(/4-room flats/.test(await detail.innerText()), 'named in the panel')
    } },
  { name: 'thin evidence is marked and ranked last', spec: ['REQ-property-map-explorer-006'], at: '?at=1.334,103.86,14.5&type=1',
    async run({ page, report, panel, press, check }) {
      const few = () => report().then((r) => r.inView.top.map((t) => t.few))
      for (const turn of ['lowest', 'highest']) {
        const f = await few()
        check(f.join() === [...f].sort().join() && f.includes(true), `${turn} first: thin homes last`, f)
        if (turn === 'lowest') await press('Lowest first')
      }
      check((await panel.getByText('few sales').count()) > 0, 'marked')
      await panel.locator('.homes button').first().hover()
      check(await page.evaluate(() => window.propertyMap.report().status) !== 'failed', 'hover is safe')
    } },
  { name: 'years share a scale and name what is missing', spec: ['REQ-property-map-explorer-010'], at: `${TOWN}`,
    async run({ page, press, report, settle, check, same }) {
      await press('See past years')
      const year = page.getByLabel('Year', { exact: true })
      await year.focus()
      await page.keyboard.press('ArrowLeft')
      await settle()
      same((await report()).state.year, 2026, 'last year')
      check((await page.getByText('Jan–Jul').count()) === 1, 'incomplete year is labelled')
      await page.keyboard.press('Home')
      await settle()
      same((await report()).state.year, 2021, 'first year')
      check((await page.getByText(/not published for 2021/).count()) === 1, 'missing source named')
      await press('Gross yield')
      check((await page.getByText(/^Past years: price per sq ft and monthly rent only/).count()) === 1, 'unsupported measure explained')
    } },
  { name: 'zooming in reaches buildings, and unmatched homes stay as points', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-explorer-017'], at: '?at=1.3535,103.848,15.6',
    async run({ page, press, check }) {
      const shapes = (await page.evaluate(() => window.propertyMap.drawn())).reduce((o, d) => ({ ...o, [d.shape]: (o[d.shape] ?? 0) + 1 }), {})
      check(shapes.building > 0 && shapes.point > 0, 'both shapes', shapes)
      await press('12-month change') // falling prices need a glyph the map font must have
    } },
  { name: 'the buildings around the homes stand in 3D too', spec: ['REQ-property-map-explorer-001'], at: '?at=1.2785,103.8515,16,55,0', live: 'only',
    async run({ page, check }) {
      await page.waitForFunction(() => window.propertyMap.report().map.surroundings > 50, null, { timeout: 15000 })
      const shapes = await page.evaluate(() => window.propertyMap.drawn().filter((d) => d.shape === 'building').length)
      check(shapes > 5, 'homes keep their own coloured buildings', shapes)
    } },
  { name: 'one action costs one map update and no request', spec: ['REQ-property-map-responsiveness-005', 'REQ-property-map-responsiveness-001'], at: TOWN,
    async run({ page, press, report, check, same }) {
      const start = (await report()).work, elements = await page.evaluate(() => document.querySelectorAll('*').length)
      const actions = ['Typical price', '12-month change', 'HDB', 'Rent', 'Buy', 'Price per sq ft']
      for (const name of actions) await press(name)
      const end = (await report()).work
      same(sum(end.requests), sum(start.requests), 'no requests')
      check(end.mapUpdates - start.mapUpdates <= actions.length, 'one update each', [start.mapUpdates, end.mapUpdates])
      check(end.maxMapUpdatesPerFrame <= 1, 'one per frame', end.maxMapUpdatesPerFrame)
      check(elements < 900, 'page elements', elements)
    } },
  { name: 'a burst of actions shows only the last', spec: ['REQ-property-map-responsiveness-005'], at: TOWN,
    async run({ page, report, settle, check, same }) {
      const start = (await report()).work.mapUpdates
      await page.evaluate(() => {
        const by = (n) => [...document.querySelectorAll('.measures button')].find((b) => b.textContent === n)
        for (const n of ['Typical price', 'Gross yield', '12-month change', 'Distance to station']) by(n).click()
      })
      await settle()
      const r = await report()
      same(r.state.measure, 'station', 'last wins')
      check(r.work.mapUpdates - start <= 2, 'dropped work', r.work.mapUpdates - start)
      const drawn = await page.evaluate(() => window.propertyMap.drawn())
      check(drawn.length && drawn.every((d) => / k?m$/.test(d.value)), 'map shows distances', drawn.slice(0, 3))
    } },
  { name: 'area search, tenure filter, rpsf HDB recovery and invalid year cleanup', spec: ['REQ-property-map-explorer-005', 'REQ-property-map-explorer-010', 'REQ-property-map-explorer-011'], at: '?year=1999&home=cedar-heights&at=1.336,103.853,14',
    async run({ page, press, report, settle, check, same }) {
      same((await report()).state.year, null, 'invalid year cleared')
      const box = page.getByRole('combobox', { name: 'Search homes and stations' })
      await box.fill('D12')
      await page.getByRole('option', { name: /^D12/ }).first().click()
      await settle()
      same((await report()).selected, null, 'area search clears stale home')
      await page.getByText('Filters', { exact: true }).click()
      await page.getByLabel('Tenure').selectOption('fh')
      await settle()
      same((await report()).state.tenure, 'fh', 'tenure set')
      await page.getByRole('button', { name: 'Remove filter: Freehold / 999-yr' }).click()
      await settle()
      same((await report()).state.tenure, null, 'tenure cleared')
      await press('Rent')
      await press('HDB')
      await press('Rent per sq ft')
      check((await page.getByText(/HDB rentals have no floor area/).count()) === 1, 'rpsf+HDB explained')
      await press('Switch to Private')
      const r = await report()
      same(r.state.classes, [1, 2], 'switched to private')
      check(r.inView.count > 0, 'private rentals shown')
    } },
  { name: 'custom WebGL home dots paint visibly, controls sit in viewport, and rotated clicks hit homes', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-explorer-015'], at: '?at=1.336,103.853,13.5',
    async run({ page, visit, report, settle, check, same }) {
      const box = page.viewportSize()
      for (const sel of ['.maplibregl-ctrl-zoom-in', '.maplibregl-ctrl-compass', '.maplibregl-ctrl-attrib']) {
        const b = await page.locator(sel).first().boundingBox()
        check(b && b.width > 10 && b.height > 10 && b.y >= 0 && b.y + b.height <= box.height && b.x >= 0 && b.x + b.width <= box.width, `${sel} visible in viewport`, b)
      }
      // Teal palette dots on light #f4f5f2 ground have distinctly stronger blue/green than red.
      const isTealDot = (r, g, b) => (b - r > 15 || g - r > 15) && r < 220
      const townPixels = countPngPixels(await page.screenshot({ type: 'png' }), [360, 70, 1380, 820], isTealDot)
      check(townPixels > 120, 'home dots visibly rasterized at town zoom', townPixels)
      await visit('?every=1')
      const islandPixels = countPngPixels(await page.screenshot({ type: 'png' }), [360, 70, 1380, 820], isTealDot)
      check(islandPixels > 40, 'home dots visibly rasterized in everyHome mode', islandPixels)
      await visit('?at=1.3328,103.856,13.5,0,45')
      await page.mouse.click((340 + box.width) / 2, box.height / 2)
      await settle()
      same((await report()).selected?.id, 'cedar-heights', 'clicking a rotated home dot opens its panel')
    } },
  { name: 'remaining lease measure and lazy trade-off Pareto scatter work end-to-end', spec: ['REQ-property-map-explorer-003', 'REQ-property-map-explorer-004'], at: TOWN,
    async run({ page, panel, press, report, settle, check, same }) {
      check(!page.requests.some((u) => /TradeOffScatter/.test(u)), 'trade-off scatter is lazy')
      await press('Remaining lease', panel)
      const r = await report()
      same(r.state.measure, 'lease', 'lease measure active')
      const drawn = await page.evaluate(() => window.propertyMap.drawn())
      check(drawn.length > 3, 'lease homes drawn', drawn.length)
      check(drawn.every((d) => /^(Freehold|999-yr|\d+ yrs)$/.test(d.value)), 'lease values cleanly formatted', drawn.slice(0, 5))
      check(!drawn.some((d) => /^(999|1000) yrs$/.test(d.value)), 'freehold never shown as 999 yrs', drawn)

      await press('Price per sq ft', panel)
      await press('Trade-off chart', panel)
      const scatter = panel.getByRole('region', { name: 'Trade-off chart' }).or(panel.locator('section.scatter'))
      await scatter.getByText(/sweet-spot .* on Pareto frontier/).waitFor({ timeout: 5000 })
      same(await scatter.locator('svg circle[role="button"], svg circle[tabindex]').count(), 0, 'no nested interactive circles inside svg role=img')
      const frontierBtn = scatter.locator('.scatter-frontier button').first()
      const expectedName = (await frontierBtn.innerText()).trim()
      await frontierBtn.click()
      await settle()
      const opened = await report()
      check(opened.selected != null && opened.selected.name === expectedName, 'clicking frontier home opens its panel', [expectedName, opened.selected])
    } },
  { name: 'PSF per lease year ranks finite leasehold homes, excludes freehold, and displays in HomePanel', spec: ['REQ-property-map-explorer-003', 'REQ-property-map-explorer-004', 'REQ-property-map-explorer-007'], at: TOWN,
    async run({ page, panel, detail, press, report, settle, visit, check, same }) {
      await press('PSF / lease yr', panel)
      await page.waitForURL(/by=psf_yr/, { timeout: 3000 })
      const r = await report()
      same(r.state.measure, 'psf_yr', 'psf_yr measure active')
      check(r.address.includes('by=psf_yr'), 'report address carries by=psf_yr', r.address)
      check((await panel.locator('.histogram svg rect').count()) > 2, 'histogram rendered')

      const drawn = await page.evaluate(() => window.propertyMap.drawn())
      check(drawn.length > 3, 'leasehold homes drawn on map', drawn.length)
      check(drawn.every((d) => /^\$\d+(?:,\d{3})*(?:\.\d)?$/.test(d.value)), 'drawn psf_yr values formatted', drawn.slice(0, 5))
      const excludedFreehold = ['o-brien-quoted-b-bold-b-cafe', 'sample-garden-estate', 'long-lease-lodge', 'mixed-corner-estate']
      check(!drawn.some((d) => excludedFreehold.includes(d.id)), 'freehold and 999-yr excluded from drawn values', drawn)
      check(!r.inView.top.some((t) => excludedFreehold.includes(t.id)), 'freehold and 999-yr excluded from ranking', r.inView.top)

      const values = await panel.locator('.homes .value').allTextContents()
      check(values.length > 0 && values.every((t) => /^\$\d+(?:,\d{3})*(?:\.\d)?\/yr/.test(t.trim())), 'list shows $/yr for leasehold homes', values.slice(0, 5))

      await page.getByLabel('PSF / lease yr, from').fill('10')
      await page.getByLabel('PSF / lease yr, to').fill('30')
      await page.keyboard.press('Enter')
      await settle()
      same((await report()).state.ranges.psf_yr, [10, 30], 'psf_yr range filter applied')
      await page.waitForURL(/psf_yr=10~30/, { timeout: 3000 })

      await visit('?at=1.336,103.853,14&by=psf_yr&home=cedar-heights')
      const lhText = await detail.innerText()
      check(/PSF \/ lease yr[\s\S]*\$25\.8\/yr[\s\S]*over 71 yrs left/.test(lhText), 'leasehold HomePanel shows PSF / lease yr', lhText)

      await visit('?by=psf_yr&home=sample-garden-estate')
      const fhText = await detail.innerText()
      check(/PSF \/ lease yr[\s\S]*–[\s\S]*freehold/.test(fhText), 'freehold HomePanel honestly shows dash + freehold', fhText)

      await visit('?page=compare&compare=cedar-heights.sample-garden-estate')
      const table = page.getByRole('table')
      const cells = await table.getByRole('row', { name: /^PSF per lease year/ }).getByRole('cell').allInnerTexts()
      same(cells, ['$25.8/yr', '–'], 'Compare Homes displays PSF per lease year honestly')
      await press('Areas')
      check((await page.getByRole('table').getByRole('row', { name: /^Median PSF \/ lease year/ }).count()) === 1, 'Compare Areas displays Median PSF / lease year')
    } },
  { name: 'floor area filter computes post-filter unit medians before price and rent filters', spec: ['REQ-property-map-explorer-005', 'REQ-property-map-explorer-007', 'REQ-property-map-responsiveness-004'], at: '?at=1.354,103.863,14.5&by=price',
    async run({ page, panel, detail, press, settle, visit, check, same }) {
      // Part A: Unmocked Buy mode on real synthetic city (MIXED CORNER ESTATE: 3x ~1,800 sqft ~$3.6M + 2x ~900 sqft ~$1.6M).
      check(!page.requests.some((u) => /home-unit-|unitSlice/.test(u)), 'unit products are strictly lazy before area filter')
      const beforeBuy = (await page.evaluate(() => window.propertyMap.drawn())).find((h) => h.id === 'mixed-corner-estate')
      check(beforeBuy != null && /^\$3\./.test(beforeBuy.value), 'whole-building median starts above $3M', beforeBuy)

      await page.getByText('Filters', { exact: true }).click()
      await page.getByLabel('Typical price, to').first().fill('2M')
      await page.getByLabel('Floor area (sq ft), to').fill('1000')
      await page.keyboard.press('Enter')
      await settle()

      check(page.requests.some((u) => /home-unit-sale/.test(u)), 'home-unit-sale fetched lazily')
      check((await page.getByRole('button', { name: 'Remove filter: Floor area up to 1,000 sqft' }).count()) === 1, 'clean Floor area chip')
      const drawnBuy = (await page.evaluate(() => window.propertyMap.drawn())).find((d) => d.id === 'mixed-corner-estate')
      check(drawnBuy != null && /^\$1\./.test(drawnBuy.value), 'MIXED CORNER ESTATE passes with post-filter small-unit median', drawnBuy)
      const buyListBtn = panel.locator('.homes button[data-home="mixed-corner-estate"]')
      check((await buyListBtn.innerText()).includes(drawnBuy.value), 'list value matches post-filter map value', [drawnBuy, await buyListBtn.innerText()])

      await buyListBtn.click()
      await settle()
      const buyDetail = await detail.innerText()
      check(/units up to 1,000 sqft, median of 2 sales/.test(buyDetail), 'HomePanel basis names filtered unit slice', buyDetail)
      check(/Showing units up to 1,000 sqft/.test(buyDetail), 'Transactions shows active area filter notice', buyDetail)
      const saleTxRows = detail.locator('.block', { has: page.getByRole('heading', { name: /^Sales/ }) }).locator('.tx-table tbody tr')
      same(await saleTxRows.count(), 2, 'Transactions filters to the 2 matching small units')
      await detail.getByRole('button', { name: 'Show all sizes' }).click()
      same(await saleTxRows.count(), 5, 'Show all sizes reveals all 5 sales')

      // Switching Buy -> Rent resets "Show all sizes" back to active area-filtered mode.
      await press('Rent', panel)
      const afterCtxSwitch = await detail.innerText()
      check(/Showing units up to 1,000 sqft/.test(afterCtxSwitch) && !/Showing all unit sizes/.test(afterCtxSwitch), 'Buy -> Rent resets Show all sizes toggle', afterCtxSwitch)

      // Compare Homes, Areas, and Shortlist views show unit-slice banner and (whole building) caveats on chg/yield.
      await visit('?page=compare&compare=cedar-heights.mixed-corner-estate&area=~1000')
      check(/Figures are for units up to 1,000 sqft only/.test(await page.locator('main.compare').innerText()), 'Compare Homes shows unit-slice basis banner')
      const cmpTable = page.getByRole('table')
      same(await cmpTable.getByRole('row', { name: /^12-month change \(whole building\)/ }).count(), 1, 'Compare Homes qualifies 12-month change as whole building')
      same(await cmpTable.getByRole('row', { name: /^Gross yield, estimate \(whole building\)/ }).count(), 1, 'Compare Homes qualifies Gross yield as whole building')
      await press('Areas')
      const areasTable = page.getByRole('table')
      same(await areasTable.getByRole('row', { name: /^Median 12-month change \(whole building\)/ }).count(), 1, 'Compare Areas qualifies Median 12-month change as whole building')
      same(await areasTable.getByRole('row', { name: /^Median gross yield \(whole building\)/ }).count(), 1, 'Compare Areas qualifies Median gross yield as whole building')
      await page.getByRole('button', { name: /^Shortlist & views/ }).click()
      await settle()
      check(/Figures are for units up to 1,000 sqft only/.test(await page.locator('.shortlist-panel').innerText()), 'ShortlistPanel shows unit-slice basis banner')

      // Part B: V-on-Shenton-like Rent mode (whole-building $6,000 / 1,023 sqft; 12 one-bedders at $4,350 / 700 sqft).
      const decodeGz = (buf) => JSON.parse((buf[0] === 0x1f && buf[1] === 0x8b ? gunzipSync(buf) : buf).toString('utf8'))
      let cedarIdx = -1
      const mixRentRows = [
        ...Array.from({ length: 12 }, () => ({ w: 1, z: 700, b: 1, a: 4350, t: '1-bedroom' })),
        ...Array.from({ length: 20 }, () => ({ w: 1, z: 1023, b: 1, a: 6000, t: '2-bedroom' })),
        ...Array.from({ length: 10 }, () => ({ w: 1, z: 1561, b: 1, a: 8550, t: '3-bedroom' })),
      ]
      await page.route('**/home-index*', async (r) => {
        const body = decodeGz(await (await r.fetch()).body())
        cedarIdx = body.homes.name.indexOf('Cedar Heights')
        body.homes.rent[cedarIdx] = 6000
        body.homes.rent_psf[cedarIdx] = 5.87
        body.homes.rent_area[cedarIdx] = 1023
        body.homes.rent_n[cedarIdx] = mixRentRows.length
        body.homes.rent_w[cedarIdx] = 12
        await r.fulfill({ contentType: 'application/gzip', body: gzipSync(JSON.stringify(body)) })
      })
      await page.route('**/home-unit-rent*', async (r) => {
        const body = decodeGz(await (await r.fetch()).body())
        const s = body.off[cedarIdx], e = body.off[cedarIdx + 1], delta = mixRentRows.length - (e - s)
        body.w.splice(s, e - s, ...mixRentRows.map((x) => x.w))
        body.z.splice(s, e - s, ...mixRentRows.map((x) => x.z))
        body.b.splice(s, e - s, ...mixRentRows.map((x) => x.b))
        body.a.splice(s, e - s, ...mixRentRows.map((x) => x.a))
        body.ti.splice(s, e - s, ...mixRentRows.map(() => 0))
        for (let j = cedarIdx + 1; j < body.off.length; j++) body.off[j] += delta
        await r.fulfill({ contentType: 'application/gzip', body: gzipSync(JSON.stringify(body)) })
      })
      await page.route('**/tx/*', async (r) => {
        const body = decodeGz(await (await r.fetch()).body())
        const key = String(cedarIdx)
        if (cedarIdx >= 0 && key in body) {
          const cur = body[key], keep = cur.k.map((k, idx) => (k === 0 ? idx : -1)).filter((idx) => idx >= 0)
          body[key] = {
            m: [...keep.map((idx) => cur.m[idx]), ...mixRentRows.map(() => 24318)],
            k: [...keep.map((idx) => cur.k[idx]), ...mixRentRows.map(() => 1)],
            a: [...keep.map((idx) => cur.a[idx]), ...mixRentRows.map((x) => x.a)],
            z: [...keep.map((idx) => cur.z[idx]), ...mixRentRows.map((x) => x.z)],
            b: [...keep.map((idx) => cur.b[idx]), ...mixRentRows.map((x) => x.b)],
            f: [...keep.map((idx) => cur.f[idx]), ...mixRentRows.map(() => '')],
            t: [...keep.map((idx) => cur.t[idx]), ...mixRentRows.map((x) => x.t)],
          }
        }
        await r.fulfill({ contentType: 'application/gzip', body: gzipSync(JSON.stringify(body)) })
      })

      await visit('?at=1.336,103.853,14&for=rent')
      const rentBefore = (await page.evaluate(() => window.propertyMap.drawn())).find((h) => h.id === 'cedar-heights')
      same(rentBefore?.value, '$6,000', 'Cedar Heights starts at whole-building median $6,000')

      await page.getByLabel('Monthly rent, to').first().fill('5000')
      await page.keyboard.press('Enter')
      await settle()
      check(!(await page.evaluate(() => window.propertyMap.drawn())).some((d) => d.id === 'cedar-heights'), 'rent <= 5000 alone excludes $6,000 whole-building median')

      await page.getByText('Filters', { exact: true }).click()
      await page.getByLabel('Floor area (sq ft), to').fill('750')
      await page.keyboard.press('Enter')
      await settle()

      const drawnRent = (await page.evaluate(() => window.propertyMap.drawn())).find((d) => d.id === 'cedar-heights')
      same(drawnRent?.value, '$4,350', 'adding area <= 750 keeps Cedar Heights visible at 1-bed median $4,350')
      const listBtn = panel.locator('.homes button[data-home="cedar-heights"]')
      check(/\$4,350/.test(await listBtn.innerText()), 'list shows post-filter median $4,350')

      await listBtn.click()
      await settle()
      const rentDetail = await detail.innerText()
      check(/\$4,350\s+a month/.test(rentDetail), 'HomePanel headline shows $4,350', rentDetail)
      check(/units up to 750 sqft, median of 12 rentals in 12 months/.test(rentDetail), 'HomePanel basis states filtered unit slice', rentDetail)
      check(/Rent per sq ft[\s\S]*\$6\.21/.test(rentDetail), 'HomePanel Rent PSF reflects 1-bed units', rentDetail)
      check(/Typical size[\s\S]*700 sqft/.test(rentDetail), 'HomePanel Typical size reflects 1-bed units', rentDetail)
      check(/Showing units up to 750 sqft/.test(rentDetail) && /Rentals\s+12/.test(rentDetail), 'Transactions shows the 12 matching 1-bed rentals', rentDetail)
      const rentTxRows = detail.locator('.block', { has: page.getByRole('heading', { name: /^Rentals/ }) }).locator('.tx-table tbody tr')
      const rowTexts = await rentTxRows.allInnerTexts()
      check(rowTexts.length === 8 && rowTexts.every((t) => /about 700/.test(t) && /\$4,350/.test(t)), 'visible transaction rows all match <= 750 sqft 1-bedders', rowTexts)
    } },
  { name: 'clearing floor area filter clears unit-slice load error banner', spec: ['REQ-property-map-explorer-005', 'REQ-property-map-agent-interface-002'], at: '', ignore: ['home-unit-rent', '500'],
    async run({ page, report, settle, visit, check, same }) {
      await page.route('**/home-unit-rent*', (r) => r.fulfill({ status: 500 }))
      await visit('?at=1.336,103.853,14&for=rent&area=~750')
      const degraded = await report()
      same([degraded.status, degraded.messages], ['degraded', ['Unit sizes could not be loaded.']], 'load error reported cleanly')
      await page.getByRole('button', { name: 'Remove filter: Floor area up to 750 sqft' }).click()
      await settle()
      const recovered = await report()
      same([recovered.status, recovered.messages], ['settled', []], 'clearing area filter clears degraded unit-slice banner')
      check(recovered.inView.count > 0, 'homes remain visible after clearing area filter', recovered.inView)
    } },
]
