import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const money = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 4 })

export default function Scanner() {
  const [frame, setFrame] = useState('1h')
  const [data, setData] = useState<any>(null)
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const qc = useQueryClient()
  const open = (symbol: string) => { setMsg(`Analyzing ${symbol}…`)
    api('/ai/analyze', { symbol, timeframe: data.timeframe }).then(async () => {
      await qc.invalidateQueries({ queryKey: ['signals'] }); setMsg('')
      document.getElementById('signals')?.scrollIntoView({ behavior: 'smooth' })
    }, e => setMsg(e.message)) }
  const scan = () => { setBusy(true); setMsg(''); setData(null)
    api(`/ai/scan?timeframe=${frame}`).then(setData, e => setMsg(e.message)).finally(() => setBusy(false)) }
  const top = data?.results[0]?.direction === 'BUY' ? data.results[0] : null
  return <>
    <div className="panel flex flex-wrap gap-3 items-center">
      <select aria-label="Timeframe" className="field !w-auto" value={frame} onChange={e => { setFrame(e.target.value); setData(null) }}>
        {['5m', '15m', '30m', '1h', '4h', '1d'].map(t => <option key={t}>{t}</option>)}</select>
      <button className="btn" disabled={busy} onClick={scan}>{busy ? 'Scanning…' : 'Scan markets'}</button>
      <span className="text-mist">Ranks every instrument by how many indicators agree. It does not predict profit.</span>
    </div>
    <p role="status">{msg}</p>
    {data && <>
      <section className="panel">{top ? <>
        <h2 className="text-lg font-semibold text-go">Strongest buy setup: {top.symbol}</h2>
        <p>{top.explanation}</p>
        <p>Entry {money(top.entry_zone[0])} to {money(top.entry_zone[1])}, stop-loss {money(top.stop_loss)}, take-profit {money(top.take_profit)}</p>
        {top.ai_commentary && <p className="text-mist">{top.ai_commentary}</p>}
      </> : <p>No clear buy setup right now. Waiting is a reasonable choice.</p>}</section>
      <section className="panel overflow-x-auto"><table className="w-full text-left whitespace-nowrap">
        <thead><tr className="text-mist">{['Instrument', 'Signal', 'Agreement', 'Trend', 'Volatility', 'Why'].map(h => <th key={h} className="pr-4 font-medium">{h}</th>)}</tr></thead>
        <tbody>{data.results.map((r: any) => <tr key={r.symbol} className="border-t border-line">
          <td className="py-2 pr-4"><button className="link" title="Show the full signal" onClick={() => open(r.symbol)}>{r.symbol}</button></td>
          <td className={`pr-4 font-semibold ${r.direction === 'BUY' ? 'text-go' : r.direction === 'SELL' ? 'text-red-400' : 'text-mist'}`}>{r.direction}</td>
          <td className="pr-4">{r.confidence}%</td><td className="pr-4">{r.trend ?? 'n/a'}</td>
          <td className="pr-4">{r.volatility_atr_pct == null ? 'n/a' : `${r.volatility_atr_pct}%`}</td>
          <td className="whitespace-normal min-w-64">{r.explanation}</td></tr>)}</tbody>
      </table>
      <p className="text-mist">Source: {data.source ?? 'none'}, {data.timeframe} candles.{data.failed.length ? ` No data for ${data.failed.join(', ')}.` : ''}</p></section>
    </>}
  </>
}
