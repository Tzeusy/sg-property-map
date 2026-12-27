async function readDownload(downloadPromise) {
  const download = await downloadPromise
  const chunks = []
  for await (const part of await download.createReadStream()) chunks.push(Buffer.from(part))
  const buf = Buffer.concat(chunks)
  return { filename: download.suggestedFilename(), buf, text: buf.toString('utf8').replace(/^\ufeff/, '') }
}

const modalContrast = async ({ page, check }, label) => {
  const low = await page.evaluate(() => {
    const ctx = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
    const rgb = (c) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1); return [...ctx.getImageData(0, 0, 1, 1).data] }
    const lum = (c) => { const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 }); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
    const out = new Set()
    for (const e of document.querySelectorAll('.table-modal *, .table-actions *')) {
      if (!e.checkVisibility() || ![...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()) || e.matches(':disabled')) continue
      let p = e, bg = [0, 0, 0, 0]
      while (p && bg[3] < 250) { bg = rgb(getComputedStyle(p).backgroundColor); p = p.parentElement }
      const a = lum(rgb(getComputedStyle(e).color)), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
      if (ratio < 4.5) out.add(`${e.textContent.trim().slice(0, 30)} ${ratio.toFixed(2)}`)
    }
    return [...out]
  })
  check(!low.length, `${label} contrast`, low)
}

