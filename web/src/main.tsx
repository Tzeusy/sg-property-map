import { createRoot } from 'react-dom/client'
import { agentApi } from './agent/report'
import { createApp } from './core/app'
import { Frame } from './ui/Frame'
import { AppContext } from './ui/hooks'
import './ui/style.css'

const app = createApp(new URL(`${import.meta.env.BASE_URL}homes/`, location.origin).href)
Object.defineProperty(window, 'propertyMap', { value: agentApi(app), writable: false })
createRoot(document.getElementById('root')!).render(<AppContext value={app}><Frame /></AppContext>)
// The previous version installed an offline worker at this address; ours removes it.
if ('serviceWorker' in navigator) void navigator.serviceWorker.getRegistrations().then((all) => { for (const r of all) void r.update() }).catch(() => undefined)
