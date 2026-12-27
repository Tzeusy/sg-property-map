const KEPT = ['Train Stations', 'Train Lines', 'Expressways and Major Roads', 'Bus Stops', 'Hawker Centres', 'Shopping Malls', 'Supermarkets', 'Primary Schools', 'Secondary Schools', 'Junior Colleges', 'Preschools', 'Childcare Centres', 'Hospitals', 'Police Stations', 'Parks', 'Sports Facilities', 'HDB Buildings', 'Private Properties', 'HDB Resale', 'HDB Rentals']
const GROUPS = ['Public Transport and Roads', 'Amenities', 'Education', 'Health and Safety', 'Recreation', 'Residential', 'Market Data', 'Map Background']

export default [
  { name: 'the catalog keeps every dataset and defines its fields', spec: ['REQ-property-map-data-catalog-001', 'REQ-property-map-data-catalog-003'], at: '?page=catalog', live: true,
    async run({ page, check, same, settle }) {
      const nav = page.getByRole('navigation', { name: 'Datasets' })
      same(await nav.getByRole('heading').allInnerTexts(), GROUPS, 'groups')
      const labels = (await nav.getByRole('button').allInnerTexts()).map((t) => t.split('\n')[0])
      check(labels.length >= 22 && KEPT.every((k) => labels.includes(k)), 'datasets', KEPT.filter((k) => !labels.includes(k)))
      await nav.getByRole('button', { name: /^HDB Resale/ }).click()
      await settle()
      await page.getByText('What each field means').click()
      const text = await page.getByRole('article').innerText()
      check(/Source: /.test(text) && /Data to|Date not published/.test(text) && /Calculated\./.test(text), 'source, date and derived fields', text.slice(0, 600))
    } },
  { name: 'a dataset opens directly without the map', spec: ['REQ-property-map-data-catalog-004'], at: '?page=catalog&data=primary_schools',
    async run({ page, report, check, same }) {
      check((await page.getByRole('row').count()) > 1, 'rows')
      same((await report()).map.status, 'waiting', 'map not started')
      check(!page.requests.some((u) => /engine|pmtiles/.test(u)), 'no map code')
    } },
  { name: 'show on map and back returns to the same rows', spec: ['REQ-property-map-data-catalog-004', 'REQ-property-map-data-catalog-002'], at: '?page=catalog&data=homes',
    async run({ page, settle, report, check, same }) {
      const search = page.getByLabel(/^Search Home/)
      await search.fill('sample lor')
      await page.getByRole('columnheader').first().getByRole('button').click()
      const rows = await page.getByRole('row').allInnerTexts()
      await page.getByRole('button', { name: 'Show on map' }).nth(3).click()
      await settle()
      const r = await report()
      check(r.state.page === 'map' && r.selected && r.map.status === 'ready' && r.map.size[1] > 300, 'on the map', r)
      await page.goBack()
      await settle()
      same([await search.inputValue(), await page.getByRole('row').allInnerTexts()], ['sample lor', rows], 'same search, order and rows')
    } },
  { name: 'export holds every matching row with its source', spec: ['REQ-property-map-data-catalog-002'], at: '?page=catalog&data=homes',
    async run({ page, check, same }) {
      await page.getByLabel(/^Search Home/).fill('sample')
      const wait = page.waitForEvent('download')
      const button = page.getByRole('button', { name: /^Export \d+ rows$/ }), n = Number(/\d+/.exec(await button.innerText())[0])
      await button.click()
      let text = ''
      for await (const part of await (await wait).createReadStream()) text += part
      const lines = text.trim().split('\r\n'), blank = lines.indexOf('')
      check(blank >= 4 && /Dataset,/.test(lines[0]) && /^Source,/.test(lines[1]) && /^Data date,/.test(lines[2]) && lines.slice(0, blank).some((l) => /^Revision,/.test(l)) && lines.slice(0, blank).some((l) => /^Note,/.test(l)), 'header', lines.slice(0, blank + 1))
      same(lines.length - (blank + 2), n, 'rows')
    } },
]
