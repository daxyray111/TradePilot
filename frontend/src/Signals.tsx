import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const n = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 4 })

export default function Signals() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const list = useQuery({ queryKey: ['instruments'], queryFn: () => api<{ symbol: string }[]>('/instruments') })
  const { data = [] } = useQuery({ queryKey: ['signals'], queryFn: () => api<any[]>('/ai/signals') })
  async function run(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setBusy(true); setMsg('')
    try { await api('/ai/analyze', Object.fromEntries(new FormData(e.currentTarget))); await qc.invalidateQueries({ queryKey: ['signals'] }) }
    catch (err) { setMsg((err as Error).message) }
    setBusy(false)
  }
  return <>
    <form onSubmit={run} className="panel flex flex-wrap gap-3">
      <select name="symbol" aria-label="Instrument" className="field !w-auto">{list.data?.map(i => <option key={i.symbol}>{i.symbol}</option>)}</select>
      <select name="timeframe" aria-label="Timeframe" className="field !w-auto" defaultValue="1h">{['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M'].map(t => <option key={t}>{t}</option>)}</select>
      <button className="btn" disabled={busy}>{busy ? 'Analyzing…' : 'Analyze market'}</button>
      <p role="status">{msg}</p>
    </form>
    <p className="text-mist text-sm">Signals are estimates from past prices, not guarantees. Confidence shows how many checks agree, not the chance of profit.</p>
    {!data.length && <p className="panel text-mist">No signals yet. Choose an instrument and analyze it.</p>}
    {data.map(s => <article key={s.id} className="panel space-y-2">
      <h2 className="text-xl font-semibold"><span className={s.direction === 'BUY' ? 'text-go' : s.direction === 'SELL' ? 'text-red-400' : 'text-amber-300'}>{s.direction}</span> {s.symbol}, {s.timeframe}</h2>
      <p>{s.explanation}</p>
      {s.stop_loss != null && <p>Entry {n(s.entry_zone[0])} to {n(s.entry_zone[1])}. Stop-loss {n(s.stop_loss)}. Take-profit {n(s.take_profit)}. Reward to risk {s.risk_reward} to 1. {s.invalidation} </p>}
      {s.price != null && <p className="text-sm text-mist">Confidence {s.confidence}%. Trend {s.trend}. Support {n(s.support)}, resistance {n(s.resistance)}. ATR {s.volatility_atr_pct}%. Volume {s.volume_vs_average ?? '—'} times average. Pattern: {s.candle_pattern}.</p>}
      {s.indicators && <p className="text-sm text-mist">{Object.entries(s.indicators).map(([k, v]) => `${k}: ${v}`).join('; ')}</p>}
      {s.ai_commentary && <p className="border-l-4 border-go pl-3 whitespace-pre-wrap">{s.ai_commentary}</p>}
      <p className="text-sm text-mist">{new Date(s.created_at).toLocaleString()}. {new Date(s.expires_at) < new Date() ? 'Expired.' : `Expires ${new Date(s.expires_at).toLocaleString()}.`} Source: {s.data_source}.</p>
    </article>)}
  </>
}
