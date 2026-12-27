import { encode } from '../core/address'
import type { App } from '../core/app'
import { bucket, isThin } from '../core/evidence'
import { formatValue } from '../core/format'

/**
 * Read-only description of what is on screen, for automated checks.
 * It offers no action: drive the page through its controls or its address.
 */
export interface Report {
  version: 1
  status: 'working' | 'settled' | 'degraded' | 'failed'
  revision: string | null
  address: string
  state: Record<string, unknown>
  map: { status: string; renderer: string | null; size: [number, number]; background: boolean; homesDrawn: number; areasDrawn: number; surroundings: number }
  inView: { count: number; median: string | null; top: { id: string; name: string; value: string; few: boolean }[] }
  selected: { id: string; name: string; value: string; sample: number | null; location: 'verified' | 'approximate' | 'failed' } | null
  messages: string[]
  savedPlaces: number
  work: App['counters']
}
export interface AgentApi {
  readonly version: 1
  /** Cheap enough to ask every frame; `report` is not, because it reads back what the map drew. */
  status: () => Report['status']
  report: () => Report
  /** Homes the map has actually drawn in this view. */
  drawn: () => { id: string; value: string; step: number; shape: string }[]
  areas: () => { value: string; count: number; step: number }[]
  whenSettled: (ms?: number) => Promise<Report>
}

export function agentApi(app: App): AgentApi {
  const status = (): Report['status'] => {
    const s = app.shown.get()
    return s.phase === 'failed' ? 'failed' : !app.settled() ? 'working' : s.problems.length ? 'degraded' : 'settled'
  }
  const report = (): Report => {
    const s = app.shown.get(), r = s.result, h = s.data?.homes
    const value = (i: number) => formatValue(s.state.measure, r?.values[i])
    const { places, ...state } = s.state
    const surface = app.surface()
    return structuredClone({
      version: 1 as const,
      status: status(),
      revision: s.revision,
      address: location.pathname + encode(s.state, { includePlaces: false }),
      state: state as unknown as Record<string, unknown>,
      map: { status: s.map, renderer: surface?.renderer() ?? null, size: surface?.size() ?? [0, 0] as [number, number], background: surface?.background() ?? false, homesDrawn: surface?.drawn().length ?? 0, areasDrawn: surface?.areasDrawn().length ?? 0, surroundings: surface?.surroundings() ?? 0 },
      inView: {
        count: s.summary?.ranked.length ?? 0,
        median: s.summary?.median == null ? null : formatValue(s.state.measure, s.summary.median),
        top: h && r ? (s.summary?.ranked ?? []).slice(0, 10).map((i) => ({ id: h.id[i], name: h.name[i], value: value(i), few: isThin(r, i) })) : [],
      },
      selected: s.home != null && h && r
        ? { id: h.id[s.home], name: h.name[s.home], value: value(s.home), sample: r.samples[s.home], location: (['verified', 'approximate', 'failed'] as const)[h.loc[s.home]] }
        : null,
      messages: s.problems.map((p) => p.text),
      savedPlaces: places.length,
      work: app.counters,
    })
  }
  return Object.freeze({
    version: 1 as const,
    status,
    report,
    drawn: () => {
      const s = app.shown.get()
      if (!s.data || !s.result) return []
      const { data, result } = s
      return (app.surface()?.drawn() ?? []).map((d) => ({ id: data.homes.id[d.home], value: formatValue(s.state.measure, result.values[d.home]), step: d.bucket, shape: d.shape }))
    },
    areas: () => (app.surface()?.areasDrawn() ?? []).map((a) => ({ value: a.value, count: a.count, step: a.bucket })),
    whenSettled: async (ms?: number) => {
      await app.whenSettled(ms)
      return report()
    },
  })
}
/** Colour step a value should have; tests compare it with what was drawn. */
export const expectedStep = bucket
declare global { interface Window { propertyMap: AgentApi } }
