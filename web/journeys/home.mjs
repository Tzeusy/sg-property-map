export default [
  { name: 'search opens a home by keyboard, and focus comes back', spec: ['REQ-property-map-explorer-011', 'REQ-property-map-explorer-015', 'REQ-property-map-explorer-007'], at: '',
    async run({ page, settle, detail, report, same, check }) {
      await page.keyboard.press('/')
      await page.keyboard.type('blk 101 sample lorong 1')
      await page.keyboard.press('Enter')
      await settle()
      same((await report()).selected.id, '101-sample-lor-1', 'opened')
      check(await page.evaluate(() => document.activeElement?.tagName) === 'H2', 'focus moves to the panel')
      check(/median of \d+ sales in 12 months/.test(await detail.innerText()), 'basis stated')
      check((await report()).map.homesDrawn > 0, 'map moved to homes')
      await page.getByRole('button', { name: 'Close home details' }).press('Enter')
      await settle()
      check(await page.evaluate(() => document.activeElement?.getAttribute('role')) === 'combobox', 'focus returns to the search')
    } },
  { name: 'closing a panel returns focus to where it was', spec: ['REQ-property-map-explorer-015'], at: '?at=1.336,103.853,14',
    async run({ page, settle, panel, press, check }) {
      const item = panel.locator('.homes button').nth(1), id = await item.getAttribute('data-home')
      await item.focus()
      await page.keyboard.press('Enter')
      await settle()
      await press('Close home details')
      check(await page.evaluate(() => document.activeElement?.getAttribute('data-home') ?? document.activeElement?.tagName) === id, 'focus', id)
    } },
  { name: 'evidence says when it is old, thin or missing', spec: ['REQ-property-map-explorer-007'], at: '?home=115-sample-lor-1',
    async run({ detail, visit, check }) {
      check(/in 36 months/.test(await detail.innerText()), 'longer window named')
      await visit('?home=the-oak')
      check(/Few sales, treat with care/.test(await detail.innerText()), 'thin')
      await visit('?home=114-sample-lor-1')
      const text = await detail.innerText()
      check(/No sales in the latest 36 months/.test(text) && !/\$0/.test(text), 'missing is not zero', text)
    } },
  { name: 'a home reads its transactions once, and recovers from a failure', spec: ['REQ-property-map-explorer-007', 'REQ-property-map-responsiveness-005'], at: '', ignore: ['/tx/', '500'],
    async run({ page, visit, detail, press, report, settle, check, same }) {
      let fail = true
      await page.route('**/tx/*', (r) => (fail ? r.fulfill({ status: 500 }) : r.continue()))
      await visit('?home=cedar-heights')
      const text = await detail.innerText()
      check(/could not be loaded/.test(text) && /\$1,/.test(text), 'headline stays', text)
      fail = false
      await press('Try again')
      check((await detail.getByRole('row').count()) > 1, 'rows appear')
      const n = (await report()).work.requests.home_transactions
      await press('Close home details')
      await page.goBack()
      await settle()
      same((await report()).work.requests.home_transactions, n, 'not asked again')
    } },
  { name: 'place details are straight-line estimates', spec: ['REQ-property-map-explorer-008'], at: '?home=cedar-heights',
    async run({ detail, check }) {
      const text = await detail.innerText()
      check(/station\n[\d.,]+ k?m/.test(text) && /Primary schools within 1 km/.test(text) && /Primary schools 1 to 2 km/.test(text), 'facts', text)
      check(/Straight-line estimates/.test(text) && /Confirm school bands/.test(text) && !/\bwalk/i.test(text), 'caveats', text)
    } },
  { name: 'a failed location is found but not placed', spec: ['REQ-property-map-explorer-017'], at: '?home=misplaced-residences&every=1',
    async run({ page, detail, report, check, visit }) {
      const text = await detail.innerText()
      check(/could not verify where/.test(text) && !/Primary schools/.test(text) && /\$1,/.test(text), 'explained', text)
      check(!(await page.evaluate(() => window.propertyMap.drawn().map((d) => d.id))).includes('misplaced-residences'), 'not drawn')
      check((await report()).selected.location === 'failed', 'reported')
      await visit('?home=204-sample-st-22')
      check(/approximate location/.test(await detail.innerText()), 'approximate is labelled')
    } },
  { name: 'names are shown as text, never run', spec: ['REQ-property-map-explorer-007'], at: '?by=price&home=o-brien-quoted-b-bold-b-cafe',
    async run({ page, detail, check }) {
      check((await detail.locator('h2 b').count()) === 0 && /<b>/i.test(await detail.locator('h2').innerText()), 'literal text')
      check((await page.locator('.map-tip b b').count()) === 0, 'tip')
    } },
  { name: 'priorities score homes and explain the score', spec: ['REQ-property-map-explorer-009'], at: '?at=1.336,103.853,14&home=cedar-heights',
    async run({ page, press, settle, report, detail, check }) {
      await press('Your match')
      check((await page.getByText(/nothing to score/).count()) === 1, 'empty state')
      const add = page.getByLabel('Add a priority')
      await add.selectOption({ index: 1 })
      await settle()
      const first = (await report()).selected.value
      await add.selectOption({ index: 2 })
      await settle()
      check(new RegExp(`Why it scores \\d+`).test(await detail.innerText()), 'explained')
      const total = Number(/Why it scores (\d+)/.exec(await detail.innerText())[1])
      check(String(total) === (await report()).selected.value, 'same score as the map', [total, first])
    } },
  { name: 'saved places stay private unless included', spec: ['REQ-property-map-explorer-009', 'REQ-property-map-explorer-013', 'REQ-property-map-explorer-018'], at: '?home=cedar-heights',
    async run({ page, press, report, check, same }) {
      await press('Score homes near here')
      same((await report()).savedPlaces, 1, 'saved')
      check(!/Cedar/.test(JSON.stringify((await report()).state)), 'the report holds a count only')
      check(!/places=/.test(page.url()), 'not in the address', page.url())
      await press('Share')
      await press('Leave them out')
      const plain = await page.evaluate(() => navigator.clipboard.readText())
      check(!/places=/.test(plain) && /private=1/.test(plain), 'left out', plain)
      await press('Share')
      await press('Include them')
      check(/places=/.test(await page.evaluate(() => navigator.clipboard.readText())), 'included on request')
      check(page.requests.every((u) => !/places=|private=/.test(u)), 'no request carries them')
    } },
  { name: 'homes compare in matching rows, up to four', spec: ['REQ-property-map-explorer-012'], at: '?compare=cedar-heights.115-sample-lor-1.the-oak.114-sample-lor-1&home=lumen-park',
    async run({ page, press, detail, check, same }) {
      await press('Compare', detail)
      check((await page.getByText(/compare four homes/).count()) === 1, 'limit explained')
      await press('View 4 side by side')
      const table = page.getByRole('table')
      same(await table.getByRole('columnheader').count(), 4, 'columns')
      const row = async (n) => (await table.getByRole('row', { name: new RegExp(`^${n}`) }).getByRole('cell').allInnerTexts())
      check((await row('Price per sq ft'))[3] === '–', 'missing is a dash', await row('Price per sq ft'))
      check((await row('Based on')).slice(0, 2).join('|').match(/12 months\|.*36 months/), 'periods', await row('Based on'))
      check((await page.getByText(/cover different periods/).count()) === 1, 'difference stated')
    } },
  { name: 'compare supports buy/rent, inline add, areas tab, unresolved IDs and private report address', spec: ['REQ-property-map-explorer-012', 'REQ-property-map-explorer-013', 'REQ-property-map-agent-interface-001'], at: '?page=compare&compare=cedar-heights.missing-home&places=Secret~1_33~103_85~50',
    async run({ page, press, report, settle, check, same }) {
      const r0 = await report()
      check(!/places=/.test(r0.address) && /private=1/.test(r0.address), 'report address omits private places', r0.address)
      check((await page.getByText(/Not found in the current data: missing-home/).count()) === 1, 'missing ID reported')
      await press('Remove missing')
      same((await report()).state.compare, ['cedar-heights'], 'missing ID removed')
      const add = page.getByRole('combobox', { name: 'Add a home to compare' })
      await add.fill('Lumen Park')
      await page.getByRole('option', { name: /Lumen Park/ }).first().click()
      await settle()
      same((await report()).state.compare, ['cedar-heights', 'lumen-park'], 'inline add worked')
      await press('Rent')
      same((await report()).state.ctx, 'rent', 'inline rent switch')
      await press('Areas')
      await settle()
      check((await page.getByRole('table').getByRole('row', { name: /^Homes/ }).count()) === 1, 'areas comparison rendered')
    } },
  { name: 'priorities presets, reversible place toggle, exact tx rows and nearby comps work together', spec: ['REQ-property-map-explorer-007', 'REQ-property-map-explorer-009', 'REQ-property-map-explorer-012'], at: '?at=1.336,103.853,14&home=cedar-heights',
    async run({ detail, press, report, check, same }) {
      const text = await detail.innerText()
      check(/\$1,679,317/.test(text) && /Comparable homes nearby/.test(text), 'exact price and comps shown', text)
      await press('Score homes near here', detail)
      same((await report()).savedPlaces, 1, 'place saved')
      await press('MRT & food')
      check(Object.keys((await report()).state.weights).length >= 2, 'preset applied')
      await press('Scoring near here', detail)
      same((await report()).savedPlaces, 0, 'place toggle reversible')
      await press('Clear priorities')
      same((await report()).state.weights, {}, 'priorities cleared')
      await press('Compare these', detail)
      const r = await report()
      same(r.state.page, 'compare', 'opened compare from nearby comps')
      check(r.state.compare.length >= 2 && r.state.compare[0] === 'cedar-heights', 'comps loaded', r.state.compare)
    } },
  { name: 'shortlist, saved views, privacy and sale-vs-rent history work end-to-end', spec: ['REQ-property-map-explorer-012', 'REQ-property-map-explorer-013', 'REQ-property-map-explorer-018'], at: '?at=1.336,103.853,14&home=cedar-heights',
    async run({ page, detail, press, report, settle, check, same }) {
      const text = await detail.innerText()
      check(/Remaining lease/.test(text), 'remaining lease fact shown', text)
      check(/Around this home \(straight-line distance\)/.test(text) && /SAMPLE HAWKER CENTRE 6/.test(text), 'live nearby amenities rendered', text)
      check(!page.requests.some((u) => /home-rent-slices/.test(u)), 'buy mode does not fetch home_rent_slices')
      await detail.getByText(/^Sale vs rent history/).click()
      const expanded = await detail.innerText()
      check(/Base 100 = 2024/.test(expanded) && /Implied yield/.test(expanded) && /typical rented size/.test(expanded), 'sale vs rent yield history rendered with rented size basis', expanded)

      await press('Save to shortlist', detail)
      await detail.getByLabel('Private note (local to this browser)').fill('Check quiet stack')
      await press('Score homes near here', detail)

      const rep = await report()
      check(!/Check quiet stack|places=/.test(page.url()), 'URL never leaks notes or places', page.url())
      check(!/Check quiet stack/.test(JSON.stringify(rep)), 'agent report never leaks private notes')

      await press('Shortlist (1)', detail)
      const tab = page.getByRole('button', { name: /^Shortlist & views/ })
      same(await tab.getAttribute('aria-pressed'), 'true', 'opened directly on shortlist tab')
      check((await page.getByLabel('Private note for Cedar Heights').inputValue()) === 'Check quiet stack', 'note persisted to shortlist tab')

      await page.getByLabel('Name for current map view').fill('D12 shortlist check')
      await press('Save current view')
      const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('spm.shortlist.v1') ?? '{}'))
      check(stored.version === 1 && stored.items?.length === 1 && stored.views?.length === 1, 'stored locally under versioned key', stored)
      check(!/places=/.test(stored.views[0].search), 'saved view strips private places', stored.views[0])

      // Verify restoring a saved view without want/look/flip preserves persisted spm.priorities and spm.colours.
      await page.evaluate(() => {
        localStorage.setItem('spm.priorities', JSON.stringify({ weights: { park: 75 }, places: [] }))
        localStorage.setItem('spm.colours', JSON.stringify({ look: 'heat', flip: true }))
      })

      await press('Compare up to 4')
      const cmp = await report()
      same(cmp.state.compare, ['cedar-heights'], 'compare populated from shortlist')

      await tab.click()
      await settle()
      await page.getByRole('button', { name: 'Restore view D12 shortlist check' }).click()
      await settle()
      same((await report()).state.page, 'map', 'saved view restored map')
      const persisted = await page.evaluate(() => [
        JSON.parse(localStorage.getItem('spm.priorities') ?? '{}'),
        JSON.parse(localStorage.getItem('spm.colours') ?? '{}'),
      ])
      same(persisted, [{ weights: { park: 75 }, places: [] }, { look: 'heat', flip: true }], 'restoreView leaves persisted priorities and colours untouched')

      // Switch to Rent mode and verify live home_rent_slices bedroom table renders.
      await press('Rent')
      const rentText = await detail.innerText()
      check(/Private rentals by bedroom/.test(rentText) && /4\+-bed/.test(rentText), 'live bedroom rental breakdown rendered in rent mode', rentText)
    } },
  { name: 'hover, focus and click on nearby items drop and clear map pins', spec: ['REQ-property-map-explorer-008', 'REQ-property-map-explorer-015'], at: '?at=1.336,103.853,14&home=cedar-heights',
    async run({ page, detail, press, report, check, same }) {
      const labels = page.locator('canvas.map-labels')
      await labels.waitFor({ state: 'attached', timeout: 5000 })
      const activePin = () => labels.getAttribute('data-pin')
      const paintedPixels = () => labels.evaluate((el) => {
        const ctx = el.getContext('2d')
        if (!ctx || !el.width || !el.height) return 0
        const data = ctx.getImageData(0, 0, el.width, el.height).data
        let n = 0
        for (let k = 3; k < data.length; k += 4) if (data[k] > 0) n++
        return n
      })
      same(await activePin(), null, 'no pin initially')
      same(await paintedPixels(), 0, 'label canvas starts clean at zoom 14')

      const beforeView = (await report()).state.view
      const stationBtn = detail.getByRole('button', { name: /Sample South.*station/ })
      await stationBtn.hover()
      same(await activePin(), 'Sample South station', 'hovering MRT station activates map pin')
      check((await paintedPixels()) > 100, 'pin, dashed connector and callout pill painted on canvas')
      same((await report()).state.view, beforeView, 'hover preview never moves the map')

      // Escape dismisses hover preview pin (WCAG 1.4.13) without closing HomePanel
      await page.keyboard.press('Escape')
      same(await activePin(), null, 'Escape clears hover-preview pin')
      same(await paintedPixels(), 0, 'canvas clears after Escape')
      check((await detail.locator('h2').count()) === 1, 'Escape keeps HomePanel open')

      await detail.locator('h2').hover()
      await stationBtn.hover()
      same(await activePin(), 'Sample South station', 're-hover restores preview pin')
      await detail.locator('h2').hover()
      same(await activePin(), null, 'mouseleave clears preview pin')
      same(await paintedPixels(), 0, 'canvas clears cleanly after mouseleave')

      // Expand named primary schools, test keyboard focus preview, pin school, then collapse <details>
      const schoolsSummary = detail.getByText(/^Named primary schools/)
      await schoolsSummary.click()
      const schoolBtn = detail.getByRole('button', { name: /SAMPLE PRIMARY SCHOOL 1/ })
      await schoolBtn.focus()
      same(await activePin(), 'SAMPLE PRIMARY SCHOOL 1', 'focusing primary school activates map pin')
      check((await paintedPixels()) > 100, 'primary school pin painted on canvas')
      await schoolBtn.click()
      same(await schoolBtn.getAttribute('aria-pressed'), 'true', 'clicked school marks aria-pressed')
      await schoolsSummary.click()
      same(await activePin(), null, 'collapsing Named primary schools clears pinned school')

      // Hover & sticky-click an amenity row, then verify Escape dismisses pinned state
      const hawkerBtn = detail.getByRole('button', { name: /Hawker centre: SAMPLE HAWKER CENTRE 6/ })
      await hawkerBtn.hover()
      same(await activePin(), 'Hawker centre: SAMPLE HAWKER CENTRE 6', 'hovering amenity activates pin')
      await hawkerBtn.click()
      same(await hawkerBtn.getAttribute('aria-pressed'), 'true', 'clicked row marks aria-pressed')
      await detail.locator('h2').hover()
      same(await activePin(), 'Hawker centre: SAMPLE HAWKER CENTRE 6', 'clicked pin stays sticky after mouseleave')
      await page.keyboard.press('Escape')
      same(await hawkerBtn.getAttribute('aria-pressed'), 'false', 'Escape clears pinned aria-pressed')
      same(await activePin(), null, 'Escape clears clicked pin')
      check((await detail.locator('h2').count()) === 1, 'Escape still keeps HomePanel open')

      // Re-pin and verify second click toggle still unpins cleanly
      await hawkerBtn.click()
      same(await hawkerBtn.getAttribute('aria-pressed'), 'true', 're-click pins again')
      await hawkerBtn.click()
      same(await hawkerBtn.getAttribute('aria-pressed'), 'false', 'second click unpins')
      same(await activePin(), null, 'unpin clears data-pin')

      // Comparable homes nearby preview pin on hover without breaking click-to-open
      const compBtn = detail.locator('.comps button.link').first()
      const compName = (await compBtn.innerText()).trim()
      await compBtn.hover()
      same(await activePin(), compName, 'hovering comparable home shows map pin')
      await detail.locator('h2').hover()
      same(await activePin(), null, 'leaving comparable clears pin')

      // Pin station then close HomePanel: closing must clear active pin
      await stationBtn.click()
      same(await activePin(), 'Sample South station', 'station pinned before close')
      await press('Close home details')
      same(await activePin(), null, 'closing HomePanel clears active pin')
    } },
]
