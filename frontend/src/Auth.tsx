import { useState } from 'react'
import { api, setAccess } from './api'

const modes = {
  login: { title: 'Log in', fields: ['email', 'password', 'otp'], path: '/auth/login' },
  register: { title: 'Create account', fields: ['full_name', 'email', 'password'], path: '/auth/register' },
  forgot: { title: 'Send reset token', fields: ['email'], path: '/auth/forgot-password' },
  reset: { title: 'Change password', fields: ['token', 'password'], path: '/auth/reset-password' },
}
const labels: Record<string, string> = { full_name: 'Full name', email: 'Email', password: 'Password (12 characters or more)', otp: 'Two-factor code (if enabled)', token: 'Token from your email' }

const adminPage = location.pathname.replace(/\/+$/, '') === '/admin'

export default function Auth({ onLogin }: { onLogin: () => void }) {
  const [mode, setMode] = useState<keyof typeof modes>('login')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const m = modes[mode]
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true); setMsg('')
    const body: Record<string, string> = Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v) as [string, string][])
    if (mode === 'login') body.portal = adminPage ? 'admin' : 'user'
    try {
      const data = await api(m.path, body)
      if (mode === 'login') { setAccess(data.access_token); onLogin() }
      else { // move to the next step and keep the message visible
        setMsg(data.message)
        setMode(({ register: 'login', forgot: 'reset', reset: 'login' } as const)[mode])
      }
    } catch (err) { setMsg((err as Error).message) }
    setBusy(false)
  }
  return (
    <main className="min-h-screen grid place-items-center p-4">
      <form key={mode} onSubmit={submit} className="panel w-full max-w-sm space-y-3">
        <h1 className="text-2xl font-semibold">TradePilot AI{adminPage && ' Administration'}</h1>
        {m.fields.map(f => (
          <label key={f} className="block text-sm text-mist">{labels[f]}
            <input name={f} className="field" required={f !== 'otp'}
              type={f === 'password' ? 'password' : f === 'email' ? 'email' : 'text'} />
          </label>
        ))}
        <button className="btn w-full" disabled={busy}>{adminPage && mode === 'login' ? 'Administrator log in' : m.title}</button>
        <p role="status" className="text-sm">{msg}</p>
        {import.meta.env.DEV && mode === 'reset' &&
          <p className="text-sm text-mist">Testing on your computer without email set up? Open the newest file in backend/outbox and copy the token.</p>}
        <div className="flex flex-wrap gap-3 text-sm">
          {(Object.keys(modes) as (keyof typeof modes)[]).filter(k => k !== mode && !(adminPage && k === 'register')).map(k => (
            <button type="button" key={k} className="link" onClick={() => { setMode(k); setMsg('') }}>{modes[k].title}</button>
          ))}
        </div>
      </form>
    </main>
  )
}
