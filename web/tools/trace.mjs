// Every mandatory requirement is delivered with a citing test, backed by named evidence, or listed as open.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

const PREFIX = /^(property-map-|agentic-landing)/
const walk = (dir) => (existsSync(dir) ? readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)])) : [])
export function trace(root, { cutover = false } = {}) {
  const change = join(root, 'openspec/changes/rebuild-property-map-v2/specs'), main = join(root, 'openspec/specs')
  const specs = [change, main].flatMap((d) => walk(d).filter((f) => f.endsWith('spec.md') && PREFIX.test(f.slice(d.length + 1))))
  const required = new Set(specs.flatMap((f) => [...readFileSync(f, 'utf8').matchAll(/^ID: (REQ-[\w-]+)$/gm)].map((m) => m[1])))
  const list = JSON.parse(readFileSync(join(root, 'web/requirements.json'), 'utf8'))
  const tests = [...walk(join(root, 'web/test')), ...walk(join(root, 'web/journeys')), join(root, 'src/test/test_home_products.py'), join(root, 'src/test/test_map_assets.py')]
  const cited = new Set(tests.flatMap((f) => readFileSync(f, 'utf8').match(/REQ-[a-z-]+-\d{3}/g) ?? []))
  const problems = []
  if (!required.size) problems.push('No requirements were found')
  for (const id of required) {
    const open = list.open[id], evidence = list.evidence[id]
    if (!open && !evidence && !cited.has(id)) problems.push(`${id} is recorded as delivered but no test cites it`)
    for (const file of evidence ?? []) {
      if (!existsSync(join(root, file))) { problems.push(`${id} names evidence that does not exist: ${file}`); continue }
      const measured = JSON.parse(readFileSync(join(root, file), 'utf8'))
      if (cutover && measured.missed.length) problems.push(`${id} is not met: ${file} missed ${measured.missed.join(', ')}`)
      if (cutover && measured.dirty) problems.push(`${id}: ${file} was measured on uncommitted code`)
    }
    if (open && cutover) problems.push(`${id} is still open: ${open}`)
  }
  for (const id of [...Object.keys(list.open), ...Object.keys(list.evidence), ...cited]) if (/^REQ-(property-map|agentic-landing)/.test(id) && !required.has(id)) problems.push(`${id} is not a requirement`)
  return { required: required.size, problems }
}
