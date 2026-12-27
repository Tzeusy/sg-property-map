// Replaces the previous version's offline worker: removes its caches, then itself.
// The site may share its origin with others, so only that version's own names are removed.
const OLD = ['lazy-feature-chunks-v1', 'static-public-revision-data-v1', 'static-public-manifest-v1', 'anonymous-api-cache-v1']
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const scope = self.registration.scope
    for (const key of await caches.keys()) if (OLD.includes(key) || (key.startsWith('workbox-') && key.endsWith(scope))) await caches.delete(key)
    await self.registration.unregister()
    for (const client of await self.clients.matchAll({ type: 'window' })) client.navigate(client.url)
  })())
})
