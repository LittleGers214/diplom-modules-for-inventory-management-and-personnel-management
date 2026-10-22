import type { ApiErrorBody } from './types'

const API = '/api/v1'
const storage = typeof sessionStorage === 'undefined' ? null : sessionStorage
let csrfToken = storage?.getItem('csrfToken') ?? ''
let unauthorizedHandler: (() => void) | undefined

export class ApiError extends Error {
  constructor(public readonly status: number, public readonly body: ApiErrorBody) {
    super(body.message)
  }
}

export function onUnauthorized(handler: () => void) {
  unauthorizedHandler = handler
}

export function setCsrf(token: string) {
  csrfToken = token
  storage?.setItem('csrfToken', token)
}

export function clearCsrf() {
  csrfToken = ''
  storage?.removeItem('csrfToken')
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = init.method?.toUpperCase() ?? 'GET'
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken) {
    headers.set('X-CSRF-Token', csrfToken)
  }
  let response: Response
  try {
    response = await fetch(`${API}${path}`, { ...init, headers, credentials: 'include' })
  } catch {
    throw new ApiError(0, {
      code: 'network_error',
      message: 'Нет связи с сервером. Проверьте, запущен ли бэкенд.',
      field_errors: {},
      trace_id: '',
    })
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({
      code: 'unexpected_error', message: 'Сервер вернул неизвестную ошибку',
      field_errors: {}, trace_id: response.headers.get('X-Trace-ID') ?? '',
    }))) as ApiErrorBody
    if (response.status === 401) unauthorizedHandler?.()
    throw new ApiError(response.status, body)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export async function apiBlob(path: string, init: RequestInit = {}): Promise<Blob> {
  const method = init.method?.toUpperCase() ?? 'GET'
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && csrfToken) headers.set('X-CSRF-Token', csrfToken)
  let response: Response
  try {
    response = await fetch(`${API}${path}`, { ...init, headers, credentials: 'include' })
  } catch {
    throw new ApiError(0, { code: 'network_error', message: 'Нет связи с сервером. Проверьте, запущен ли бэкенд.', field_errors: {}, trace_id: '' })
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({ code: 'unexpected_error', message: 'Не удалось получить файл', field_errors: {}, trace_id: response.headers.get('X-Trace-ID') ?? '' }))) as ApiErrorBody
    if (response.status === 401) unauthorizedHandler?.()
    throw new ApiError(response.status, body)
  }
  return response.blob()
}

export async function apiBinary<T>(path: string, body: Blob, contentType: 'image/jpeg' | 'image/webp'): Promise<T> {
  const headers = new Headers({ 'Content-Type': contentType })
  if (csrfToken) headers.set('X-CSRF-Token', csrfToken)
  let response: Response
  try { response = await fetch(`${API}${path}`, { method: 'POST', body, headers, credentials: 'include' }) }
  catch { throw new ApiError(0, { code: 'network_error', message: 'Нет связи с сервером.', field_errors: {}, trace_id: '' }) }
  if (!response.ok) {
    const error = await response.json().catch(() => ({ code: 'unexpected_error', message: 'Не удалось отправить фотографию', field_errors: {}, trace_id: '' })) as ApiErrorBody
    if (response.status === 401) unauthorizedHandler?.()
    throw new ApiError(response.status, error)
  }
  return response.json() as Promise<T>
}

export async function login(loginValue: string, password: string) {
  const seed = await api<{ csrf_token: string }>('/auth/csrf')
  setCsrf(seed.csrf_token)
  const result = await api<{ csrf_token: string; must_change_password: boolean }>('/auth/login', {
    method: 'POST', body: JSON.stringify({ login: loginValue, password }),
  })
  setCsrf(result.csrf_token)
  return result
}
