import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AreaSeries, CandlestickSeries, HistogramSeries, LineSeries, createChart, type IChartApi, type UTCTimestamp } from 'lightweight-charts'
import { api } from './api'

const frames = ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M']
type Data = { source: string; stale: boolean; candles: { time: UTCTimestamp; open: number; high: number; low: number; close: number; volume: number }[]; indicators: Record<string, (number | null)[]> }

export default function Chart({ selected, onSelect }: { selected?: string; onSelect?: (s: string) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const chart = useRef<{ api: IChartApi; set: (d: Data) => void } | null>(null)
  const [own, setOwn] = useState('BTCUSDT')
  const symbol = selected ?? own, setSymbol = onSelect ?? setOwn
  const [frame, setFrame] = useState('1h')
  const [area, setArea] = useState(false)
  const list = useQuery({ queryKey: ['instruments'], queryFn: () => api<{ symbol: string; name: string }[]>('/instruments') })
  const { data, error } = useQuery({ queryKey: ['candles', symbol, frame], refetchInterval: 5000,
    queryFn: () => api<Data>(`/markets/candles?symbol=${symbol}&timeframe=${frame}`) })

  useEffect(() => { // rebuilt only when the instrument or timeframe changes, so zoom survives refreshes
    const c = createChart(box.current!, { autoSize: true, timeScale: { timeVisible: true },
      layout: { background: { color: 'transparent' }, textColor: '#8494ad' },
      grid: { vertLines: { color: 'rgba(128,140,160,0.18)' }, horzLines: { color: 'rgba(128,140,160,0.18)' } } })
    const line = area ? c.addSeries(AreaSeries, { lineColor: '#2f7fe0', topColor: 'rgba(47,127,224,0.3)', bottomColor: 'rgba(47,127,224,0)' }) : null
    const price = line ? null : c.addSeries(CandlestickSeries, { upColor: '#34c38f', downColor: '#f0716b', borderVisible: false })
    const volume = c.addSeries(HistogramSeries, { priceScaleId: 'vol', color: '#3b5a8a' })
    c.priceScale('vol').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
    const lines = ([['ema20', '#f2c14e'], ['sma50', '#6ea8fe']] as const).map(([key, color]) =>
      [key, c.addSeries(LineSeries, { color, lineWidth: 1, title: key.toUpperCase() })] as const)
    chart.current = { api: c, set: d => {
      price?.setData(d.candles)
      line?.setData(d.candles.map(k => ({ time: k.time, value: k.close })))
      volume.setData(d.candles.map(k => ({ time: k.time, value: k.volume })))
      lines.forEach(([key, s]) => s.setData(d.candles.flatMap((k, i) => {
        const v = d.indicators[key][i]
        return v == null ? [] : [{ time: k.time, value: v }]
      })))
    } }
    return () => { c.remove(); chart.current = null }
  }, [symbol, frame, area])
  useEffect(() => { if (data) chart.current?.set(data) }, [data, symbol, frame, area])

  const last = (k: string) => data?.indicators[k].at(-1)?.toLocaleString(undefined, { maximumFractionDigits: 2 }) ?? '—'
  return (
    <section className="panel">
      <div className="flex flex-wrap gap-1 mb-2 items-center">
        <select aria-label="Instrument" className="field !w-auto mr-2" value={symbol} onChange={e => setSymbol(e.target.value)}>
          {list.data?.map(i => <option key={i.symbol} value={i.symbol}>{i.symbol}</option>)}
        </select>
        <button className="link mr-2" onClick={() => setArea(!area)}>{area ? 'Show candles' : 'Show area'}</button>
        {frames.map(f => <button key={f} onClick={() => setFrame(f)} aria-pressed={f === frame}
          className={`px-2 py-1 rounded text-sm cursor-pointer ${f === frame ? 'bg-go text-hull' : 'text-mist'}`}>{f}</button>)}
      </div>
      <div ref={box} className="h-[26rem]" />
      {error && <p role="alert">{error.message}</p>}
      {data?.stale && <p role="alert" className="text-amber-300">The provider is unreachable. These are stored prices and may be out of date.</p>}
      <p className="text-sm mt-2">RSI {last('rsi14')}, MACD {last('macd')} (signal {last('macd_signal')}), ATR {last('atr14')}, Stochastic {last('stoch14')}</p>
      <p className="text-sm text-mist">Source: {data?.source ?? 'loading'}. Indicators include the candle still forming.</p>
    </section>
  )
}
