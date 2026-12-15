import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const labels: Record<string, string> = { risk_per_trade_pct: 'Risk per trade (%)', max_daily_loss_pct: 'Daily loss limit (%)', max_drawdown_pct: 'Maximum drawdown (%)', min_reward_risk: 'Minimum reward to risk', max_position_pct: 'Largest position (% of equity)', max_exposure_pct: 'Total exposure (%)', max_positions: 'Open positions' }

export default function Risk() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const { data: p, error } = useQuery({ queryKey: ['risk'], refetchInterval: 5000, queryFn: () => api('/risk/profile') })
  const events = useQuery({ queryKey: ['events'], refetchInterval: 5000, queryFn: () => api<any[]>('/risk/events') })
  const send = (path: string, body: unknown, method = 'POST') => api(path, body, method)
    .then(() => setMsg('Saved'), e => setMsg(e.message)).finally(() => qc.invalidateQueries())
  return <>
    {error && <p role="alert">{error.message}</p>}
    {/* the kill switch stays available even if prices fail */}
    <section className="panel flex flex-wrap gap-3 items-center">
      <button className="btn !bg-red-500" onClick={() => send('/risk/kill-switch', { active: true })}>Stop all new buying</button>
      <button className="link" onClick={() => send('/risk/kill-switch', { active: false })}>Allow buying again</button>
      <p>{p ? (p.kill_switch ? 'Kill switch is on.' : 'Kill switch is off.') : ''} Stop-losses stay active.</p>
      {p && <p>Down {p.daily_loss_pct}% today, {p.drawdown_pct}% from peak.</p>}
      <button className="link" onClick={() => send('/risk/reset-drawdown', undefined)}>Reset drawdown peak</button>
      <p role="status">{msg}</p>
    </section>
    {p && <form className="panel grid sm:grid-cols-2 gap-3" onSubmit={e => { e.preventDefault(); send('/risk/profile', Object.fromEntries(new FormData(e.currentTarget)), 'PUT') }}>
      {Object.entries(labels).map(([k, label]) => <label key={k}>{label}<input name={k} type="number" step="any" required defaultValue={Number(p[k])} className="field" /></label>)}
      <button className="btn">Save limits</button>
      <p aria-live="polite" className="sm:col-span-2">{msg}</p>
    </form>}
    <section className="panel"><h2 className="font-semibold">Risk events</h2>
      <ul>{events.data?.map((e, i) => <li key={i} className="border-t border-line py-2 text-sm">{new Date(e.created_at).toLocaleString()}: {e.message}</li>)}</ul>
      {!events.data?.length && <p className="text-mist">Nothing recorded yet.</p>}
    </section>
  </>
}
