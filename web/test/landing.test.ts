import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain JavaScript tool
import { hidden, judgeJourneys, judgePytest, judgeVitest } from '../tools/gate.mjs'
// @ts-expect-error plain JavaScript tool
import { land } from '../tools/land.mjs'
// @ts-expect-error plain JavaScript tool
import { trace } from '../tools/trace.mjs'

const git = (cwd: string, ...a: string[]) => execFileSync('git', a, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@example.invalid', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@example.invalid', GIT_CONFIG_GLOBAL: '/dev/null' } }).trim()
const policy = JSON.parse(readFileSync(join(import.meta.dirname, '../landing.json'), 'utf8')) as object
const commit = (dir: string, files: Record<string, string>) => {
  for (const [f, text] of Object.entries(files)) { mkdirSync(dirname(join(dir, f)), { recursive: true }); writeFileSync(join(dir, f), text) }
  git(dir, 'add', '-A')
  git(dir, 'commit', '-qm', 'x')
}
function setup(enabled: boolean) {
  const root = mkdtempSync(join(tmpdir(), 'land-')), remote = join(root, 'remote'), a = join(root, 'a'), b = join(root, 'b')
  git(root, 'init', '-q', '--bare', '-b', 'main', remote)
  git(root, 'clone', '-q', remote, a)
  for (const [k, v] of [['user.name', 't'], ['user.email', 't@example.invalid']]) git(a, 'config', k, v)
  git(a, 'checkout', '-qb', 'main')
  commit(a, { 'web/landing.json': JSON.stringify({ ...policy, enabled }), 'src/x.py': '1' })
  git(a, 'push', '-q', 'origin', 'main')
  git(root, 'clone', '-q', remote, b)
  return { a, b, tip: () => git(remote, 'rev-parse', 'main') }
}
const pass = () => ({ ok: true, failures: [] }), quiet = { log: () => undefined }

