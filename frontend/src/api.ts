let access = ''
let pending: Promise<boolean> | null = null
export const setAccess = (t: string) => { access = t }

// One refresh at a time (also across tabs): the server treats a reused refresh token as theft.
export function refresh(): Promise<boolean> {
  const run = async () => {
    const r = await fetch('/api/v1/auth/refresh', { method: 'POST' })
    access = r.ok ? (await r.json()).access_token : ''
    return r.ok
  }
  pending ??= (navigator.locks ? navigator.locks.request('refresh', run) : run())
    .finally(() => { pending = null }) as Promise<boolean>
  return pending
}

// Shows that a click was received, and blocks a second click until the server answers.
let working = 0
async function tracked<T>(show: boolean, run: () => Promise<T>): Promise<T> {
  if (!show) return run()
  const button = document.activeElement instanceof HTMLButtonElement ? document.activeElement : null
  button?.setAttribute('aria-busy', 'true')
  document.body.dataset.working = String(++working)
  try { return await run() } finally {
    button?.removeAttribute('aria-busy')
    if (--working) document.body.dataset.working = String(working)
    else delete document.body.dataset.working
  }
}

const request = (url: string, init: RequestInit) => fetch(url, init)
  .catch(() => { throw new Error('The server could not be reached.') })

export async function api<T = any>(path: string, body?: unknown, method = body ? 'POST' : 'GET'): Promise<T> {
  const send = () => request('/api/v1' + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(access && { Authorization: `Bearer ${access}` }) },
    body: body ? JSON.stringify(body) : undefined,
  })
  const show = method !== 'GET' || path.startsWith('/ai/scan')
  const r = await tracked(show, async () => {
    const first = await send()
    if (first.status !== 401 || !access) return first
    if (await refresh()) return send()
    window.dispatchEvent(new Event('session-ended'))
    return first
  })
  const data = r.status === 204 ? null : await r.json().catch(() => null)
  if (!r.ok) {
    const d = data?.detail
    throw new Error(Array.isArray(d) ? d.map((e: any) => `${e.loc.at(-1)}: ${e.msg}`).join('. ') : d ?? 'The server could not be reached.')
  }
  return data as T
}
