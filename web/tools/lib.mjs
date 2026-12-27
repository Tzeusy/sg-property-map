// Shared by the probe, the journeys and the benchmark: one server, one browser setup, one way to act.
import { createReadStream, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:http'
import { dirname, extname, join, normalize, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'
import { chromium } from 'playwright'

export const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.gz': 'application/gzip', '.pbf': 'application/x-protobuf' }

const packed = new Map()
/** Serves a built site plus a data build at /homes/, on a free port. It compresses and caches as GitHub Pages does. */
export async function serve({ site = join(ROOT, 'dist'), data, port = 0, latency = 0 }) {
  if (!existsSync(join(site, 'index.html'))) throw new Error(`No built site at ${site}. Run: npm run build`)
  if (!existsSync(join(data, 'manifest.json'))) throw new Error(`No data build at ${data}. Run: npm run city`)
  const log = []
  const server = createServer((req, res) => {
    const path = decodeURIComponent(new URL(req.url, 'http://x').pathname)
    const inData = path.startsWith('/homes/'), root = resolve(inData ? data : site)
    let file = normalize(join(root, inData ? path.slice(6) : path))
    if (file !== root && !file.startsWith(root + sep)) return res.writeHead(403).end()
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
    log.push(path)
    if (!existsSync(file)) return res.writeHead(404).end()
    const size = statSync(file).size, range = /^bytes=(\d+)-(\d*)$/.exec(req.headers.range ?? '')
    const from = range ? Number(range[1]) : 0, to = range && range[2] ? Math.min(Number(range[2]), size - 1) : size - 1
    if (from > to) return res.writeHead(416).end()
    const tag = `"${statSync(file).mtimeMs}-${size}"`, cache = { 'cache-control': 'max-age=600', etag: tag, vary: 'accept-encoding' }
    const send = () => {
      if (req.headers['if-none-match'] === tag) return res.writeHead(304, cache).end()
      if (!range && /\.(html|js|mjs|css|json|svg)$/.test(file) && /gzip/.test(req.headers['accept-encoding'] ?? '')) {
        const body = packed.get(file + tag) ?? gzipSync(readFileSync(file))
        packed.set(file + tag, body)
        return res.writeHead(200, { ...cache, 'content-type': TYPES[extname(file)], 'content-encoding': 'gzip', 'content-length': body.length }).end(body)
      }
      res.writeHead(range ? 206 : 200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream', 'content-length': to - from + 1, 'accept-ranges': 'bytes', ...cache, ...(range ? { 'content-range': `bytes ${from}-${to}/${size}` } : {}) })
      createReadStream(file, { start: from, end: to }).pipe(res)
    }
    if (latency) setTimeout(send, latency)
    else send()
  })
  await new Promise((ok, no) => server.once('error', no).listen(port, '127.0.0.1', ok))
  return { url: `http://127.0.0.1:${server.address().port}/`, log, close: () => new Promise((ok) => { server.closeAllConnections(); server.close(ok) }) }
}

export async function launch({ gpu = false, webgl = true } = {}) {
  if (!existsSync(chromium.executablePath())) throw new Error(`Missing browser ${chromium.executablePath()}. Install it with: npx playwright install chromium`)
  const args = ['--no-sandbox', ...(gpu ? ['--ignore-gpu-blocklist', '--use-angle=vulkan', '--enable-features=Vulkan'] : webgl ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : ['--disable-gpu', '--disable-webgl', '--disable-3d-apis', '--disable-software-rasterizer'])]
  return chromium.launch({ executablePath: chromium.executablePath(), args })
}
export const VIEWPORTS = { desktop: { viewport: { width: 1440, height: 900 } }, phone: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }, narrow: { viewport: { width: 360, height: 640 }, isMobile: true, hasTouch: true } }

/** A page that records its errors and any request leaving the site. */
export async function openPage(browser, origin, { size = 'desktop', scheme = 'light', motion = 'reduce', storage, init, ignore = [] } = {}) {
  const context = await browser.newContext({ ...VIEWPORTS[size], colorScheme: scheme, reducedMotion: motion, serviceWorkers: 'allow', permissions: ['clipboard-read', 'clipboard-write'] })
  if (storage) await context.addInitScript((s) => { if (!sessionStorage.getItem('seeded')) { sessionStorage.setItem('seeded', '1'); for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v) } }, storage)
  if (init) await context.addInitScript(init)
  const page = await context.newPage(), errors = [], requests = []
  page.on('console', (m) => { if (m.type() === 'error' && !ignore.some((x) => (m.text() + m.location().url).includes(x))) errors.push(m.text().slice(0, 300)) })
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('request', (r) => {
    const u = r.url()
    requests.push(u)
    if (!u.startsWith(origin) && !/^(blob|data):/.test(u)) errors.push(`request left the site: ${u}`)
  })
  return Object.assign(page, { errors, requests })
}
// Long enough for a busy machine. It ends a hang; tools/bench.mjs judges speed.
export const settle = (page, ms = 45000) => page.evaluate((t) => window.propertyMap.whenSettled(t), ms)
export const report = (page) => page.evaluate(() => window.propertyMap.report())
export async function visit(page, url) {
  await page.goto(url)
  await page.waitForFunction(() => window.propertyMap, null, { timeout: 10000 })
  return settle(page)
}
export function save(path, body) {
  mkdirSync(dirname(path), { recursive: true })
  writeFileSync(path, body)
}
