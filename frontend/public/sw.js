const CACHE = 'diploma-shell-v2'
const SHELL = ['/', '/index.html']
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting())))
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('diploma-shell-') && key !== CACHE).map(key => caches.delete(key)))).then(() => self.clients.claim())))
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  // Media range responses cannot be stored by Cache.put; API data must never enter the shell cache.
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/audio/') || event.request.headers.has('range')) return
  event.respondWith((async () => {
    let response
    try { response = await fetch(event.request) }
    catch {
      const cache = await caches.open(CACHE)
      const saved = await cache.match(event.request)
      if (saved) return saved
      if (event.request.mode === 'navigate') {
        const shell = await cache.match('/index.html')
        if (shell) return shell
      }
      return Response.error()
    }
    if (response.ok && response.status === 200) {
      const copy = response.clone()
      event.waitUntil(caches.open(CACHE).then(cache => cache.put(event.request, copy)).catch(error => console.warn('Offline cache write failed', error)))
    }
    return response
  })())
})
