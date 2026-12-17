const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? 'http://localhost:8000/api'

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, { headers: { 'Content-Type': 'application/json' }, ...init })
  } catch {
    throw new ApiError(0, 'network', 'Cannot reach the FaultMemento backend at ' + BASE)
  }
  const body = await res.json().catch(() => null)
  if (!res.ok) {
    const d = body?.detail
    if (d && typeof d === 'object' && 'message' in d) throw new ApiError(res.status, d.error_code, d.message)
    const msg = Array.isArray(d) ? d.map((e: { msg: string; loc: string[] }) => `${e.loc?.slice(-1)}: ${e.msg}`).join('; ') : String(d ?? res.statusText)
    throw new ApiError(res.status, 'error', msg)
  }
  return body as T
}

export const api = {
  get: <T,>(p: string) => request<T>(p),
  post: <T,>(p: string, data?: unknown) => request<T>(p, { method: 'POST', body: data === undefined ? undefined : JSON.stringify(data) }),
}
