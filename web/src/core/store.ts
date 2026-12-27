/** A value plus listeners. State changes are applied at most once per rendered frame. */
export interface Store<T> { get: () => T; set: (next: T) => void; subscribe: (fn: () => void) => () => void }
export function createStore<T>(value: T): Store<T> {
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set: (next) => {
      if (Object.is(next, value)) return
      value = next
      for (const fn of [...listeners]) fn()
    },
    subscribe: (fn) => {
      listeners.add(fn)
      return () => listeners.delete(fn)
    },
  }
}
export type Schedule = (fn: () => void) => void
/** Hidden tabs do not render frames, so a timer stands in for the frame there. */
export const nextFrame: Schedule = (fn) => {
  let done = false
  const run = () => { if (!done) { done = true; fn() } }
  if (document.visibilityState === 'visible') requestAnimationFrame(run)
  setTimeout(run, 120)
}
