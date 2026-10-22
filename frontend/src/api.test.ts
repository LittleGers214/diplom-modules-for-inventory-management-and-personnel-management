import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, apiBlob, clearCsrf, setCsrf } from './api'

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
