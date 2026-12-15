import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from './api'

const kinds = ['ema_crossover', 'rsi_reversal', 'macd_momentum', 'bollinger_breakout', 'multi_indicator']
const labels: [string, string][] = [['total_return_pct', 'Total return %'], ['buy_and_hold_pct', 'Buy and hold %'],
  ['max_drawdown_pct', 'Max drawdown %'], ['trades', 'Trades'], ['win_rate_pct', 'Win rate %'], ['profit_factor', 'Profit factor'],
  ['average_r', 'Average R'], ['sharpe', 'Sharpe'], ['sortino', 'Sortino'], ['net_pnl', 'Net P/L']]
const Stats = ({ data }: { data: any }) => <dl className="grid grid-cols-2 md:grid-cols-5 gap-3">
  {labels.filter(([k]) => k in data).map(([k, name]) => <div key={k}><dt className="text-mist text-sm">{name}</dt><dd>{data[k] ?? 'n/a'}</dd></div>)}</dl>

function Curve({ points }: { points: { equity: number }[] }) {
  const v = points.map(p => p.equity), lo = Math.min(...v), span = Math.max(...v) - lo || 1
  return <svg viewBox="0 0 600 160" preserveAspectRatio="none" className="w-full h-40 text-go" role="img" aria-label="Backtest equity curve">
    <polyline fill="none" stroke="currentColor" points={v.map((y, i) => `${i * 600 / (v.length - 1)},${155 - (y - lo) / span * 150}`).join(' ')} /></svg>
}

export function Report() {
  const { data, error } = useQuery({ queryKey: ['performance'], queryFn: () => api('/analytics/performance') })
  return <section className="panel space-y-3"><h2 className="font-semibold">Closed paper trades</h2>
    {error ? <p>{error.message}</p> : data && <><Stats data={data} />
      {data.by_symbol.map((s: any) => <p key={s.symbol} className="border-t border-line py-2">{s.symbol}: {s.trades} trades, net {s.net_pnl}</p>)}</>}
  </section>
}

export default function Backtesting() {
  const list = useQuery({ queryKey: ['instruments'], queryFn: () => api<{ symbol: string }[]>('/instruments') })
  const [result, setResult] = useState<any>(null)
  const [msg, setMsg] = useState('')
  const run = (body: unknown) => { setMsg('Running…'); setResult(null)
    api('/backtests', body).then(r => { setResult(r); setMsg('') }, e => setMsg(e.message)) }
  return <>
    <form className="panel flex flex-wrap gap-3" onSubmit={e => { e.preventDefault(); run(Object.fromEntries(new FormData(e.currentTarget))) }}>
      <select name="symbol" aria-label="Instrument" className="field !w-auto">{list.data?.map(i => <option key={i.symbol}>{i.symbol}</option>)}</select>
      <select name="timeframe" aria-label="Timeframe" className="field !w-auto" defaultValue="1h">{['5m', '15m', '30m', '1h', '4h', '1d'].map(t => <option key={t}>{t}</option>)}</select>
      <select name="kind" aria-label="Rule" className="field !w-auto">{kinds.map(k => <option key={k} value={k}>{k.replace('_', ' ')}</option>)}</select>
      <button className="btn">Run backtest</button>
    </form>
    <p role="status">{msg}</p>
    {result && <section className="panel space-y-3">
      <p><strong>Backtested, not real or paper results.</strong> {new Date(result.from * 1000).toLocaleDateString()} to {new Date(result.to * 1000).toLocaleDateString()}, data from {result.source}. Past results do not predict future ones.</p>
      <Stats data={result} /><Curve points={result.curve} />
    </section>}
  </>
}
