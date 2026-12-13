import { describe, expect, it, vi } from 'vitest'
import source from '../public/sw.js?raw'

function worker(fetcher = vi.fn().mockResolvedValue(new Response('ok'))) {
  const listeners = {}
  const cache = { match: vi.fn(), put: vi.fn().mockResolvedValue(undefined) }
  const caches = { open: vi.fn().mockResolvedValue(cache), keys: vi.fn().mockResolvedValue(['other-app', 'diploma-shell-v1']), delete: vi.fn() }
  const self = { location: { origin: 'http://localhost' }, addEventListener: (name, handler) => { listeners[name] = handler }, clients: { claim: vi.fn() } }
  new Function('self', 'caches', 'fetch', 'Response', source)(self, caches, fetcher, Response)
  const request = (path, options = {}) => {
    const event = { request: { url: `http://localhost${path}`, method: 'GET', mode: 'cors', headers: new Headers(), ...options }, respondWith: vi.fn(), waitUntil: vi.fn() }
    listeners.fetch(event)
    return event
  }
  return { request, cache, caches, listeners, fetcher }
}

describe('offline shell', () => {
  it('does not intercept APIs, music or range requests', () => {
    const w = worker()
    for (const event of [w.request('/api/v1/me'), w.request('/audio/music.mp3'), w.request('/file', { headers: new Headers({ Range: 'bytes=0-10' }) })]) {
      expect(event.respondWith).not.toHaveBeenCalled()
    }
    expect(w.fetcher).not.toHaveBeenCalled()
  })
  it('never replaces missing scripts with HTML offline', async () => {
    const w = worker(vi.fn().mockRejectedValue(new TypeError('offline')))
    const event = w.request('/assets/missing.js')
    const result = await event.respondWith.mock.calls[0][0]
    expect(result.type).toBe('error')
    expect(w.cache.match).toHaveBeenCalledTimes(1)
  })
  it('serves the cached shell for offline navigation', async () => {
    const w = worker(vi.fn().mockRejectedValue(new TypeError('offline')))
    w.cache.match.mockResolvedValueOnce(undefined).mockResolvedValueOnce(new Response('shell'))
    const event = w.request('/page', { mode: 'navigate' })
    expect(await (await event.respondWith.mock.calls[0][0]).text()).toBe('shell')
  })
  it('does not overwrite cache with a server failure', async () => {
    const w = worker(vi.fn().mockResolvedValue(new Response('failure', { status: 503 })))
    const event = w.request('/assets/app.js')
    expect((await event.respondWith.mock.calls[0][0]).status).toBe(503)
    expect(w.cache.put).not.toHaveBeenCalled()
  })
  it('cleans only its own obsolete cache', async () => {
    const w = worker()
    const event = { waitUntil: vi.fn() }
    w.listeners.activate(event)
    await event.waitUntil.mock.calls[0][0]
    expect(w.caches.delete.mock.calls).toEqual([['diploma-shell-v1']])
  })
})
