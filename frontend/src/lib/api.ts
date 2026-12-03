const KEY = 'matchbook.passcode'

export function getPasscode(): string {
  return localStorage.getItem(KEY) ?? ''
}
export function setPasscode(v: string) {
  if (v) localStorage.setItem(KEY, v)
  else localStorage.removeItem(KEY)
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Listener = () => void
const unauthorizedListeners = new Set<Listener>()
export function onUnauthorized(fn: Listener): () => void {
  unauthorizedListeners.add(fn)
  return () => {
    unauthorizedListeners.delete(fn)
  }
}

function messageFrom(body: any, fallback: string): string {
  const d = body?.detail
  if (!d) return fallback
  if (typeof d === 'string') return d
  if (typeof d?.message === 'string') return d.message
  if (Array.isArray(d)) return d.map((x: any) => x?.msg ?? String(x)).join('; ')
  return fallback
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const pc = getPasscode()
  if (pc) headers.set('X-Passcode', pc)
  if (init.body && !(init.body instanceof FormData) && !headers.has('content-type')) {
    headers.set('content-type', 'application/json')
  }
  const res = await fetch(path, { ...init, headers })
  if (res.status === 401) {
    unauthorizedListeners.forEach((fn) => fn())
    throw new ApiError(401, 'Passcode required')
  }
  const text = await res.text()
  const body = text ? JSON.parse(text) : null
  if (!res.ok) throw new ApiError(res.status, messageFrom(body, `Request failed (${res.status})`))
  return body as T
}

export const post = <T,>(path: string, body?: unknown) =>
  api<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })
export const put = <T,>(path: string, body?: unknown) => api<T>(path, { method: 'PUT', body: JSON.stringify(body) })

/** URL with the passcode as a query parameter, for EventSource, <img> and PDF loading. */
export function authedUrl(path: string): string {
  const pc = getPasscode()
  if (!pc) return path
  return path + (path.includes('?') ? '&' : '?') + 'passcode=' + encodeURIComponent(pc)
}
