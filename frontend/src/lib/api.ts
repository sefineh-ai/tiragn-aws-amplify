import { accessToken } from './backend'

const BASE = `${import.meta.env.TIRAGN_API_URL || ''}/api/v1`
/** Absolute URL of a public API path, for plain links (e.g. the report signing key). */
export const apiUrl = (p: string) => `${BASE}${p}`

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
}

/** Plain sentences for the errors people actually hit. */
const FRIENDLY: Record<string, string> = {
  network: "We can't reach Tiragn right now. Check your connection and try again.",
  token_expired: 'Your session has expired. Please sign in again.',
  case_already_claimed: 'Another radiologist claimed this case a moment ago.',
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const token = await accessToken()
  const headers = new Headers(init.headers)
  if (token) headers.set('authorization', `Bearer ${token}`)
  let body = init.body
  if (init.json !== undefined) {
    headers.set('content-type', 'application/json')
    body = JSON.stringify(init.json)
  }
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { ...init, headers, body })
  } catch {
    throw new ApiError(0, 'network', FRIENDLY.network)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  const data = text ? safeJson(text) : null
  if (!res.ok) {
    const err = (data as { error?: { code: string; message: string; details?: unknown } } | null)?.error
    const code = err?.code ?? `http_${res.status}`
    let message = FRIENDLY[code] ?? err?.message ?? 'Something went wrong.'
    const retryAt = (err?.details as { retry_at?: string | null } | undefined)?.retry_at
    if (code === 'daily_upload_limit' && retryAt) {
      const when = new Date(retryAt).toLocaleString(undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' })
      message += ` You can upload this file from ${when}.`
    }
    throw new ApiError(res.status, code, message, err?.details)
  }
  return data as T
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export const get = <T,>(p: string) => api<T>(p)
export const post = <T,>(p: string, json?: unknown) => api<T>(p, { method: 'POST', json: json ?? {} })
export const put = <T,>(p: string, json: unknown) => api<T>(p, { method: 'PUT', json })
export const patch = <T,>(p: string, json: unknown) => api<T>(p, { method: 'PATCH', json })
export const del = <T,>(p: string) => api<T>(p, { method: 'DELETE' })

export async function downloadCsv(path: string, filename: string) {
  const token = await accessToken()
  const res = await fetch(`${BASE}${path}`, { headers: token ? { authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, 'export_failed', 'Export failed.')
  const url = URL.createObjectURL(await res.blob())
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  a.click()
  URL.revokeObjectURL(url)
}
