// 统一的 fetch 请求封装（替代 TanStack Query）
// 约定：BASE_URL = '/api'，业务调用传相对路径（如 '/collect/progress'），
// 若误传了以 '/api' 开头的完整路径，resolve 会去重，避免 '/api/api/...' 双前缀。
import { useAuthStore } from '@/stores/authStore'

const BASE_URL = '/api'

export class HttpError extends Error {
  constructor(message: string, public status: number) {
    super(message)
  }
}

function resolve(path: string): string {
  return path.startsWith(BASE_URL) ? path : `${BASE_URL}${path}`
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers)
  headers.set('Content-Type', 'application/json')
  headers.set('X-Requested-With', 'stock-web')
  const csrfToken = useAuthStore.getState().csrfToken
  if (csrfToken && options?.method && options.method !== 'GET') headers.set('X-CSRF-Token', csrfToken)
  const res = await fetch(resolve(path), {
    ...options,
    credentials: 'same-origin',
    cache: 'no-store',
    headers,
  })
  if (!res.ok) {
    if (res.status === 401) useAuthStore.getState().clearSession()
    const payload = await res.json().catch(() => null) as { detail?: unknown } | null
    throw new HttpError(typeof payload?.detail === 'string' ? payload.detail : `请求失败: ${res.status}`, res.status)
  }
  return res.json() as Promise<T>
}

export const http = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'POST', body: JSON.stringify(body) }),
  delete: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'DELETE', body: JSON.stringify(body) }),
  put: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PUT', body: JSON.stringify(body) }),
  patch: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
}
