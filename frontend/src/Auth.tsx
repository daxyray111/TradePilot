import { useEffect, useState } from 'react'
import { api, setAccess } from './api'

// "/" is for traders; "/owner" is the separate administrator portal.
const isAdminPage = () => ['/owner', '/admin'].includes(window.location.pathname.replace(/\/+$/, ''))

type Mode = 'login' | 'register' | 'verify' | 'forgot' | 'reset'
const labels: Record<string, string> = {
  full_name: 'Full name', email: 'Email', password: 'Password (8 characters or more)', otp: 'Two-factor code',
  secret_code: 'Admin secret code', token: 'Token from your email',
}

function Status() {
  const [s, setS] = useState<any>(undefined) // undefined = checking, null = backend unreachable
  useEffect(() => {
    fetch('/api/v1/status').then(r => (r.ok ? r.json() : null)).then(setS, () => setS(null))
  }, [])
  const dot = (ok: boolean | undefined, name: string) => (
    <span className="whitespace-nowrap">
      <span aria-hidden="true" className={ok === undefined ? 'text-mist' : ok ? 'text-go' : 'text-red-400'}>●</span> {name}
    </span>)
  const checking = s === undefined
  return (
    <div className="text-xs text-mist border-t border-line pt-3 space-y-1" aria-label="Connection check">
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {dot(true, 'Website')}
        {dot(checking ? undefined : s !== null, 'Server')}
        {dot(checking ? undefined : s?.database === 'ok', 'Database')}
      </div>
      {s === null && <p className="text-red-400">The website cannot reach the server. Check API_URL on the frontend and that the backend is running.</p>}
      {s && s.database !== 'ok' && <p className="text-red-400">The server is running but cannot reach the database. Check DATABASE_URL.</p>}
    </div>
  )
}

export default function Auth({ onLogin }: { onLogin: () => void }) {
  const admin = isAdminPage()
  const [mode, setMode] = useState<Mode>('login')
  const [msg, setMsg] = useState('')
  const [bad, setBad] = useState(false)
  const [busy, setBusy] = useState(false)
  const [needOtp, setNeedOtp] = useState(false)

  const base = admin ? '/auth/admin' : '/auth'
  const paths: Record<Mode, string> = {
    login: `${base}/login`,
    register: `${base}/register`,
    verify: '/auth/verify-email',
    forgot: '/auth/forgot-password',
    reset: '/auth/reset-password',
  }
  const fields: Record<Mode, string[]> = {
    login: ['email', 'password', ...(needOtp ? ['otp'] : [])],
    register: ['full_name', 'email', 'password', ...(admin ? ['secret_code'] : [])],
    verify: ['token'],
    forgot: ['email'],
    reset: ['token', 'password'],
  }
  const titles: Record<Mode, string> = {
    login: admin ? 'Admin sign in' : 'Sign in', register: admin ? 'Create admin account' : 'Create account',
    verify: 'Verify email', forgot: 'Send reset token', reset: 'Change password',
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true); setMsg(''); setBad(false)
    const body = Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v))
    try {
      const data = await api(paths[mode], body)
      if (mode === 'login') { setAccess(data.access_token); onLogin(); return }
      if (mode === 'register' && data.verified) {
        const t = await api(paths.login, { email: body.email, password: body.password })
        setAccess(t.access_token); onLogin(); return
      }
      setMode(mode === 'register' ? 'verify' : mode === 'forgot' ? 'reset' : 'login')
      setMsg(data.message)
    } catch (err) {
      const m = (err as Error).message
      if (/two-factor/i.test(m)) setNeedOtp(true)
      setMsg(m); setBad(true)
    }
    setBusy(false)
  }

  const go = (m: Mode) => { setMode(m); setMsg(''); setBad(false) }
  return (
    <main className="min-h-screen grid place-items-center p-4">
      <form key={mode} onSubmit={submit} className="panel w-full max-w-sm space-y-3">
        <h1 className="text-2xl font-semibold">TradePilot AI{admin && <span className="text-go"> Admin</span>}</h1>
        {(
          <div role="tablist" className="grid grid-cols-2 gap-1 text-sm">
            {(['login', 'register'] as const).map(k => (
              <button type="button" role="tab" key={k} aria-selected={mode === k} onClick={() => go(k)}
                className={`rounded-sm px-3 py-2 border border-line ${mode === k ? 'bg-hull text-go' : 'text-mist'}`}>
                {k === 'login' ? 'Sign in' : 'Create account'}</button>))}
          </div>
        )}
        {fields[mode].map(f => (
          <label key={f} className="block text-sm text-mist">{labels[f]}
            <input name={f} className="field" required autoFocus={f === 'email' || f === 'full_name'}
              autoComplete={f === 'password' ? (mode === 'login' ? 'current-password' : 'new-password') : f === 'email' ? 'email' : f === 'full_name' ? 'name' : 'off'}
              type={f === 'password' || f === 'secret_code' ? 'password' : f === 'email' ? 'email' : 'text'} />
          </label>
        ))}
        <button className="btn w-full" disabled={busy}>{busy ? 'Please wait…' : titles[mode]}</button>
        <p role="status" className={`text-sm ${bad ? 'text-red-400' : 'text-go'}`}>{msg}</p>
        <div className="flex flex-wrap gap-3 text-sm">
          {(mode === 'login' || mode === 'register') && (
            <button type="button" className="link" onClick={() => go('forgot')}>Forgot password?</button>
          )}
          {mode !== 'login' && mode !== 'register' && (
            <button type="button" className="link" onClick={() => go('login')}>Back to sign in</button>
          )}
          <a className="link ml-auto" href={admin ? '/' : '/owner'}>{admin ? 'Trader sign in' : 'Administrator? Sign in here'}</a>
        </div>
        <Status />
      </form>
    </main>
  )
}
