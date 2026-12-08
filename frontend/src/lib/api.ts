/** Thin fetch wrapper. The access token lives only in memory; the refresh token is
 * an HTTP-only cookie the browser sends to /api/v1/auth. One silent refresh is
 * attempted on a 401 before giving up. */

export class ApiError extends Error {
  status: number
  code: string
  details: unknown
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
  fieldErrors(): Record<string, string> {
    if (!Array.isArray(this.details)) return {}
    return Object.fromEntries(
      (this.details as { field: string; message: string }[]).map((d) => [d.field, d.message.replace(/^Value error, /, '')]),
    )
  }
}

let accessToken: string | null = null
let refreshing: Promise<boolean> | null = null
let onSessionLost: (() => void) | null = null

export const session = {
  set(token: string | null) {
    accessToken = token
  },
  get hasToken() {
    return accessToken !== null
  },
  onLost(cb: () => void) {
    onSessionLost = cb
  },
}

export async function refreshSession(): Promise<boolean> {
  refreshing ??= fetch('/api/v1/auth/refresh', { method: 'POST', credentials: 'same-origin' })
    .then(async (r) => {
      if (!r.ok) return false
      accessToken = (await r.json()).access_token
      return true
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null
    })
  return refreshing
}

async function parse(res: Response): Promise<never> {
  let body: { error?: { code: string; message: string; details?: unknown } } = {}
  try {
    body = await res.json()
  } catch {
    /* non-JSON error */
  }
  const err = body.error
  throw new ApiError(res.status, err?.code ?? 'error', err?.message ?? 'Something went wrong. Please try again.', err?.details)
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers)
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
  let body = init.body
  if (init.json !== undefined) {
    headers.set('Content-Type', 'application/json')
    body = JSON.stringify(init.json)
  }
  const res = await fetch(`/api/v1${path}`, { ...init, headers, body, credentials: 'same-origin' })

  if (res.status === 401 && retry && !path.startsWith('/auth/')) {
    if (await refreshSession()) return api<T>(path, init, false)
    accessToken = null
    onSessionLost?.()
  }
  if (!res.ok) return parse(res)
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

/** Authenticated download (the file endpoint needs the bearer token, so a plain link won't do). */
export async function openFile(path: string, downloadAs?: string): Promise<void> {
  const go = () => fetch(`/api/v1${path}`, { headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {} })
  let res = await go()
  if (res.status === 401 && (await refreshSession())) res = await go()
  if (!res.ok) return parse(res)
  const url = URL.createObjectURL(await res.blob())
  if (downloadAs) {
    const a = document.createElement('a')
    a.href = url
    a.download = downloadAs
    document.body.appendChild(a)
    a.click()
    a.remove()
  } else {
    window.open(url, '_blank', 'noopener')
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}
