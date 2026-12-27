import { Component, createContext, createElement, useContext, useSyncExternalStore, type ReactNode } from 'react'
import type { App, Shown } from '../core/app'
import type { State } from '../core/types'

export const AppContext = createContext<App | null>(null)
export function useApp(): App {
  const app = useContext(AppContext)
  if (!app) throw new Error('AppContext is missing')
  return app
}
export function useShown(): Shown {
  const app = useApp()
  return useSyncExternalStore(app.shown.subscribe, app.shown.get)
}
/** For the value of a control that a visitor drags or ticks. */
export function useIntent(): State {
  const app = useApp()
  return useSyncExternalStore(app.intent.subscribe, app.intent.get)
}

let wantShortlist = false
export function setShortlistTabHint(on: boolean): void { wantShortlist = on }
export function takeShortlistTabHint(): boolean {
  const on = wantShortlist
  wantShortlist = false
  return on
}

interface BoundaryProps { id: string; label: string; onClose?: () => void; closeLabel?: string; children: ReactNode }
export class ChunkBoundary extends Component<BoundaryProps, { failed: boolean }> {
  static contextType = AppContext
  declare context: App | null
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch() { this.context?.problem(this.props.id, `${this.props.label} could not be loaded.`) }
  componentWillUnmount() { this.context?.problem(this.props.id, null) }
  render() {
    if (!this.state.failed) return this.props.children
    const { onClose, closeLabel } = this.props
    return createElement(
      'div', { className: 'empty', role: 'alert' },
      createElement('p', null, `${this.props.label} could not be loaded.`),
      createElement(
        'div', { className: 'row' },
        createElement('button', { type: 'button', onClick: () => location.reload() }, 'Reload'),
        onClose ? createElement('button', { type: 'button', className: 'quiet', onClick: () => { this.context?.problem(this.props.id, null); onClose() } }, closeLabel ?? 'Close') : null,
      ),
    )
  }
}
