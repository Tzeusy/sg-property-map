// Moving between pages, panels and visits must not lose the place on the map or the visitor's own settings.
const OWN = { 'spm.priorities': '{"weights":{"park":90},"places":[{"name":"Mum","lat":1.336,"lon":103.853,"weight":50}]}' }
const stored = (page) => page.evaluate(() => JSON.parse(localStorage.getItem('spm.priorities')))
const near = (v, lat, lon) => Math.abs(v.lat - lat) < 0.0005 && Math.abs(v.lon - lon) < 0.0005
/** Where the selected home's mark sits, and whether a panel covers it. */
const covered = (page, lat, lon) => page.evaluate(([y, x]) => {
  const { view } = window.propertyMap.report().state, map = document.querySelector('.map').getBoundingClientRect()
  const shown = [...document.querySelectorAll('.panel')].filter((p) => getComputedStyle(p).visibility !== 'hidden').map((p) => p.getBoundingClientRect())
  // The view's centre is the middle of what no panel covers, so only a home at the centre can be judged here.
  const phone = map.width < 760, left = phone ? 0 : Math.max(0, ...shown.filter((p) => p.left < 40).map((p) => p.right)), bottom = phone ? Math.min(...shown.map((p) => p.top)) : map.height
  const px = (left + map.width) / 2, py = ((phone ? 60 : 0) + bottom) / 2
  return { off: Math.hypot(view.lat - y, view.lon - x), under: shown.some((p) => px > p.left && px < p.right && py > p.top && py < p.bottom) }
}, [lat, lon])