export default [
  { name: 'home table export and pop-out workbench filter, sort, summarize and isolate Escape', spec: ['REQ-property-map-explorer-007', 'REQ-property-map-explorer-015'], at: '?at=1.336,103.853,14&home=101-sample-lor-1',
    async run({ page, detail, report, visit, check, same }) {
      // Inline transactions table shows first 8 rows while Export downloads all 12 rows.
      await detail.getByRole('button', { name: 'Show more sales' }).waitFor({ timeout: 5000 })
      const inlineExport = detail.getByRole('button', { name: 'Export Sales as CSV' })
      const dlAll = readDownload(page.waitForEvent('download'))
      await inlineExport.click()
      const allCsv = await dlAll
      check(allCsv.buf[0] === 0xef && allCsv.buf[1] === 0xbb && allCsv.buf[2] === 0xbf, 'UTF-8 BOM present')
      check(allCsv.filename === '101-sample-lor-1-sales.csv', 'slugified filename', allCsv.filename)
      const allLines = allCsv.text.trim().split('\r\n'), allBlank = allLines.indexOf('')
      check(allBlank >= 5 && allLines[0] === 'Table,Sales' && allLines.some((l) => /^Context,/.test(l)) && allLines.some((l) => /^Source,/.test(l)) && allLines.some((l) => /^Revision,/.test(l)) && allLines.some((l) => l === 'Filters,None') && allLines.some((l) => l === 'Rows,12 of 12') && allLines.some((l) => /^Note,/.test(l)), 'provenance headers', allLines.slice(0, allBlank + 1))
      const dataRows = allLines.slice(allBlank + 2)
      same(dataRows.length, 12, 'inline export downloads all 12 transactions, not just first 8')
      check(/^\d{4}-\d{2},202\d,/.test(dataRows[0]), 'Month exported as ISO YYYY-MM', dataRows[0])

      // Open pop-out workbench via Pop out button.
      const popOut = detail.getByRole('button', { name: 'Pop out Sales' })
      await popOut.click()
      const modal = page.locator('dialog.table-modal')
      check(await modal.evaluate((d) => d.open), 'native dialog opened with showModal')
      check(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')) === 'Search Sales', 'search input focused on open')
      check(/Showing 12 of 12 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'summary strip shows total rows')
      check(/median \$/.test(await modal.locator('.table-modal-summary').innerText()), 'summary strip shows live medians')

      // Categorical filter + search + numeric range + sort all update rows & summary strip.
      await modal.getByLabel('Filter by Flat type').selectOption('5-room')
      check(/Showing 6 of 12 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'flat type filter narrows to 6 rows')

      await modal.getByLabel('Filter numeric column').selectOption({ label: 'Price' })
      await modal.getByLabel('Minimum Price').fill('$650,000')
      await modal.getByLabel('Maximum Price').fill('abc')
      same(await modal.getByLabel('Maximum Price').getAttribute('aria-invalid'), 'true', 'invalid max bound marked invalid')
      check(/Showing 4 of 12 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'numeric range narrows to 4 rows ignoring invalid max')

      // Hidden internal month integer (24318) must NOT match text search, while ISO YYYY-MM still matches.
      await modal.getByLabel('Search Sales').fill('243')
      check(/Showing 0 of 12 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'internal month integer is not searchable')

      await modal.getByLabel('Search Sales').fill('04-06')
      const summaryAfter = await modal.locator('.table-modal-summary').innerText()
      check(/Showing 1 of 12 rows/.test(summaryAfter), 'combined search narrows to 1 row', summaryAfter)

      // Clear search to test sorting on 4 rows, then export filtered subset (invalid "abc" must stay out of Filters provenance).
      await modal.getByLabel('Search Sales').fill('')
      const priceHeader = modal.getByRole('columnheader', { name: /^Price/ })
      await priceHeader.getByRole('button').click()
      same(await priceHeader.getAttribute('aria-sort'), 'descending', 'numeric column sorts descending first')
      const pricesDesc = await modal.locator('tbody tr td:nth-child(6)').allInnerTexts()
      const numsDesc = pricesDesc.map((s) => Number(s.replace(/[$,]/g, '')))
      check(numsDesc.length === 4 && numsDesc.every((v, k) => k === 0 || numsDesc[k - 1] >= v), 'descending numeric order', pricesDesc)

      const dlFiltered = readDownload(page.waitForEvent('download'))
      await modal.getByRole('button', { name: 'Export 4 rows' }).click()
      const filtCsv = await dlFiltered
      const filtLines = filtCsv.text.trim().split('\r\n'), filtBlank = filtLines.indexOf('')
      const filterLine = filtLines.find((l) => /^Filters,/.test(l)) ?? ''
      check(filtLines.some((l) => l === 'Rows,4 of 12') && /^Filters,.*Flat type: 5-room.*Price >= \$650,000/.test(filterLine) && !/abc/.test(filterLine), 'filtered provenance recorded without invalid bound', filtLines.slice(0, filtBlank + 1))
      same(filtLines.slice(filtBlank + 2).length, 4, 'modal export writes only filtered rows')

      // Escape closes ONLY the modal, keeps HomePanel open, and restores focus to Pop out button.
      await page.keyboard.press('Escape')
      same(await modal.count(), 0, 'modal closed on Escape')
      same((await report()).selected?.id, '101-sample-lor-1', 'HomePanel stayed open after Escape')
      same(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')), 'Pop out Sales', 'focus restored to Pop out button')

      // Direct native dialog.close() keeps React open state synchronized.
      await popOut.click()
      await modal.waitFor({ state: 'visible' })
      await modal.evaluate((d) => d.close())
      await modal.waitFor({ state: 'detached', timeout: 3000 })
      same(await modal.count(), 0, 'direct native dialog.close() unmounts modal cleanly')
      same(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')), 'Pop out Sales', 'focus restored after native close')

      // Switching spec schema/identity (Rent -> Buy via history) while modal stays open resets stale filters cleanly.
      await visit('?at=1.336,103.853,14&home=101-sample-lor-1')
      await page.getByRole('button', { name: 'Rent', exact: true }).click()
      await detail.getByRole('button', { name: 'Pop out Rentals' }).click()
      await modal.waitFor({ state: 'visible' })
      await modal.getByLabel('Search Rentals').fill('5-room')
      check(/Showing 3 of 6 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'rental modal filtered before context switch')
      await page.evaluate(() => {
        const u = new URL(location.href)
        u.searchParams.delete('for')
        history.pushState(null, '', u)
        window.dispatchEvent(new PopStateEvent('popstate'))
      })
      await modal.getByRole('heading', { name: 'Sales' }).waitFor({ timeout: 5000 })
      same(await modal.getByLabel('Search Sales').inputValue(), '', 'stale search reset on spec schema change')
      check(/Showing 12 of 12 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'all sales rows shown after spec schema change')
      await page.keyboard.press('Escape')

      // Verify open-ended rental band honesty (PSF withheld, Size basis included).
      await visit('?for=rent&home=skyline-one')
      const dlRent = readDownload(page.waitForEvent('download'))
      await detail.getByRole('button', { name: 'Export Rentals as CSV' }).click()
      const rentCsv = await dlRent
      const rentLines = rentCsv.text.trim().split('\r\n'), rentBlank = rentLines.indexOf('')
      check(rentLines[rentBlank + 1].includes('Size basis'), 'Size basis column present for banded rentals', rentLines[rentBlank + 1])
      check(rentLines[rentBlank + 2].includes('open-ended lower bound') && rentLines[rentBlank + 2].endsWith(','), 'open-ended rental withholds PSF', rentLines[rentBlank + 2])
    } },

  { name: 'pop-out table workbench meets contrast in light and dark themes', spec: ['REQ-property-map-explorer-015'], at: '?at=1.336,103.853,14&home=101-sample-lor-1',
    async run({ page, detail, press, check }) {
      await detail.getByRole('button', { name: 'Pop out Sales' }).click()
      await page.locator('dialog.table-modal').waitFor({ state: 'visible' })
      await modalContrast({ page, check }, 'light modal')
      await page.keyboard.press('Escape')

      await press('Dark')
      await detail.getByRole('button', { name: 'Pop out Sales' }).click()
      await page.locator('dialog.table-modal').waitFor({ state: 'visible' })
      await modalContrast({ page, check }, 'dark modal')
      await page.keyboard.press('Escape')
    } },

  { name: 'pop-out table workbench fits 360px phones with 44px touch targets', spec: ['REQ-property-map-explorer-016'], size: 'narrow', at: '?at=1.336,103.853,14&home=101-sample-lor-1',
    async run({ page, detail, check }) {
      const popOut = detail.getByRole('button', { name: 'Pop out Sales' })
      await popOut.scrollIntoViewIfNeeded()
      const inlineIssues = await page.evaluate(() => {
        const out = []
        for (const e of document.querySelectorAll('.table-actions button')) {
          const b = e.getBoundingClientRect()
          if (b.width < 43.5 || b.height < 43.5) out.push(`inline ${e.ariaLabel} ${b.width}x${b.height}`)
          if (b.left < -0.5 || b.right > innerWidth + 0.5) out.push(`inline ${e.ariaLabel} off-screen`)
        }
        return out
      })
      check(!inlineIssues.length, 'inline mobile buttons', inlineIssues)

      await popOut.click()
      await page.locator('dialog.table-modal').waitFor({ state: 'visible' })
      const modalIssues = await page.evaluate(() => {
        const out = []
        const dialog = document.querySelector('dialog.table-modal')
        const db = dialog.getBoundingClientRect()
        if (db.left < -0.5 || db.right > innerWidth + 0.5) out.push(`dialog overflows width: ${db.width}`)
        for (const e of dialog.querySelectorAll('button, input, select')) {
          if (e.matches(':disabled')) continue
          const b = e.getBoundingClientRect()
          if (!b.width) continue
          if (b.width < 43.5 || b.height < 43.5) out.push(`${e.ariaLabel || e.textContent.trim()} ${b.width.toFixed(1)}x${b.height.toFixed(1)}`)
          if (e.matches('input, select')) {
            const fs = Number.parseFloat(getComputedStyle(e).fontSize)
            if (fs < 16) out.push(`font-size ${fs}px on ${e.ariaLabel}`)
          }
          if (!e.closest('.scroll') && (b.left < db.left - 1 || b.right > db.right + 1)) out.push(`${e.ariaLabel || e.textContent.trim()} overflows dialog`)
        }
        if (document.documentElement.scrollWidth > innerWidth) out.push('page scrolls sideways')
        return out
      })
      check(!modalIssues.length, 'mobile modal controls', modalIssues)
      await page.keyboard.press('Escape')
    } },

  { name: 'compare, shortlist and catalog tables support pop-out and export cleanly', spec: ['REQ-property-map-explorer-012', 'REQ-property-map-data-catalog-002'], at: '?page=compare&compare=cedar-heights.lumen-park',
    async run({ page, press, visit, detail, check, same }) {
      // Compare Homes CSV export.
      const dlHomes = readDownload(page.waitForEvent('download'))
      await page.getByRole('button', { name: 'Export Homes comparison as CSV' }).click()
      const homesCsv = await dlHomes
      check(homesCsv.text.includes('Table,Homes comparison') && homesCsv.text.includes('Metric,Cedar Heights,Lumen Park'), 'homes comparison CSV', homesCsv.text.slice(0, 300))

      // Compare Place signals pop-out + numeric sort + summary chips + Escape focus restoration.
      await page.getByText(/^Place signals/).click()
      const sigPop = page.getByRole('button', { name: 'Pop out Place signals' })
      await sigPop.click()
      const modal = page.locator('dialog.table-modal')
      await modal.waitFor({ state: 'visible' })
      const chHeader = modal.getByRole('columnheader', { name: /^Cedar Heights/ })
      await chHeader.getByRole('button').click()
      same(await chHeader.getAttribute('aria-sort'), 'descending', 'place signals sorted descending')
      check(/\/100/.test(await modal.locator('.table-modal-summary').innerText()), 'signals median summary shown')
      await page.keyboard.press('Escape')
      same(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')), 'Pop out Place signals', 'focus returned to signals pop-out')

      // Compare Areas export.
      await press('Areas')
      const dlAreas = readDownload(page.waitForEvent('download'))
      await page.getByRole('button', { name: 'Export Areas comparison as CSV' }).click()
      const areasCsv = await dlAreas
      check(areasCsv.text.includes('Table,Areas comparison'), 'areas comparison CSV', areasCsv.text.slice(0, 220))

      // Shortlist table pop-out, cross-tab dropped-option pruning & CSV with local privacy note.
      await visit('?home=cedar-heights')
      await press('Save to shortlist', detail)
      await detail.getByLabel('Private note (local to this browser)').fill('Quiet facing')
      await visit('?home=101-sample-lor-1')
      await press('Save to shortlist', detail)
      await press('Shortlist (2)', detail)

      await page.getByRole('button', { name: 'Pop out Shortlisted homes' }).click()
      await modal.waitFor({ state: 'visible' })
      await modal.getByLabel('Filter by Area').selectOption('Toa Payoh')
      check(/Showing 1 of 2 rows/.test(await modal.locator('.table-modal-summary').innerText()), 'shortlist area filter narrowed to 1 row')
      // Simulate another browser tab removing 101-sample-lor-1 via storage event while modal stays open.
      await page.evaluate(() => {
        const cur = JSON.parse(localStorage.getItem('spm.shortlist.v1') ?? '{}')
        cur.items = cur.items.filter((x) => x.id !== '101-sample-lor-1')
        localStorage.setItem('spm.shortlist.v1', JSON.stringify(cur))
        window.dispatchEvent(new StorageEvent('storage', { key: 'spm.shortlist.v1' }))
      })
      await modal.getByText(/Showing 1 of 1 row/).waitFor({ timeout: 3000 })
      check((await modal.locator('tbody').innerText()).includes('Cedar Heights'), 'stale category option pruned on cross-tab update so remaining row is not hidden')
      await page.keyboard.press('Escape')

      const dlShortlist = readDownload(page.waitForEvent('download'))
      await page.getByRole('button', { name: 'Export Shortlisted homes as CSV' }).click()
      const shortlistCsv = await dlShortlist
      check(shortlistCsv.text.includes('Table,Shortlisted homes') && shortlistCsv.text.includes('Quiet facing') && /never uploaded/i.test(shortlistCsv.text), 'shortlist CSV includes note and privacy disclosure', shortlistCsv.text)

      // Complete Catalog pop-out dynamically labels & exports ONLY the modal's filtered and sorted rows.
      await visit('?page=catalog&data=homes')
      await page.getByRole('button', { name: 'Pop out Home Figures' }).click()
      await modal.waitFor({ state: 'visible' })
      await modal.getByLabel('Search Home Figures').fill('sample lor')
      const summaryText = await modal.locator('.table-modal-summary').innerText()
      const matched = Number(/Showing (\d+) of (\d+)/.exec(summaryText)?.[1] ?? 0)
      const total = Number(/Showing (\d+) of (\d+)/.exec(summaryText)?.[2] ?? 0)
      check(matched > 0 && matched < total, 'catalog modal filtered subset', summaryText)
      const catExportBtn = modal.locator('.table-modal-export')
      check((await catExportBtn.innerText()).includes(`Export ${matched} rows`), 'complete catalog button tracks filtered row count', await catExportBtn.innerText())
      const dlCat = readDownload(page.waitForEvent('download'))
      await catExportBtn.click()
      const catCsv = await dlCat
      const catLines = catCsv.text.trim().split('\r\n'), catBlank = catLines.indexOf('')
      check(catCsv.filename === 'homes.csv' && catCsv.text.includes('Dataset,Home Figures') && catLines.some((l) => new RegExp(`^Rows,"?${matched} of ${total}\\b`).test(l) && l.includes('sample lor')), 'catalog modal exports filtered subset with provenance', catLines.slice(0, catBlank + 1))
      same(catLines.slice(catBlank + 2).length, matched, 'catalog modal export row count matches filtered view')
      await page.keyboard.press('Escape')
    } },

  { name: 'catalog partial pop-out refreshes on loadAll, preserves notes, and surfaces export failure', spec: ['REQ-property-map-data-catalog-002'], ignore: ['500', 'homes-0copy'],
    async run({ page, base, visit, check, same }) {
      let pageRows = 0
      let failExtraPage = true
      await page.route('**/catalog.json.gz', async (r) => {
        const c = await (await r.fetch()).body(), { gunzipSync } = await import('node:zlib'), all = JSON.parse(gunzipSync(c))
        const d = all.datasets.find((x) => x.id === 'homes')
        pageRows = d.row_count
        d.row_count = pageRows * 2
        d.note = 'Dataset methodology caveat.'
        d.pages.push({ ...d.pages[0], path: d.pages[0].path.replace('homes-0', 'homes-0copy') })
        await r.fulfill({ json: all })
      })
      await page.route('**/catalog/homes-0copy*', async (r) => {
        if (failExtraPage) return r.fulfill({ status: 500 })
        return r.fulfill({ response: await r.fetch({ url: r.request().url().replace('0copy', '0') }) })
      })

      await visit(`${base}?page=catalog&data=homes`)
      await page.getByLabel(/^Search Home/).fill('sample')
      await page.getByRole('button', { name: 'Pop out Home Figures' }).click()
      const modal = page.locator('dialog.table-modal')
      await modal.waitFor({ state: 'visible' })

      // Finding 4: Both dataset note AND partial-load caveat appear in modal footer.
      const footText = await modal.locator('.table-modal-foot').innerText()
      check(footText.includes('Dataset methodology caveat.') && footText.includes(`newest ${pageRows} of ${pageRows * 2}`), 'both dataset note and partial caveat preserved', footText)

      // Finding 1: Truthful "matching" wording on unfiltered partial export button.
      const exportBtn = modal.locator('.table-modal-export')
      check(/^Export all matching rows \(/.test((await exportBtn.innerText()).trim()), 'partial search export wording includes matching', await exportBtn.innerText())

      // Finding 1: Modal-local filter switches button to explicit "filtered loaded rows" and exports loaded subset cleanly.
      await modal.getByLabel('Search Home Figures').fill('101')
      const loadedFilteredText = await modal.locator('.table-modal-summary').innerText()
      const loadedMatch = Number(/Showing (\d+) of (\d+)/.exec(loadedFilteredText)?.[1] ?? 0)
      const loadedPageCount = Number(/Showing (\d+) of (\d+)/.exec(loadedFilteredText)?.[2] ?? 0)
      check(loadedMatch > 0 && loadedMatch < loadedPageCount, 'modal filter narrowed partial loaded rows', loadedFilteredText)
      check(/filtered loaded rows?$/.test((await exportBtn.innerText()).trim()), 'filtered partial export clearly labelled as loaded rows', await exportBtn.innerText())
      const dlPartialFiltered = readDownload(page.waitForEvent('download'))
      await exportBtn.click()
      const partialCsv = await dlPartialFiltered
      const pLines = partialCsv.text.trim().split('\r\n'), pBlank = pLines.indexOf('')
      same(pLines.slice(pBlank + 2).length, loadedMatch, 'partial filtered export writes exact filtered loaded rows')
      check(pLines.slice(0, pBlank).some((l) => /loaded rows only/.test(l)), 'partial filtered provenance discloses loaded rows only', pLines.slice(0, pBlank))

      // Finding 1: Failed loadAll surfaces visible error instead of false success status.
      await modal.getByRole('button', { name: 'Reset table filters' }).click()
      await exportBtn.click()
      await modal.getByText('Export could not be completed.').waitFor({ timeout: 5000 })

      // Finding 1: Successful loadAll exports ALL pages AND refreshes open modal live (no stale page-1 rows).
      failExtraPage = false
      const dlAll = readDownload(page.waitForEvent('download'))
      await exportBtn.click()
      const fullCsv = await dlAll
      const fLines = fullCsv.text.trim().split('\r\n'), fBlank = fLines.indexOf('')
      same(fLines.slice(fBlank + 2).length, loadedPageCount * 2, 'full export includes all pages matching inline query')
      await modal.getByText(new RegExp(`Showing ${loadedPageCount * 2} of ${loadedPageCount * 2} rows`)).waitFor({ timeout: 5000 })
      check((await exportBtn.innerText()).includes(`Export ${loadedPageCount * 2} rows`), 'open modal refreshed to complete dataset rows', await exportBtn.innerText())
      await page.keyboard.press('Escape')
    } },
]
