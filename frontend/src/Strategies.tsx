import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const kinds = ['ema_crossover', 'rsi_reversal', 'macd_momentum', 'bollinger_breakout', 'multi_indicator']
const nice = (k: string) => k.replace('_', ' ')
export const useStrategies = () => useQuery({ queryKey: ['strategies'], refetchInterval: 10000, queryFn: () => api<any[]>('/strategies') })

export default function Strategies() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const list = useQuery({ queryKey: ['instruments'], queryFn: () => api<{ symbol: string }[]>('/instruments') })
  const mine = useStrategies()
  const props = useQuery({ queryKey: ['proposals'], refetchInterval: 5000, queryFn: () => api<any[]>('/proposals') })
  const send = (path: string, body?: unknown, method = 'POST') => api(path, body, method)
    .then(r => setMsg(r.reason ?? 'Saved'), e => setMsg(e.message)).finally(() => qc.invalidateQueries())
  function set(s: any, active: boolean, mode: string) {
    const auto = active && mode === 'auto'
    if (auto && !window.confirm(`Let "${s.name}" place paper orders on its own, within your risk limits?`)) return
    send(`/strategies/${s.id}`, { active, mode, confirm: auto }, 'PUT')
  }
  return <>
    <form className="panel flex flex-wrap gap-3" onSubmit={e => { e.preventDefault(); send('/strategies', Object.fromEntries(new FormData(e.currentTarget))) }}>
      <input name="name" required maxLength={60} placeholder="Strategy name" aria-label="Strategy name" className="field !w-52" />
      <select name="symbol" aria-label="Instrument" className="field !w-auto">{list.data?.map(i => <option key={i.symbol}>{i.symbol}</option>)}</select>
      <select name="timeframe" aria-label="Timeframe" className="field !w-auto" defaultValue="1h">{['5m', '15m', '30m', '1h', '4h', '1d'].map(t => <option key={t}>{t}</option>)}</select>
      <select name="kind" aria-label="Rule" className="field !w-auto">{kinds.map(k => <option key={k} value={k}>{nice(k)}</option>)}</select>
      <button className="btn">Add strategy</button>
    </form>
    <p role="status">{msg}</p>
    {mine.data?.map(s => <section key={s.id} className="panel flex flex-wrap gap-3 items-center">
      <p className="flex-1"><strong>{s.name}</strong> ({s.symbol}, {s.timeframe}, {nice(s.kind)})</p>
      <select aria-label={`Mode for ${s.name}`} className="field !w-auto" value={s.mode} onChange={e => set(s, s.active, e.target.value)}>
        <option value="approval">Ask me first</option><option value="auto">Automatic (paper)</option></select>
      <button className="btn" onClick={() => set(s, !s.active, s.mode)}>{s.active ? 'Turn off' : 'Turn on'}</button>
    </section>)}
    <section className="panel"><h2 className="font-semibold">Trade proposals</h2>
      {!props.data?.length && <p className="text-mist">None yet. An active strategy proposes a trade when its rule triggers on a new candle.</p>}
      {props.data?.map(p => <p key={p.id} className="border-t border-line py-2 flex flex-wrap gap-3">
        <span>{p.strategy}: {p.side} {p.symbol}, {p.status}{p.reason ? ` (${p.reason})` : ''}</span>
        {p.status === 'pending' && <><button className="link" onClick={() => send(`/proposals/${p.id}/approve`)}>Approve</button>
          <button className="link" onClick={() => send(`/proposals/${p.id}/decline`)}>Decline</button></>}
      </p>)}
    </section>
  </>
}