export default [
  { name: 'saved places survive a reload, going back and another edit', spec: ['REQ-property-map-explorer-009', 'REQ-property-map-explorer-014'], at: '?at=1.336,103.853,14&home=cedar-heights', motion: 'no-preference',
    async run({ page, press, report, settle, same, check }) {
      await press('Score homes near here')
      await page.waitForTimeout(250)
      await page.reload()
      await page.waitForFunction(() => window.propertyMap)
      await settle()
      const r = await report()
      same(r.savedPlaces, 1, 'place kept after a reload')
      check(r.inView.count > 0, 'homes still scored', r.inView)
      same(await page.getByText(/came from a link|leaves out a private place/).count(), 0, 'own address is not treated as a link')
      await press('Close home details')
      await page.goBack()
      await settle()
      same([(await report()).savedPlaces, await page.getByText(/leaves out a private place/).count()], [1, 0], 'place kept after going back')
      await page.getByLabel('Add a priority').selectOption('preschool')
      await settle()
      const own = await stored(page)
      same([Object.keys(own.weights), own.places.length], [['preschool'], 1], 'an edit adds to what was saved')
    } },
  { name: 'a link’s priorities never replace the visitor’s own unasked', spec: ['REQ-property-map-explorer-014'], at: '?by=match&want=hawker_centre~40&at=1.336,103.853,14', storage: OWN,
    async run({ page, press, report, settle, same }) {
      await page.getByLabel('Add a priority').selectOption('preschool')
      await settle()
      const own = JSON.parse(OWN['spm.priorities'])
      same(await stored(page), own, 'saved priorities untouched by an edit')
      await press('Use mine')
      const r = await report()
      same([r.state.weights, r.savedPlaces], [own.weights, 1], 'own priorities back')
    } },
  { name: 'opening a home from another page moves the map to it', spec: ['REQ-property-map-data-catalog-004', 'REQ-property-map-explorer-012'], at: '?at=1.336,103.853,14&compare=cedar-heights.lumen-park', motion: 'no-preference',
    async run({ page, press, report, settle, check }) {
      await press('Data catalog')
      await press(/^Home Figures/)
      await page.getByRole('row', { name: /Lumen Park/ }).getByRole('button', { name: 'Show on map' }).click()
      await settle()
      let { view } = (await report()).state
      check(near(view, 1.3504, 103.8567) && view.zoom > 15, 'from the catalog', view)
      await press('Compare 2')
      await press('Cedar Heights')
      view = (await report()).state.view
      check(near(view, 1.3328, 103.856) && view.zoom > 15, 'from the comparison', view)
    } },
  { name: 'the whole island stays fitted after another page or a new size', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-explorer-013'], at: '', motion: 'no-preference',
    async run({ page, press, report, settle, same }) {
      const { view } = (await report()).state
      await press('Data catalog')
      await press('Back to map')
      same((await report()).state.view, view, 'after the catalog')
      await page.setViewportSize({ width: 1240, height: 700 })
      await page.waitForTimeout(200)
      await settle()
      same((await report()).state.view, view, 'after resizing')
    } },
  { name: 'an opened home is never behind a panel', spec: ['REQ-property-map-explorer-016'], at: '?at=1.336,103.853,14', motion: 'no-preference',
    async run({ page, panel, press, report, settle, check }) {
      for (const [width, height] of [[1440, 900], [1190, 800], [820, 1100], [390, 844]]) {
        await page.setViewportSize({ width, height })
        await page.waitForTimeout(200)
        await settle()
        if (width < 760) await press('Panel height: half')
        await panel.locator('[data-home=cedar-heights]').click()
        await settle()
        const at = await covered(page, 1.3328, 103.856)
        check(at.off < 0.0005 && !at.under, `visible at ${width} pixels`, { at, view: (await report()).state.view })
        await press('Close home details')
      }
    } },
  { name: 'an area describes itself to touch and keyboard', spec: ['REQ-property-map-explorer-001', 'REQ-property-map-explorer-015'], size: 'phone', at: '?at=1.336,103.853,11.5',
    async run({ page, report, settle, check }) {
      const tip = page.locator('.map-tip'), before = (await report()).state.view.zoom
      await page.touchscreen.tap(195, 241)
      await tip.getByText(/homes?: \d+ HDB/).waitFor({ timeout: 3000 })
      check((await report()).state.view.zoom === before, 'and does not move the map')
      await page.locator('.map canvas').first().focus()
      await page.keyboard.press('ArrowDown')
      await page.keyboard.press('ArrowUp')
      await settle()
      await tip.waitFor({ state: 'hidden' })
      await page.keyboard.press('Enter')
      await tip.getByText(/homes?: \d+ HDB/).waitFor({ timeout: 3000 })
    } },
  { name: 'data this page cannot read is named, not ignored', spec: ['REQ-property-map-data-products-001'],
    async run({ page, base, report, visit, check }) {
      await page.route('**/homes/manifest.json', async (r) => {
        const m = await (await r.fetch()).json()
        for (const k of ['home_signals', 'home_flat_types']) m.products[k].version = 2
        await r.fulfill({ json: m })
      })
      await visit(`${base}?by=match&want=park~50&flat=4%20ROOM`)
      const r = await report()
      check(r.status === 'degraded' && /place scores, flat types/.test(r.messages.join()), 'explained', r.messages)
      check(r.state.flat === null, 'no flat type is claimed', r.state)
      check(await page.getByText('Add what matters to you').count() === 0, 'chosen priorities are not denied')
    } },
  { name: 'figures of all flat types never carry one type’s name', spec: ['REQ-property-map-explorer-006', 'REQ-property-map-data-products-004'], ignore: ['500', 'home-flat-types'],
    async run({ page, base, detail, report, visit, check, same }) {
      await visit(`${base}?home=102-sample-lor-1&flat=9%20ROOM`)
      same((await report()).state.flat, null, 'an unknown type is dropped')
      await page.route('**/home-flat-types*', (r) => r.fulfill({ status: 500 }))
      await visit(`${base}?home=102-sample-lor-1&flat=4%20ROOM`)
      const text = await detail.innerText()
      check(!/4-room flats, median/.test(text) && /No sales/.test(text), 'no figure is given', text.slice(0, 200))
    } },
  { name: 'exporting part of a large dataset fetches the rest first', spec: ['REQ-property-map-data-catalog-002'],
    async run({ page, base, visit, same, check }) {
      let rows = 0
      await page.route('**/catalog.json.gz', async (r) => {
        const c = await (await r.fetch()).body(), { gunzipSync } = await import('node:zlib'), all = JSON.parse(gunzipSync(c))
        const d = all.datasets.find((x) => x.id === 'homes')
        rows = d.row_count
        d.pages.push({ ...d.pages[0], path: d.pages[0].path.replace('homes-0', 'homes-0copy') })
        await r.fulfill({ json: all })
      })
      await page.route('**/catalog/homes-0copy*', async (r) => r.fulfill({ response: await r.fetch({ url: r.request().url().replace('0copy', '0') }) }))
      await visit(`${base}?page=catalog&data=homes`)
      const wait = page.waitForEvent('download')
      await page.getByRole('button', { name: /^Export all rows/ }).click()
      let text = ''
      for await (const part of await (await wait).createReadStream()) text += part
      const lines = text.trim().split('\r\n'), blank = lines.indexOf('')
      same(lines.length - (blank + 2), rows * 2, 'every row')
      check(/^Rows,/m.test(text) && /^Revision,/m.test(text) && /^Note,/m.test(text), 'coverage stated')
    } },
]
