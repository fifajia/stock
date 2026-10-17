// 统一的 fetch 请求封装（替代 TanStack Query）
// 约定：BASE_URL = '/api'，业务调用传相对路径（如 '/collect/progress'），
// 若误传了以 '/api' 开头的完整路径，resolve 会去重，避免 '/api/api/...' 双前缀。
const BASE_URL = '/api'

function resolve(path: string): string {
  return path.startsWith(BASE_URL) ? path : `${BASE_URL}${path}`
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(resolve(path), {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    throw new Error(`请求失败: ${res.status}`)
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
}
