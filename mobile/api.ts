const BASE = (process.env.EXPO_PUBLIC_API_URL ?? '') + '/api/v1'
let access = '' // memory only; the refresh token stays in the system cookie store
let pending: Promise<boolean> | null = null

// One refresh at a time: the server treats a reused refresh token as theft.
export function refresh(): Promise<boolean> {
  pending ??= fetch(BASE + '/auth/refresh', { method: 'POST', credentials: 'include' })
    .then(async r => { access = r.ok ? (await r.json()).access_token : ''; return r.ok })
    .finally(() => { pending = null })
  return pending
}

export async function api<T = any>(path: string, body?: unknown, method = body ? 'POST' : 'GET'): Promise<T> {
  const send = () => fetch(BASE + path, {
    method, credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(access ? { Authorization: `Bearer ${access}` } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  })
  let r = await send()
  if (r.status === 401 && access && (await refresh())) r = await send()
  const data = r.status === 204 ? null : await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'Request failed')
  return data as T
}

export async function login(email: string, password: string, otp: string) {
  access = (await api('/auth/login', { email, password, otp: otp || null })).access_token
}

export async function logout() {
  await api('/auth/logout', undefined, 'POST')
  access = ''
}
