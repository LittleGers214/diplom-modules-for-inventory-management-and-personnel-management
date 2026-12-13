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

async function responseError(response: Response): Promise<ApiError> {
  const raw: unknown = await response.json().catch(() => null)
  const value = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {}
  const fallback = response.status === 401 ? 'Сеанс завершён. Войдите снова.'
    : response.status === 403 ? 'Недостаточно полномочий для этого действия.'
    : response.status >= 500 ? 'Сервер временно недоступен. Повторите попытку позже.'
    : 'Не удалось выполнить запрос. Обновите страницу и повторите попытку.'
  const fields = value.field_errors
  const error = new ApiError(response.status, {
    code: typeof value.code === 'string' ? value.code : 'unexpected_error',
    message: typeof value.message === 'string' && value.message ? value.message : fallback,
    field_errors: fields && typeof fields === 'object' && !Array.isArray(fields)
      ? Object.fromEntries(Object.entries(fields).filter(([, entry]) => typeof entry === 'string')) : {},
    trace_id: typeof value.trace_id === 'string' ? value.trace_id : response.headers.get('X-Trace-ID') ?? '',
  })
  if (response.status === 401) unauthorizedHandler?.()
  return error
}

async function readJson<T>(response: Response): Promise<T> {
  try { return await response.json() as T }
  catch { throw new ApiError(response.status, {
    code: 'invalid_response', message: 'Сервер вернул некорректный ответ. Обновите страницу.',
    field_errors: {}, trace_id: response.headers.get('X-Trace-ID') ?? '',
  }) }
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
    throw await responseError(response)
  }
  if (response.status === 204) return undefined as T
  return readJson<T>(response)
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
    throw await responseError(response)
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
    throw await responseError(response)
  }
  return readJson<T>(response)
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
