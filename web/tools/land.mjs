#!/usr/bin/env node
// The one route for landing map changes. It never publishes the site.
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { gate } from './gate.mjs'

const git = (cwd, ...a) => execFileSync('git', a, { cwd, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim()
const inside = (file, rules) => rules.some((r) => (r.endsWith('/') ? file.startsWith(r) : file === r))
const alive = (pid) => { try { process.kill(pid, 0); return true } catch (e) { return e.code === 'EPERM' } }

export function land(repo, { judge = gate, log = console.log, remote = 'origin', branch = 'main' } = {}) {
  const lock = join(resolve(repo, git(repo, 'rev-parse', '--git-common-dir')), 'property-map-landing')
  try { mkdirSync(lock) } catch {
    const pid = existsSync(join(lock, 'pid')) ? Number(readFileSync(join(lock, 'pid'), 'utf8')) : 0
    if (!pid || alive(pid)) return { ok: false, why: `another landing holds ${lock} (process ${pid || 'starting'})` }
    rmSync(lock, { recursive: true })
    mkdirSync(lock)
  }
  writeFileSync(join(lock, 'pid'), String(process.pid))
  try {
    if (git(repo, 'status', '--porcelain')) return { ok: false, why: 'the working tree has uncommitted files; commit or move them first' }
    const mine = git(repo, 'rev-parse', 'HEAD')
    for (let turn = 1; turn <= 5; turn++) {
      git(repo, 'fetch', '--quiet', remote, branch)
      const base = git(repo, 'rev-parse', 'FETCH_HEAD')
      let policy = null
      try { policy = JSON.parse(git(repo, 'show', `${base}:web/landing.json`)) } catch { /* not on the landing branch yet */ }
      const own = JSON.parse(readFileSync(join(repo, 'web/landing.json'), 'utf8')), rules = policy ?? { ...own, enabled: false }
      const from = git(repo, 'merge-base', base, mine)
      const changed = git(repo, 'diff', '--no-renames', '--name-only', '-z', from, mine).split('\0').filter(Boolean)
      if (!changed.length) return { ok: false, why: 'there is nothing to land' }
      const outside = changed.filter((f) => !inside(f, rules.allow) || inside(f, rules.deny))
      if (outside.length && rules.enabled) return { ok: false, why: `these files need review:\n  ${outside.slice(0, 20).join('\n  ')}\n${rules.reviewRoute}` }
      // This process judges with the checks in this folder, so they must be the landing branch's own.
      if (rules.enabled && git(repo, 'diff', '--name-only', base, mine, '--', 'web/tools', 'web/vitest.config.ts', 'web/eslint.config.js')) return { ok: false, why: `the checks changed on ${remote}/${branch}; rebase onto it first, then land again` }
      const dir = mkdtempSync(join(tmpdir(), 'property-map-land-')), at = join(dir, 'tree')
      let commit
      try {
        git(repo, 'worktree', 'add', '--detach', '--quiet', at, mine)
        try { git(at, 'rebase', '--quiet', base) } catch (e) { return { ok: false, why: `it does not combine with ${remote}/${branch}: ${String(e.stderr).trim().split('\n')[0]}` } }
        commit = git(at, 'rev-parse', 'HEAD')
      } finally {
        try { git(repo, 'worktree', 'remove', '--force', at) } catch { /* removed with its folder */ }
        rmSync(dir, { recursive: true, force: true })
      }
      log(`Checking ${commit.slice(0, 10)} on ${remote}/${branch}, attempt ${turn}`)
      const verdict = judge(repo, commit)
      if (!verdict.ok) return { ok: false, why: `the gate failed:\n${verdict.failures.join('\n')}`, commit }
      if (!rules.enabled) return { ok: false, gated: true, commit, why: `the gate passed, and nothing was pushed because direct landing is not enabled. ${rules.reviewRoute}` }
      try {
        git(repo, 'push', '--quiet', remote, `${commit}:refs/heads/${branch}`)
        return { ok: true, commit, turn }
      } catch (e) {
        git(repo, 'fetch', '--quiet', remote, branch)
        if (git(repo, 'rev-parse', 'FETCH_HEAD') === base) return { ok: false, why: `the push failed: ${String(e.stderr).trim()}`, commit }
      }
    }
    return { ok: false, why: 'the landing branch moved five times; stopping' }
  } finally { rmSync(lock, { recursive: true, force: true }) }
}
if (process.argv[1] === import.meta.filename) {
  const r = land(git(process.cwd(), 'rev-parse', '--show-toplevel'))
  console.log(r.ok ? `Landed ${r.commit}. The public site is unchanged.` : `Not landed: ${r.why}`)
  process.exit(r.ok ? 0 : r.gated ? 3 : 1)
}
