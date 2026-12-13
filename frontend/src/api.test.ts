import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, apiBlob, apiBinary, onUnauthorized, clearCsrf, setCsrf } from './api'

afterEach(() => { vi.unstubAllGlobals(); clearCsrf() })

describe('api client', () => {
  it('adds credentials and CSRF for mutations', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetchMock)
    setCsrf('csrf-value')
    await api('/resource', { method: 'POST', body: '{}' })
    const [, init] = fetchMock.mock.calls[0]
    expect(init.credentials).toBe('include')
    expect((init.headers as Headers).get('X-CSRF-Token')).toBe('csrf-value')
  })

  it('returns the unified backend error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: 'version_conflict', message: 'Перечитайте запись', field_errors: {}, trace_id: 'trace' }), { status: 409, headers: { 'Content-Type': 'application/json' } })))
    await expect(api('/resource')).rejects.toBeInstanceOf(ApiError)
    await api('/resource').catch(error => expect((error as ApiError).status).toBe(409))
  })

  it('downloads binary responses with mutation protection', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(new Blob(['pdf']), { status: 200 }))
    vi.stubGlobal('fetch', fetchMock); setCsrf('csrf-value')
    const result = await apiBlob('/assets/labels.pdf', { method: 'POST', body: '{}' })
    const [, init] = fetchMock.mock.calls[0]
    expect(result).toBeInstanceOf(Blob)
    expect((init.headers as Headers).get('X-CSRF-Token')).toBe('csrf-value')
  })
})


describe('unexpected server responses', () => {
  it.each([null, [], { detail: 'Internal implementation detail' }, 'upstream failed'])(
    'normalizes non-contract JSON errors: %j', async (body) => {
      vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => new Response(JSON.stringify(body), { status: 503, headers: { 'X-Trace-ID': 'proxy-trace' } })))
      for (const request of [() => api('/resource'), () => apiBlob('/file'), () => apiBinary('/photo', new Blob(['image']), 'image/jpeg')]) {
        await expect(request()).rejects.toMatchObject({ status: 503, body: { code: 'unexpected_error', trace_id: 'proxy-trace', field_errors: {} } })
        await request().catch(error => { expect(error.message.length).toBeGreaterThan(10); expect(error.message).not.toContain('Internal implementation') })
      }
    },
  )
  it('handles an HTML authorization error and expires the session', async () => {
    const expired = vi.fn(); onUnauthorized(expired)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>Unauthorized</html>', { status: 401 })))
    await expect(api('/resource')).rejects.toBeInstanceOf(ApiError)
    expect(expired).toHaveBeenCalledOnce()
    onUnauthorized(() => {})
  })
  it('normalizes invalid successful JSON instead of leaking a parser exception', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>Proxy page</html>', { status: 200 })))
    await expect(api('/resource')).rejects.toMatchObject({ body: { code: 'invalid_response' } })
  })
})
