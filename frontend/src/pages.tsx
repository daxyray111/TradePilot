import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import Chart from './Chart'

export type User = { id: number; email: string; full_name: string; trading_mode: string; two_factor: boolean; roles: string[] }

export function Markets() {
  const { data, error } = useQuery({ queryKey: ['prices'], refetchInterval: 10000,
    queryFn: () => api<{ source: string; prices: { symbol: string; price: string; change_percent: string }[] }>('/markets/prices') })
  return <>
    <section className="panel overflow-x-auto">
      {error && <p role="alert">{error.message}. {data && 'Prices below are out of date.'}</p>}
      <table className="w-full text-sm text-left"><thead><tr className="text-mist"><th>Instrument</th><th>Price (USDT)</th><th>24h change</th></tr></thead>
        <tbody>{data?.prices.map(p => <tr key={p.symbol} className="border-t border-line"><td className="py-2">{p.symbol}</td>
          <td>{Number(p.price).toLocaleString(undefined, { maximumFractionDigits: 4 })}</td>
          <td className={Number(p.change_percent) < 0 ? 'text-red-400' : 'text-go'}>{Number(p.change_percent).toFixed(2)}%</td></tr>)}</tbody>
      </table>
      <p className="text-sm text-mist">Source: {data?.source ?? 'loading'}</p>
    </section>
    <Chart />
  </>
}

export function Settings({ user }: { user: User }) {
  const qc = useQueryClient()
  const [name, setName] = useState(user.full_name)
  const [msg, setMsg] = useState('')
  const [secret, setSecret] = useState('')
  const [code, setCode] = useState('')
  const act = (fn: () => Promise<unknown>) => async () => {
    try { await fn(); qc.invalidateQueries({ queryKey: ['me'] }) } catch (e) { setMsg((e as Error).message) }
  }
  return (
    <section className="panel max-w-md space-y-3">
      <label className="block text-sm text-mist">Full name<input className="field text-ink" value={name} onChange={e => setName(e.target.value)} /></label>
      <button className="btn" onClick={act(async () => { await api('/users/me', { full_name: name }, 'PUT'); setMsg('Name saved') })}>Save name</button>
      <h2 className="font-semibold pt-3">Two-factor authentication</h2>
      {user.two_factor ? <p>Enabled</p> : !secret
        ? <button className="btn" onClick={act(async () => setSecret((await api('/auth/2fa/setup', undefined, 'POST')).secret))}>Set up two-factor</button>
        : <>
          <p className="text-sm break-all">Add this key to your authenticator app, then enter the 6-digit code: <strong>{secret}</strong></p>
          <input aria-label="6-digit code" inputMode="numeric" className="field" value={code} onChange={e => setCode(e.target.value)} />
          <button className="btn" onClick={act(async () => { await api('/auth/2fa/verify', { code }); setMsg('Two-factor enabled') })}>Turn on two-factor</button>
        </>}
      <p role="status" className="text-sm">{msg}</p>
    </section>
  )
}

export function Admin() {
  const { data = [], error } = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/admin/users') })
  return (
    <section className="panel overflow-x-auto">
      {error && <p>{error.message}</p>}
      <table className="w-full text-sm text-left"><thead><tr className="text-mist"><th>Name</th><th>Email</th><th>Roles</th></tr></thead>
        <tbody>{data.map(u => <tr key={u.id} className="border-t border-line"><td className="py-2 pr-4">{u.full_name}</td><td className="pr-4">{u.email}</td><td>{u.roles.join(', ')}</td></tr>)}</tbody>
      </table>
    </section>
  )
}
