#!/usr/bin/env node
// Judges one commit's own files, offline. Usage: npm run gate [-- COMMIT] [--cutover]
import { execFileSync, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'

const git = (cwd, ...a) => execFileSync('git', a, { cwd, encoding: 'utf8' }).trim()
const read = (p) => JSON.parse(readFileSync(p, 'utf8'))
const files = (dir, test) => readdirSync(dir, { recursive: true, withFileTypes: true }).filter((e) => e.isFile() && test.test(e.name)).map((e) => join(e.parentPath, e.name))

/** Ways a test can be present without counting. */
export function hidden(tree) {
  const out = []
  const js = /\b(?:it|test|describe)\s*\.\s*(?:skip|only|todo|fails|skipIf|runIf|concurrent\.skip)\b|\b(?:xit|xdescribe|fit|fdescribe)\s*\(|\bretry\s*:\s*[1-9]/
  const py = /\bpytest\s*\.\s*(?:mark\s*\.\s*)?(?:skip|skipif|xfail|importorskip)\b|\bunittest\.skip|\bflaky\b/
  for (const [dir, ext, bad] of [['web/test', /\.ts$/, js], ['web/journeys', /\.mjs$/, js], ['src/test', /^test_(home_products|map_assets)\.py$/, py]])
    for (const f of files(join(tree, dir), ext)) readFileSync(f, 'utf8').split('\n').forEach((line, k) => { if (bad.test(line)) out.push(`${f.slice(tree.length + 1)}:${k + 1} ${line.trim()}`) })
  return out
}
export function judgeVitest(report, expected = []) {
  const ran = report.testResults.map((f) => f.name ?? ''), absent = expected.filter((f) => !ran.some((r) => r.endsWith(f)))
  if (absent.length) return `test files that did not run: ${absent.join(', ')}`
  if (!report.success || report.numTotalTests < 1) return `tests failed or did not run: ${report.numPassedTests} of ${report.numTotalTests} passed`
  const rest = report.testResults.flatMap((f) => f.assertionResults).filter((t) => t.status !== 'passed')
  return rest.length || report.numPassedTests !== report.numTotalTests ? `not every test ran: ${rest.map((t) => t.fullName).join('; ')}` : null
}
export function judgeJourneys(r) {
  if (!r.complete || r.expected < 1 || r.results.length !== r.expected) return `journeys did not finish: ${r.results.length} of ${r.expected}`
  return r.failed ? r.results.filter((x) => !x.ok).map((x) => `${x.name}: ${x.error}`).join('\n') : null
}
export function judgePytest(xml) {
  const n = (k) => Number(new RegExp(`<testsuite [^>]*\\b${k}="(\\d+)"`).exec(xml)?.[1] ?? NaN)
  return n('tests') > 0 && n('failures') === 0 && n('errors') === 0 && n('skipped') === 0 ? null : `tests ${n('tests')}, failed ${n('failures')}, errors ${n('errors')}, skipped ${n('skipped')}`
}

export function gate(repo, commit = 'HEAD', { cutover = false, log = console.log } = {}) {
  const sha = git(repo, 'rev-parse', `${commit}^{commit}`), tree = git(repo, 'rev-parse', `${sha}^{tree}`)
  const common = resolve(repo, git(repo, 'rev-parse', '--git-common-dir')), book = join(common, 'property-map-gate')
  const work = mkdtempSync(join(tmpdir(), 'property-map-gate-')), at = join(work, 'tree'), started = Date.now()
  const top = git(repo, 'rev-parse', '--show-toplevel'), missing = []
  const python = join(top, '.venv/bin/python'), modules = join(top, 'web/node_modules')
  for (const [what, path, fix] of [['Python environment', python, 'uv sync'], ['web packages', modules, 'npm ci in web/'], ['bwrap (offline sandbox)', '/usr/bin/bwrap', 'install bubblewrap']]) if (!existsSync(path)) missing.push(`${what} at ${path}; get it with: ${fix}`)
  if (missing.length) return { ok: false, sha, failures: missing.map((m) => `missing ${m}`) }
  const failures = []
  try {
    checks: {
    git(repo, 'worktree', 'add', '--detach', '--quiet', at, sha)
    // The installed packages must be the ones this commit locks.
    const want = read(join(at, 'web/package-lock.json')).packages, have = read(join(modules, '.package-lock.json')).packages
    const drift = Object.entries(want).filter(([k, v]) => k && !v.optional && have[k]?.integrity !== v.integrity).map(([k]) => k)
    if (drift.length) return { ok: false, sha, failures: [`installed web packages differ from this commit's lock: ${drift.slice(0, 5).join(', ')}. Run npm ci in web/`] }
    const locked = spawnSync('uv', ['sync', '--frozen', '--check', '--offline', '--no-install-project', '--inexact'], { cwd: at, encoding: 'utf8', env: { ...process.env, UV_PROJECT_ENVIRONMENT: join(top, '.venv') } })
    if (locked.status !== 0) return { ok: false, sha, failures: [`installed Python packages differ from this commit's lock. Run uv sync. ${(locked.error?.message ?? locked.stderr).trim().split('\n').slice(-5).join('\n')}`] }
    symlinkSync(modules, join(at, 'web/node_modules'))
    const env = { PATH: '/usr/local/bin:/usr/bin:/bin:' + join(process.execPath, '..'), HOME: process.env.HOME, TMPDIR: work, LANG: 'C.UTF-8', CI: '1', PYTHONPATH: join(at, 'src'), PYTHONDONTWRITEBYTECODE: '1' }
    const run = (name, cwd, cmd, args) => {
      const t = Date.now()
      const r = spawnSync('/usr/bin/bwrap', ['--dev-bind', '/', '/', '--unshare-net', '--die-with-parent', '--chdir', join(at, cwd), cmd, ...args], { env, encoding: 'utf8', timeout: 600000, maxBuffer: 1 << 26 })
      const ok = r.status === 0
      log(`${ok ? 'ok  ' : 'FAIL'} ${name} (${((Date.now() - t) / 1000).toFixed(1)} s)`)
      if (!ok) failures.push(`${name}: ${(r.error?.message ?? `${r.stdout}${r.stderr}`).trim().split('\n').slice(-25).join('\n')}`)
      return ok
    }
    const judge = (name, fn) => {
      let bad
      try { bad = fn() } catch (e) { bad = `no usable result: ${e.message}` }
      if (bad?.length) { failures.push(`${name}: ${[bad].flat().join('\n')}`); log(`FAIL ${name}`) } else log(`ok   ${name}`)
    }
    const tests = ['src/test/test_home_products.py', 'src/test/test_map_assets.py'], py = ['src/main/home_products', ...tests], node = process.execPath
    judge('no hidden tests', () => hidden(at))
    run('python lint', '.', python, ['-m', 'ruff', 'check', ...py])
    run('python types', '.', join(top, '.venv/bin/ty'), ['check', '--python', join(top, '.venv'), ...py])
    run('product tests', '.', python, ['-m', 'pytest', '-q', '-p', 'no:cacheprovider', `--junitxml=${join(work, 'py.xml')}`, ...tests])
    judge('product tests completed', () => judgePytest(readFileSync(join(work, 'py.xml'), 'utf8')))
    const city = join(at, 'web/.out/city')
    if (!run('synthetic city', '.', python, ['-m', 'main.home_products', '--source', 'web/fixtures/city', '--buildings', 'web/fixtures/city/buildings.geojson', '--out', city, '--as-of', '2026-07-21'])) break checks
    run('types', 'web', node, ['node_modules/typescript/bin/tsc', '-b'])
    run('lint', 'web', node, ['node_modules/eslint/bin/eslint.js', '.', '--max-warnings', '0'])
    if (!run('build', 'web', node, ['node_modules/vite/bin/vite.js', 'build'])) break checks
    run('unit tests', 'web', node, ['node_modules/vitest/vitest.mjs', 'run', '--retry=0', '--reporter=json', `--outputFile=${join(work, 'unit.json')}`])
    judge('unit tests completed', () => judgeVitest(read(join(work, 'unit.json')), files(join(at, 'web/test'), /\.test\.ts$/).map((f) => f.slice(at.length + 1))))
    run('size limits', 'web', node, ['tools/budgets.mjs', 'dist', '.out/city'])
    run('journeys', 'web', node, ['tools/journeys.mjs', '--out', join(work, 'journeys')])
    judge('journeys completed', () => judgeJourneys(read(join(work, 'journeys/results.json'))))
    run('requirements', 'web', node, ['-e', `import('./tools/trace.mjs').then(({trace})=>{const r=trace('..',{cutover:${cutover}});for(const p of r.problems)console.log(p);process.exit(r.problems.length?1:0)})`])
    judge('the tree is still clean', () => git(at, 'status', '--porcelain'))
    }
  } catch (e) {
    failures.push(`the gate stopped early: ${e.message}`)
  } finally {
    spawnSync('git', ['worktree', 'remove', '--force', at], { cwd: repo })
    rmSync(work, { recursive: true, force: true })
  }
  // One failure is remembered: the same tree passing later means the check is unreliable, not that the tree is good.
  mkdirSync(book, { recursive: true })
  const note = join(book, `${tree}.json`), earlier = existsSync(note) ? read(note) : null
  if (!failures.length && earlier && !earlier.ok) failures.push(`flaky: this exact tree failed on ${earlier.at} (${earlier.failures[0].split('\n')[0]}) and passes now. Fix the cause and commit it; do not rerun until it passes.`)
  const verdict = { ok: !failures.length, sha, tree, failures, seconds: Math.round((Date.now() - started) / 1000), at: new Date().toISOString() }
  if (!(earlier && !earlier.ok)) writeFileSync(note, JSON.stringify(verdict, null, 1))
  return verdict
}
if (process.argv[1] === import.meta.filename) {
  const args = process.argv.slice(2), v = gate(process.cwd(), args.find((a) => !a.startsWith('--')) ?? 'HEAD', { cutover: args.includes('--cutover') })
  for (const f of v.failures) console.error(`\n${f}`)
  console.log(`\n${v.ok ? 'PASS' : 'FAIL'} ${v.sha.slice(0, 10)} in ${v.seconds ?? 0} s`)
  process.exit(v.ok ? 0 : 1)
}
