export default [
  {
    name: 'core everyday facilities menu lazy-loads, renders compact desktop popover, handles clicks over homes and clears',
    spec: ['REQ-property-map-responsiveness-004', 'REQ-property-map-explorer-015'],
    at: '',
    async run({ page, report, settle, check, same }) {
      check(!page.requests.some((u) => /nearby-amenities|primary-schools|FacilitiesMenu/.test(u)), 'no facility code or data fetched at startup')
      const facBtn = page.getByRole('button', { name: /^Facilities/ })
      await facBtn.click()
      const menu = page.getByRole('region', { name: 'Facilities on map' })
      await menu.waitFor({ timeout: 5000 })
      same(await facBtn.getAttribute('aria-expanded'), 'true', 'facilities button expanded')
      const menuBox = await menu.boundingBox()
      check(menuBox != null && menuBox.width >= 200 && menuBox.width <= 280, 'desktop facilities popover stays compact', menuBox)
      check(!page.requests.some((u) => /nearby-amenities|primary-schools/.test(u)), 'opening menu fetches no facility data until toggled')

      await menu.getByLabel(/^Supermarkets/).check()
      await settle()
      check(page.requests.some((u) => /nearby-amenities/.test(u)), 'nearby_amenities fetched lazily on toggle')
      check(!page.requests.some((u) => /primary-schools/.test(u)), 'primary_schools not fetched yet')
      await menu.getByText('Supermarkets (1)').waitFor({ timeout: 3000 })
      same(await facBtn.innerText(), 'Facilities (1)', 'active category badge updates')
      same(await page.locator('.map').getAttribute('data-facilities'), '1', 'supermarket plotted on map')

      await menu.getByLabel(/^Primary schools/).check()
      await settle()
      check(page.requests.some((u) => /primary-schools/.test(u)), 'primary_schools fetched lazily on toggle')
      await menu.getByText('Primary schools (2)').waitFor({ timeout: 3000 })
      same(await facBtn.innerText(), 'Facilities (2)', 'badge counts both categories')
      same(await page.locator('.map').getAttribute('data-facilities'), '3', 'supermarket and schools plotted on map')

      await page.keyboard.press('Escape')
      await menu.waitFor({ state: 'hidden', timeout: 3000 })
      same(await facBtn.getAttribute('aria-expanded'), 'false', 'Escape closes menu')
      check(await page.evaluate(() => document.activeElement?.textContent?.trim()) === 'Facilities (2)', 'Escape restores focus to Facilities button')
      same(await page.locator('.map').getAttribute('data-facilities'), '3', 'active facility overlays stay on map after closing menu')

      // Center on SAMPLE SUPERMARKET 8 (1.3418, 103.859) and hover its rendered icon to verify tooltip.
      const box = page.viewportSize()
      await page.evaluate(() => {
        history.pushState(null, '', '/?at=1.3418,103.859,14')
        dispatchEvent(new PopStateEvent('popstate'))
      })
      await settle()
      await page.mouse.move((340 + box.width) / 2, box.height / 2)
      await page.locator('.map-tip').getByText('Supermarket · SAMPLE SUPERMARKET 8').waitFor({ timeout: 3000 })

      // Clicking SAMPLE PRIMARY SCHOOL 15 (1.3516, 103.855, 56 m from Kite Hill) must show its tooltip and NOT open Kite Hill.
      await page.evaluate(() => {
        history.pushState(null, '', '/?at=1.3516,103.855,13.5')
        dispatchEvent(new PopStateEvent('popstate'))
      })
      await settle()
      await page.mouse.click((340 + box.width) / 2, box.height / 2)
      await page.locator('.map-tip').getByText('Primary school · SAMPLE PRIMARY SCHOOL 15').waitFor({ timeout: 3000 })
      await settle()
      same((await report()).selected, null, 'clicking a facility icon near a home does not open the home underneath')

      const reqsBeforeReopen = page.requests.length
      await facBtn.click()
      await menu.waitFor({ timeout: 3000 })
      await menu.getByText('Supermarkets (1)').waitFor({ timeout: 3000 })
      same(page.requests.length, reqsBeforeReopen, 'reopening menu reuses cached data')
      await menu.getByRole('button', { name: 'Clear all' }).click()
      await settle()
      same(await facBtn.innerText(), 'Facilities', 'badge cleared')
      same(await page.locator('.map').getAttribute('data-facilities'), '0', 'map overlays cleared')
      check((await report()).status === 'settled', 'settled after clearing facilities')
    },
  },
  {
    name: 'closing FacilitiesMenu during delayed fetch still populates overlays and failed fetch retries cleanly',
    spec: ['REQ-property-map-responsiveness-004', 'REQ-property-map-explorer-015'],
    at: '',
    ignore: ['nearby-amenities', '500'],
    async run({ page, visit, settle, check, same }) {
      let releaseFetch
      const gate = new Promise((resolve) => { releaseFetch = resolve })
      let sawFetch
      const fetchStarted = new Promise((resolve) => { sawFetch = resolve })
      await page.route('**/nearby-amenities*', async (route) => {
        sawFetch()
        await gate
        await route.continue()
      })

      const facBtn = page.getByRole('button', { name: /^Facilities/ })
      await facBtn.click()
      const menu = page.getByRole('region', { name: 'Facilities on map' })
      await menu.waitFor({ timeout: 5000 })
      await menu.getByLabel(/^Supermarkets/).check()
      await fetchStarted
      // Close menu while fetch is still in flight; overlays must still appear once settled.
      await page.keyboard.press('Escape')
      await menu.waitFor({ state: 'detached', timeout: 3000 })
      same(await facBtn.getAttribute('aria-expanded'), 'false', 'menu closed while fetch in flight')
      releaseFetch()
      await settle()
      same(await facBtn.innerText(), 'Facilities (1)', 'active count preserved')
      same(await page.locator('.map').getAttribute('data-facilities'), '1', 'in-flight facility fetch populates map after menu closes')

      // Failed facility fetch surfaces an error and retries cleanly when retried.
      await page.unroute('**/nearby-amenities*')
      let fail = true
      await page.route('**/nearby-amenities*', (route) => (fail ? route.fulfill({ status: 500 }) : route.continue()))
      await visit('')
      await page.getByRole('button', { name: /^Facilities/ }).click()
      const menu2 = page.getByRole('region', { name: 'Facilities on map' })
      await menu2.waitFor({ timeout: 5000 })
      await menu2.getByLabel(/^Supermarkets/).check()
      await settle()
      await menu2.getByText(/Nearby facilities could not be loaded/).waitFor({ timeout: 3000 })
      same(await page.locator('.map').getAttribute('data-facilities'), '0', 'no markers while failed')
      fail = false
      await menu2.getByRole('button', { name: 'Retry facilities' }).click()
      await settle()
      same(await menu2.getByText(/Nearby facilities could not be loaded/).count(), 0, 'error clears after retry')
      check(Number(await page.locator('.map').getAttribute('data-facilities')) === 1, 'markers appear after retry')
    },
  },
  {
    name: 'Locate button fits 1 km ring on desktop, coexists with pin-drops, survives theme restyle and clears',
    spec: ['REQ-property-map-explorer-008', 'REQ-property-map-explorer-015'],
    at: '?at=1.336,103.853,14&home=110-sample-lor-1',
    async run({ page, detail, press, report, settle, check, same }) {
      const fitWarnings = []
      page.on('console', (m) => { if (/cannot fit/i.test(m.text())) fitWarnings.push(m.text()) })

      const ddWrap = await detail.locator('.lines dd').first().evaluate((el) => getComputedStyle(el).whiteSpace)
      same(ddWrap, 'nowrap', 'distance values never wrap onto two lines')

      // Test at 1200x800 (just above wide-panel threshold) to ensure covered() padding is not double-counted.
      await page.setViewportSize({ width: 1200, height: 800 })
      await page.waitForTimeout(150)
      await settle()

      const locateBtn = detail.getByRole('button', { name: 'Locate', exact: true })
      await locateBtn.click()
      await settle()
      const activeBtn = detail.getByRole('button', { name: 'Locating 1 km', exact: true })
      same(await activeBtn.getAttribute('aria-pressed'), 'true', 'Locate toggled active')
      await detail.getByText('Showing 6 facilities within 1 km').waitFor({ timeout: 3000 })

      const fitted = (await report()).state.view
      check(fitted.zoom > 12.2 && fitted.zoom <= 15.3 && Math.abs(fitted.lat - 1.3351) < 0.01 && Math.abs(fitted.lon - 103.8534) < 0.01, '1200x800 map fits cleanly above AREA_MAX around 1 km locate radius', fitted)
      same(fitWarnings, [], 'no MapLibre cannot-fit warnings on desktop')

      const onAttrs = await page.locator('.map').evaluate((el) => ({
        ring: el.dataset.locateRing,
        locate: Number(el.dataset.locate),
        facilities: Number(el.dataset.facilities),
      }))
      same(onAttrs, { ring: '1', locate: 6, facilities: 6 }, '1 km ring and 6 nearby facilities drawn')

      // Hovering an Around-it pin-drop row coexists cleanly with Locate without clobbering the ring.
      await detail.locator('.pin-row').first().hover()
      check(Boolean(await page.locator('canvas.map-labels').getAttribute('data-pin')), 'pin-drop overlay active alongside Locate')
      same(await page.locator('.map').getAttribute('data-locate-ring'), '1', 'Locate ring preserved during pin-drop hover')

      // Switching theme re-registers facility icons and preserves the locate ring & markers.
      await press('Dark')
      same(await page.locator('.map').getAttribute('data-locate-ring'), '1', 'ring survives theme restyle')
      same(await page.locator('.map').getAttribute('data-facilities'), '6', 'facility markers survive theme restyle')

      await activeBtn.click()
      await settle()
      same(await detail.getByRole('button', { name: 'Locate', exact: true }).getAttribute('aria-pressed'), 'false', 'Locate toggled off')
      same(await page.locator('.map').getAttribute('data-locate-ring'), '0', 'ring cleared on toggle off')
      same(await page.locator('.map').getAttribute('data-locate'), '0', 'locate icons cleared on toggle off')

      await detail.getByRole('button', { name: 'Locate', exact: true }).click()
      await settle()
      same(await page.locator('.map').getAttribute('data-locate-ring'), '1', 'ring re-enabled')
      await press('Close home details')
      same(await page.locator('.map').getAttribute('data-locate-ring'), '0', 'ring cleared when HomePanel closes')
      same(await page.locator('.map').getAttribute('data-locate'), '0', 'locate icons cleared when HomePanel closes')
    },
  },
  {
    name: 'mobile Locate fits 1 km ring without padding overflow and Facilities menu fits viewport with HomePanel open',
    spec: ['REQ-property-map-explorer-008', 'REQ-property-map-explorer-016'],
    size: 'phone',
    at: '?at=1.36,103.82,11.5&home=110-sample-lor-1',
    async run({ page, detail, report, settle, check, same }) {
      const fitWarnings = []
      page.on('console', (m) => { if (/cannot fit/i.test(m.text())) fitWarnings.push(m.text()) })

      // With data-home active on phone (390x844), Facilities menu and its Close button must remain inside [0, 390].
      const facBtn = page.getByRole('button', { name: /^Facilities/ })
      await facBtn.click()
      const menu = page.getByRole('region', { name: 'Facilities on map' })
      await menu.waitFor({ timeout: 5000 })
      const menuBox = await menu.boundingBox()
      const closeBtn = menu.getByRole('button', { name: 'Close facilities menu' })
      const closeBox = await closeBtn.boundingBox()
      const scrollW = await page.evaluate(() => document.documentElement.scrollWidth)
      check(menuBox != null && menuBox.x >= 0 && menuBox.x + menuBox.width <= 390.5, 'mobile facilities menu stays inside [0, 390]', menuBox)
      check(closeBox != null && closeBox.x >= 0 && closeBox.x + closeBox.width <= 390.5 && closeBox.width >= 43.5 && closeBox.height >= 43.5, 'mobile close button fits viewport and 44px touch target', closeBox)
      check(scrollW <= 390, 'no sideways scroll on phone', scrollW)
      await closeBtn.click()
      await menu.waitFor({ state: 'detached', timeout: 3000 })

      // Clicking Locate on phone must actually move & fit the 1 km radius without MapLibre padding overflow warnings.
      const before = (await report()).state.view
      await detail.getByRole('button', { name: 'Locate', exact: true }).click()
      await settle()
      const after = (await report()).state.view
      same(fitWarnings, [], 'no MapLibre cannot-fit warnings on mobile')
      check(Math.abs(after.lat - 1.3351) < 0.01 && Math.abs(after.lon - 103.8534) < 0.01, 'mobile map moved to 1 km locate center', { before, after })
      check(after.zoom > 12.2 && after.zoom <= 15.3, 'mobile Locate zoomed cleanly to 1 km radius', after)
      same(await page.locator('.map').getAttribute('data-locate-ring'), '1', 'mobile locate ring active')
      same(await page.locator('.map').getAttribute('data-locate'), '6', 'mobile locate facilities active')
    },
  },
  {
    name: 'very faint deep-zoom hex heatmap stays visible and non-interactive past AREA_MAX',
    spec: ['REQ-property-map-explorer-001', 'REQ-property-map-responsiveness-005'],
    at: '?at=1.336,103.853,13.5',
    async run({ page, report, visit, settle, check, same }) {
      const r1 = await report()
      same(r1.map.areasDrawn, 0, 'areasDrawn stays empty above AREA_MAX')
      check(r1.map.homesDrawn > 0, 'homes drawn at z=13.5', r1.map)
      const z13 = await page.locator('.map').evaluate((el) => ({
        opacity: Number(el.dataset.hexOpacity),
        cells: Number(el.dataset.hexCells),
      }))
      check(z13.cells > 0 && z13.opacity > 0 && z13.opacity <= 0.22, 'faint hex wash active at z=13.5', z13)

      // Hovering empty ground at deep zoom must never trigger an interactive area tooltip.
      await page.mouse.move(460, 140)
      await page.waitForTimeout(100)
      const tipText = await page.locator('.map-tip').evaluate((el) => (el.hidden ? '' : el.textContent ?? ''))
      check(!/homes?: \d+ HDB/.test(tipText), 'deep-zoom hexes are strictly non-interactive', tipText)

      await visit('?at=1.3535,103.848,15.5')
      const r2 = await report()
      same(r2.map.areasDrawn, 0, 'areasDrawn stays empty at z=15.5')
      const shapes = await page.evaluate(() => window.propertyMap.drawn())
      check(shapes.some((d) => d.shape === 'building'), '3D buildings drawn at z=15.5', shapes.slice(0, 5))
      const z15 = await page.locator('.map').evaluate((el) => ({
        opacity: Number(el.dataset.hexOpacity),
        cells: Number(el.dataset.hexCells),
      }))
      check(z15.cells > 0 && z15.opacity > 0 && z15.opacity <= 0.16, 'whisper-faint hex wash active at z=15.5', z15)

      // Clicking a home still works seamlessly over faint hexes.
      await page.getByRole('region', { name: 'Explore homes' }).locator('.homes button').first().click()
      await settle()
      check((await report()).selected !== null, 'homes remain interactive over faint hexes')
    },
  },
]