describe('landing, REQ-agentic-landing-003 REQ-agentic-landing-004', () => {
  it('pushes exactly the commit it checked', () => {
    const { a, tip } = setup(true), seen: string[] = []
    commit(a, { 'web/src/a.ts': '1' })
    const r = land(a, { ...quiet, judge: (_: string, c: string) => { seen.push(c); return pass() } })
    expect(r.ok).toBe(true)
    expect(tip()).toBe(seen[0])
  })
  it('checks again when the branch moves, and combines both changes', () => {
    const { a, b, tip } = setup(true)
    commit(a, { 'web/src/a.ts': '1' })
    let turns = 0
    const r = land(a, { ...quiet, judge: () => { if (!turns++) { commit(b, { 'web/src/b.ts': '1' }); git(b, 'push', '-q', 'origin', 'main') } return pass() } })
    expect([r.ok, turns]).toEqual([true, 2])
    expect(git(a, 'ls-tree', '-r', '--name-only', tip())).toMatch(/a\.ts[\s\S]*b\.ts/)
  })
  it('gives up after five moves', () => {
    const { a, b } = setup(true)
    commit(a, { 'web/src/a.ts': '1' })
    let n = 0
    const r = land(a, { ...quiet, judge: () => { commit(b, { [`web/src/${n++}.ts`]: '1' }); git(b, 'push', '-q', 'origin', 'main'); return pass() } })
    expect([r.ok, n]).toEqual([false, 5])
  })
  it.each(['src/x.py', 'openspec/a.md', 'web/budgets.json', 'web/tools/gate.mjs', 'web/landing.json', 'web/vitest.config.ts', 'web/eslint.config.js', 'web/evidence/bench-phone.json'])('refuses %s', (file) => {
    const { a, tip } = setup(true), before = tip()
    commit(a, { [file]: '{"enabled":true,"allow":[""],"deny":[]}', 'web/src/a.ts': '1' })
    const r = land(a, { ...quiet, judge: pass })
    expect(r.ok).toBe(false)
    expect(r.why).toContain(file)
    expect(tip()).toBe(before)
  })
  it('refuses a file moved out of a protected place', () => {
    const { a } = setup(true)
    mkdirSync(join(a, 'web/src'), { recursive: true })
    git(a, 'mv', 'src/x.py', 'web/src/x.py')
    git(a, 'commit', '-qm', 'x')
    expect(land(a, { ...quiet, judge: pass }).why).toContain('src/x.py')
  })
  it('pushes nothing until the owner enables it, whatever the change says', () => {
    const { a, tip } = setup(false), before = tip()
    commit(a, { 'web/src/a.ts': '1', 'web/landing.json': JSON.stringify({ ...policy, enabled: true }) })
    const r = land(a, { ...quiet, judge: pass })
    expect([r.ok, r.gated, tip()]).toEqual([false, true, before])
    expect(r.why).toMatch(/pull request/)
  })
  it('leaves the author’s work alone when the gate fails', () => {
    const { a, tip } = setup(true), before = tip()
    commit(a, { 'web/src/a.ts': '1' })
    const mine = git(a, 'rev-parse', 'HEAD')
    expect(land(a, { ...quiet, judge: () => ({ ok: false, failures: ['no'] }) }).ok).toBe(false)
    expect([git(a, 'rev-parse', 'HEAD'), git(a, 'status', '--porcelain'), tip()]).toEqual([mine, '', before])
  })
  it('lets one landing run at a time', () => {
    const { a } = setup(true)
    commit(a, { 'web/src/a.ts': '1' })
    land(a, { ...quiet, judge: () => { expect(land(a, { ...quiet, judge: pass }).why).toMatch(/another landing/); return pass() } })
    expect.assertions(1)
  })
})
describe('gate, REQ-agentic-landing-001 REQ-agentic-landing-002', () => {
  it('notices tests that are present but do not count', () => {
    const dir = mkdtempSync(join(tmpdir(), 'gate-'))
    const put = (f: string, t: string) => { mkdirSync(dirname(join(dir, f)), { recursive: true }); writeFileSync(join(dir, f), t) }
    put('web/test/a.test.ts', `it${'.skip'}('x')\nit('fine')\ndescribe${'.only'}('y')`)
    put('web/journeys/a.mjs', 'ok')
    put('src/test/test_home_products.py', `@pytest.mark${'.xfail'}`)
    expect(hidden(dir).map((x: string) => x.split(' ')[0])).toEqual(['web/test/a.test.ts:1', 'web/test/a.test.ts:3', 'src/test/test_home_products.py:1'])
  })
  it('rejects empty, partial and skipped runs', () => {
    const run = (n: number, passed: number, status = 'passed') => ({ success: true, numTotalTests: n, numPassedTests: passed, testResults: [{ assertionResults: [{ status, fullName: 'x' }] }] })
    expect(judgeVitest(run(1, 1))).toBeNull()
    expect(judgeVitest(run(0, 0))).toBeTruthy()
    expect(judgeVitest(run(2, 1, 'skipped'))).toMatch(/x/)
    expect(judgeJourneys({ complete: false, expected: 2, failed: 0, results: [{ ok: true }] })).toMatch(/1 of 2/)
    expect(judgeJourneys({ complete: true, expected: 0, failed: 0, results: [] })).toBeTruthy()
    expect(judgePytest('<testsuite errors="0" failures="0" skipped="0" tests="3">')).toBeNull()
    for (const bad of ['', '<testsuite errors="0" failures="0" skipped="1" tests="3">', '<testsuite errors="0" failures="0" skipped="0" tests="0">']) expect(judgePytest(bad)).toBeTruthy()
  })
})

describe('benchmark evidence, REQ-property-map-responsiveness-002 REQ-property-map-responsiveness-003 REQ-property-map-responsiveness-006', () => {
  const read = (p: string) => JSON.parse(readFileSync(join(import.meta.dirname, `../evidence/bench-${p}.json`), 'utf8')) as { profile: string; runs: number; revision: string; commit: string; renderer: string; phone: string; missed: string[]; raw: { homes: number[]; map: number[]; revisit: number[]; frame: number[] } }
  it.each(['desktop', 'phone'])('names its conditions and keeps every sample: %s', (p) => {
    const r = read(p)
    expect(r.profile).toBe(p)
    expect(r.renderer).not.toMatch(/swiftshader|llvmpipe|software/i)
    expect([r.raw.homes.length, r.raw.map.length, r.raw.revisit.length]).toEqual([r.runs, r.runs, r.runs])
    expect(r.runs).toBeGreaterThanOrEqual(25)
    expect(r.raw.frame.length).toBeGreaterThan(100)
    expect(r.phone).toMatch(/No real phone/)
  })
  it('counts a missed limit against cutover, not against every landing', () => {
    const root = join(import.meta.dirname, '../..'), at = (cutover: boolean) => (trace(root, { cutover }) as { problems: string[] }).problems.filter((x) => x.includes('is not met'))
    expect(at(false)).toEqual([])
    expect(at(true).length > 0).toBe([...read('desktop').missed, ...read('phone').missed].length > 0)
  })
})
