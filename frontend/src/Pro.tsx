import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { AreaSeries, CandlestickSeries, HistogramSeries, LineSeries, createChart, type IChartApi, type IPriceLine, type ISeriesApi, type Time, type UTCTimestamp } from 'lightweight-charts'
import { api } from './api'
import { Orders, Positions } from './Trade'
import Scanner from './Scanner'
import Signals from './Signals'
import Strategies from './Strategies'
import Backtesting from './Analytics'

type Bar = { time: UTCTimestamp; open: number; high: number; low: number; close: number; volume: number }
type Data = { source: string; stale: boolean; candles: Bar[]; indicators: Record<string, (number | null)[]> }
const frames = ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M']
const UP = '#26a69a', DOWN = '#ef5350', BLUE = '#2962ff', ORANGE = '#ff9800', RED = '#f23645', PURPLE = '#9575cd'
const esc = (s: string) => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]!))
const compact = (v: number) => v >= 1e9 ? (v / 1e9).toFixed(3) + 'B' : v >= 1e6 ? (v / 1e6).toFixed(3) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(3) + 'K' : v.toFixed(2)
const tint = (c: string, t: string) => `<span style="color:${c}">${t}</span>`
type Mode = '' | 'line' | 'trend'
const fmt = (v: number | null | undefined) => v == null ? '—' : v.toLocaleString(undefined, { maximumFractionDigits: v < 10 ? 5 : 2 })
const tidy = (v: number, d = 6) => String(+v.toFixed(d))
const key = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10)
const useCandles = (symbol: string, frame: string, every = 5000) => useQuery({ queryKey: ['candles', symbol, frame], refetchInterval: every,
  queryFn: () => api<Data>(`/markets/candles?symbol=${symbol}&timeframe=${frame}`) })

function Tool({ label, path, on, onClick }: { label: string; path: string; on?: boolean; onClick: () => void }) {
  return <button title={label} aria-label={label} aria-pressed={on} onClick={onClick} className={`p-2 rounded ${on ? 'bg-hull text-go' : 'text-mist'}`}>
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><path d={path} /></svg></button>
}

function ProChart({ symbol, frame, area }: { symbol: string; frame: string; area: boolean }) {
  const box = useRef<HTMLDivElement>(null)
  const ref = useRef<{ c: IChartApi; set: (d: Data) => void; price: ISeriesApi<any>; marks: IPriceLine[]; drawn: ISeriesApi<'Line'>[] } | null>(null)
  const mode = useRef<Mode>('')
  const first = useRef<{ time: Time; price: number } | null>(null)
  const [tool, setTool] = useState<Mode>('')
  const [bands, setBands] = useState(true)
  const { data, error } = useCandles(symbol, frame)
  mode.current = tool
  const pick = (m: Mode) => { first.current = null; setTool(tool === m ? '' : m) }

  useEffect(() => {
    const grid = { color: 'rgba(128,140,160,0.10)' }, edge = 'rgba(128,140,160,0.25)'
    const c = createChart(box.current!, { autoSize: true, timeScale: { timeVisible: true, borderColor: edge }, rightPriceScale: { borderColor: edge },
      grid: { vertLines: grid, horzLines: grid }, layout: { background: { color: 'transparent' }, textColor: '#787b86', panes: { separatorColor: edge } } })
    const price: ISeriesApi<any> = area ? c.addSeries(AreaSeries, { lineColor: BLUE, topColor: 'rgba(41,98,255,0.3)', bottomColor: 'rgba(41,98,255,0)' })
      : c.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, wickUpColor: UP, wickDownColor: DOWN, borderVisible: false })
    const volume = c.addSeries(HistogramSeries, { priceScaleId: 'vol', priceLineVisible: false, lastValueVisible: false })
    c.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })
    const line = (color: string, pane = 0) => c.addSeries(LineSeries, { color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false }, pane)
    const lines: [string, ISeriesApi<'Line'>][] = [['ema20', line(ORANGE)], ['sma50', line(RED)],
      ...(bands ? [['bb_upper', line(BLUE)], ['bb_lower', line(BLUE)]] as [string, ISeriesApi<'Line'>][] : [])]
    const hist = c.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, 1)
    lines.push(['macd', line(BLUE, 1)], ['macd_signal', line(ORANGE, 1)], ['rsi14', line(PURPLE, 2)])
    const rsi = lines[lines.length - 1][1]
    for (const level of [30, 70]) rsi.createPriceLine({ price: level, color: '#4b5d7a', lineStyle: 2, axisLabelVisible: false, title: '' })
    c.panes().forEach((p, i) => p.setStretchFactor(i ? 1 : 3.5))

    // text on each pane, like the legend lines of a professional terminal
    const legends = [0, 1, 2].map(i => {
      const el = document.createElement('div')
      el.style.cssText = 'position:absolute;left:8px;top:4px;z-index:3;font-size:12px;line-height:1.55;pointer-events:none'
      const host = c.panes()[i]?.getHTMLElement()
      if (host) { host.style.position = 'relative'; host.appendChild(el) }
      return el
    })
    let cur: Data | null = null
    const paint = (i: number) => {
      const d = cur, b = d?.candles[i]
      if (!d || !b) return
      const prev = d.candles[i - 1]?.close ?? b.open, chg = b.close - prev
      const tone = b.close < b.open ? DOWN : UP
      const v = (k: string) => d.indicators[k][i]
      const two = (x: number | null | undefined) => x == null ? '—' : x.toFixed(2)
      const hv = v('macd') != null && v('macd_signal') != null ? v('macd')! - v('macd_signal')! : null
      legends[0].innerHTML = `<div><strong>${esc(symbol)}</strong> · ${frame} · <span style="color:var(--color-mist)">${esc(d.source)}</span></div>`
        + tint(tone, `<div>O ${fmt(b.open)} H ${fmt(b.high)} L ${fmt(b.low)} C ${fmt(b.close)} ${chg >= 0 ? '+' : ''}${fmt(chg)} (${(prev ? chg / prev * 100 : 0).toFixed(2)}%)</div>`)
        + `<div style="color:var(--color-mist)">Vol ${tint(tone, compact(b.volume))}</div>`
        + `<div>${tint(ORANGE, 'EMA 20 ' + fmt(v('ema20')))} ${tint(RED, 'SMA 50 ' + fmt(v('sma50')))}`
        + (bands ? ` ${tint(BLUE, 'BB 20 2 ' + fmt(v('bb_upper')) + ' ' + fmt(v('bb_lower')))}` : '') + '</div>'
      legends[1].innerHTML = `<span style="color:var(--color-mist)">MACD 12 26 9</span> ${tint(BLUE, fmt(v('macd')))} ${tint(ORANGE, fmt(v('macd_signal')))} ${tint(hv != null && hv < 0 ? DOWN : UP, fmt(hv))}`
      legends[2].innerHTML = `<span style="color:var(--color-mist)">RSI 14</span> ${tint(PURPLE, two(v('rsi14')))}`
    }
    c.subscribeCrosshairMove(p => {
      const i = cur ? cur.candles.findIndex(b => b.time === p.time) : -1
      paint(i >= 0 ? i : (cur?.candles.length ?? 1) - 1)
    })
    c.subscribeClick(p => {
      if (!mode.current || !p.point || p.time == null || p.paneIndex !== 0) return
      const at = price.coordinateToPrice(p.point.y)
      const r = ref.current
      if (at == null || !r) return
      if (mode.current === 'line') { r.marks.push(price.createPriceLine({ price: at, color: '#d1d4dc', title: '' })); setTool(''); return }
      const a = first.current
      if (!a) { first.current = { time: p.time, price: at }; return }  // trend line: first point
      first.current = null
      if (a.time === p.time) return
      const [x, y] = (a.time as number) < (p.time as number) ? [a, { time: p.time, price: at }] : [{ time: p.time, price: at }, a]
      const s = c.addSeries(LineSeries, { color: BLUE, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }, 0)
      s.setData([{ time: x.time, value: x.price }, { time: y.time, value: y.price }])
      r.drawn.push(s)
      setTool('')
    })
    ref.current = { c, price, marks: [], drawn: [], set: d => {
      cur = d
      const bars = d.candles
      price.setData(area ? bars.map(b => ({ time: b.time, value: b.close })) : bars)
      volume.setData(bars.map(b => ({ time: b.time, value: b.volume, color: b.close < b.open ? 'rgba(239,83,80,0.5)' : 'rgba(38,166,154,0.5)' })))
      const points = (values: (number | null)[]) => bars.flatMap((b, i) => values[i] == null ? [] : [{ time: b.time, value: values[i]! }])
      for (const [name, s] of lines) s.setData(points(d.indicators[name]))
      hist.setData(points(d.indicators.macd.map((v, i) => v == null || d.indicators.macd_signal[i] == null ? null : v - d.indicators.macd_signal[i]!))
        .map(p => ({ ...p, color: p.value < 0 ? DOWN : UP })))
      paint(bars.length - 1)
    } }
    return () => { c.remove(); ref.current = null }
  }, [symbol, frame, area, bands])
  useEffect(() => { if (data) ref.current?.set(data) }, [data, symbol, frame, area, bands])

  const zoom = (factor: number) => {
    const t = ref.current!.c.timeScale(), r = t.getVisibleLogicalRange()
    if (r) t.setVisibleLogicalRange({ from: r.to - (r.to - r.from) * factor, to: r.to })
  }
  const clear = () => { const r = ref.current!; r.marks.forEach(m => r.price.removePriceLine(m)); r.drawn.forEach(s => r.c.removeSeries(s)); r.marks = []; r.drawn = []; first.current = null }
  return <div className="flex flex-1 min-w-0 min-h-[34rem] lg:min-h-0">
    <div className="flex flex-col gap-1 p-1 bg-deck border-r border-line">
      <Tool label="Cursor" path="M5 3l14 8-6 2-2 6z" on={!tool} onClick={() => { first.current = null; setTool('') }} />
      <Tool label="Trend line (click two points)" path="M4 19L20 5M4 19h0M20 5h0" on={tool === 'trend'} onClick={() => pick('trend')} />
      <Tool label="Horizontal line (then click the chart)" path="M3 12h18M7 9v6" on={tool === 'line'} onClick={() => pick('line')} />
      <Tool label="Remove drawn lines" path="M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13" onClick={clear} />
      <Tool label="Bollinger bands" path="M3 8c5-6 9 6 18 0M3 17c5-6 9 6 18 0" on={bands} onClick={() => setBands(!bands)} />
      <Tool label="Zoom in" path="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5M8 11h6M11 8v6" onClick={() => zoom(0.7)} />
      <Tool label="Zoom out" path="M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM16 16l5 5M8 11h6" onClick={() => zoom(1.4)} />
      <Tool label="Fit all candles" path="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" onClick={() => ref.current!.c.timeScale().fitContent()} />
    </div>
    <div className="flex flex-col flex-1 min-w-0">
      {error && <p role="alert" className="px-2">{error.message}</p>}
      {data?.stale && <p role="alert" className="px-2 text-amber-300">Stored prices, may be out of date.</p>}
      {tool === 'trend' && <p role="status" className="px-2 text-xs text-mist">Click two points on the chart.</p>}
      <div ref={box} className="flex-1 min-h-0" />
    </div>
  </div>
}

function Ladder({ symbol, last }: { symbol: string; last?: number }) {
  const qc = useQueryClient()
  const [amount, setAmount] = useState('500')
  const [stop, setStop] = useState('2')
  const [target, setTarget] = useState('5')
  const [msg, setMsg] = useState('')
  const portfolio = useQuery({ queryKey: ['portfolio'], refetchInterval: 5000, queryFn: () => api('/portfolio') })
  const orders = useQuery({ queryKey: ['orders'], refetchInterval: 5000, queryFn: () => api<any[]>('/orders') })
  const held = Number(portfolio.data?.positions.find((p: any) => p.symbol === symbol)?.quantity ?? 0)
  const waiting = orders.data?.filter(o => o.symbol === symbol && o.status === 'pending') ?? []
  const digits = !last ? 2 : last < 10 ? 5 : 2
  const step = last ? +(last * 0.001).toPrecision(1) : 0

  async function order(side: 'buy' | 'sell', at?: number, all = false) {
    if (!last) return setMsg('No live price yet')
    const price = at ?? last
    const quantity = all ? held : side === 'sell' ? Math.min(Number(amount) / price, held) : Number(amount) / price
    if (!(quantity > 0)) return setMsg(side === 'sell' ? `You hold no ${symbol} to sell` : 'Enter an amount')
    if (at && !window.confirm(`Place a paper limit ${side} of ${tidy(quantity)} ${symbol} at ${fmt(at)}?`)) return
    try {
      const o = await api('/orders', { key: key(), symbol, side, type: at ? 'limit' : 'market', quantity: tidy(quantity),
        ...(at && { price: tidy(at, digits) }),
        ...(side === 'buy' && { stop_loss: tidy(price * (1 - Number(stop) / 100), digits), take_profit: tidy(price * (1 + Number(target) / 100), digits) }) })
      setMsg(`Paper ${side} ${o.status}${o.reason ? `: ${o.reason}` : ''}`)
    } catch (e) { setMsg((e as Error).message) }
    qc.invalidateQueries()
  }
  async function cancelAll() {
    if (!window.confirm(`Cancel all waiting ${symbol} orders? This includes stop-losses.`)) return
    try { for (const o of waiting) await api(`/orders/${o.id}`, undefined, 'DELETE'); setMsg('Orders cancelled') }
    catch (e) { setMsg((e as Error).message) }
    qc.invalidateQueries()
  }
  return <aside className="flex flex-col lg:w-60 shrink-0 bg-deck border-l border-line gap-2 lg:min-h-0">
    <h2 className="font-semibold px-2 pt-2 truncate">{symbol}, Paper Trading</h2>
    <div className="flex-1 overflow-y-auto max-h-80 lg:max-h-none text-center">
      {last && Array.from({ length: 21 }, (_, i) => {
        const offset = 10 - i, level = last + offset * step
        const mine = waiting.filter(o => Math.abs(Number(o.price) - level) < step / 2)
        return <button key={offset} disabled={!offset} onClick={() => order(offset > 0 ? 'sell' : 'buy', +level.toFixed(digits))}
          title={offset > 0 ? 'Limit sell here' : 'Limit buy here'}
          className={`block w-full py-0.5 ${offset > 0 ? 'text-sell bg-sell/5' : offset < 0 ? 'text-bid bg-buy/5' : 'bg-line text-ink font-semibold'}`}>
          {fmt(level)}{mine.map(o => <span key={o.id} className="ml-2 text-xs text-ink">{o.side}</span>)}</button>
      })}
    </div>
    <div className="px-2 space-y-2">
      <div className="grid grid-cols-3 gap-1 text-xs text-mist">
        {([['Amount USDT', amount, setAmount], ['Stop %', stop, setStop], ['Target %', target, setTarget]] as const).map(([name, value, set]) =>
          <label key={name}>{name}<input type="number" min="0" step="any" value={value} onChange={e => set(e.target.value)} className="field text-ink" /></label>)}
      </div>
      <div className="grid grid-cols-2 gap-1">
        <button className="bg-line text-ink rounded-sm py-1.5 disabled:opacity-40" disabled={!held} onClick={() => order('sell', undefined, true)}>Flatten</button>
        <button className="bg-line text-ink rounded-sm py-1.5 disabled:opacity-40" disabled={!waiting.length} onClick={cancelAll}>CXL All</button>
      </div>
      <p className="text-xs text-mist">Holding {tidy(held)}. Click a price for a limit order.</p>
      <p role="status" className="text-xs">{msg}</p>
    </div>
    <div className="grid grid-cols-2 gap-1 p-2 pt-0">
      <button className="bg-buy text-white font-semibold rounded-sm py-2.5" onClick={() => order('buy')}>Buy Mkt</button>
      <button className="bg-sell text-white font-semibold rounded-sm py-2.5" onClick={() => order('sell')}>Sell Mkt</button>
    </div>
  </aside>
}

function Details({ symbol, frame, last, change }: { symbol: string; frame: string; last?: number; change: number }) {
  const day = useCandles(symbol, '1d', 60000).data?.candles
  const week = useCandles(symbol, '1w', 60000).data?.candles
  const now = useCandles(symbol, frame).data
  const range = (name: string, bars?: Bar[]) => {
    if (!bars?.length || !last) return null
    const lo = Math.min(...bars.map(b => b.low)), hi = Math.max(...bars.map(b => b.high))
    return <div className="text-xs"><div className="flex justify-between"><span>{fmt(lo)}</span><span className="text-mist">{name}</span><span>{fmt(hi)}</span></div>
      <div className="h-1 bg-line rounded"><div className="h-1 bg-go rounded" style={{ width: `${Math.max(0, Math.min(100, (last - lo) / (hi - lo || 1) * 100))}%` }} /></div></div>
  }
  const jan1 = Date.UTC(new Date().getUTCFullYear(), 0, 1)
  const perf: [string, number | undefined][] = [['1W', day?.at(-8)?.close], ['1M', day?.at(-31)?.close], ['3M', day?.at(-91)?.close],
    ['6M', day?.at(-181)?.close], ['YTD', day?.find(b => b.time * 1000 >= jan1)?.open], ['1Y', week?.at(-53)?.close]]
  const v = (k: string) => now?.indicators[k].at(-1) ?? 0
  const close = now?.candles.at(-1)?.close ?? 0
  const score = now ? [v('ema20') - v('sma50'), close - v('ema20'), v('macd') - v('macd_signal'), v('rsi14') - 50, v('stoch14') - 50].reduce((s, x) => s + Math.sign(x), 0) : 0
  return <div className="p-2 space-y-3 border-t border-line">
    <div><strong className="text-sm">{symbol}</strong><p className="text-3xl text-go leading-tight">{fmt(last)} <span className="text-xs text-mist">USDT</span></p>
      <p className={change < 0 ? 'text-sell' : 'text-go'}>{change.toFixed(2)}% in 24h</p>
      <p className="text-xs text-go">● MARKET OPEN, 24/7</p></div>
    {range('DAY\'S RANGE', day?.slice(-1))}{range('52WK RANGE', week?.slice(-52))}
    <h3 className="font-semibold">Performance</h3>
    <div className="grid grid-cols-3 gap-1 text-center">{perf.map(([name, old]) => {
      const p = old && last ? (last / old - 1) * 100 : null
      return <div key={name} className={`rounded py-1.5 ${p == null ? 'bg-hull' : p < 0 ? 'bg-sell/20 text-sell' : 'bg-go/20 text-go'}`}>
        {p == null ? '—' : `${p.toFixed(2)}%`}<div className="text-xs text-mist">{name}</div></div>
    })}</div>
    <h3 className="font-semibold">Technicals ({frame})</h3>
    <svg viewBox="0 0 120 68" className="w-full max-w-48 mx-auto" role="img" aria-label={`Indicator score ${score} of 5`}>
      <path d="M10 60A50 50 0 0 1 35 17" stroke={DOWN} strokeWidth="6" fill="none" /><path d="M35 17A50 50 0 0 1 85 17" stroke="#4b5d7a" strokeWidth="6" fill="none" />
      <path d="M85 17A50 50 0 0 1 110 60" stroke={UP} strokeWidth="6" fill="none" />
      <line x1="60" y1="60" x2="60" y2="20" stroke="currentColor" strokeWidth="2" transform={`rotate(${score * 18} 60 60)`} /></svg>
    <div className="flex justify-between text-xs text-mist px-3"><span>SELL</span><span>NEUTRAL</span><span>BUY</span></div>
    <p className="text-center font-semibold">{score >= 3 ? 'Leaning up' : score <= -3 ? 'Leaning down' : 'Mixed'}</p>
    <p className="text-xs text-mist">From past prices. Not advice.</p>
  </div>
}

export default function Pro({ onMenu, go, unread }: { onMenu: () => void; go: (page: string) => void; unread?: number }) {
  const [symbol, setSymbol] = useState('BTCUSDT')
  const [frame, setFrame] = useState('1d')
  const [area, setArea] = useState(false)
  const [ladder, setLadder] = useState(true)
  const [watch, setWatch] = useState(true)
  const [tab, setTab] = useState('')
  const prices = useQuery({ queryKey: ['prices'], refetchInterval: 10000, queryFn: () => api('/markets/prices') })
  const equity = useQuery({ queryKey: ['portfolio'], refetchInterval: 5000, queryFn: () => api('/portfolio') }).data?.equity
  const row = prices.data?.prices.find((p: any) => p.symbol === symbol)
  const last = row && !prices.error ? Number(row.price) : undefined
  return <div className="tv flex flex-col lg:h-screen text-[13px] bg-hull text-ink">
    <header className="flex flex-wrap items-center gap-1 bg-deck border-b border-line px-1">
      <Tool label="Menu" path="M4 6h16M4 12h16M4 18h16" onClick={onMenu} />
      <select aria-label="Instrument" value={symbol} onChange={e => setSymbol(e.target.value)} className="field !w-auto font-semibold">
        {(prices.data?.prices ?? [{ symbol }]).map((p: any) => <option key={p.symbol}>{p.symbol}</option>)}</select>
      {frames.map(f => <button key={f} aria-pressed={f === frame} onClick={() => setFrame(f)} className={`px-2 py-1 rounded ${f === frame ? 'text-go bg-hull' : 'text-mist'}`}>{f}</button>)}
      <Tool label={area ? 'Show candles' : 'Show area'} path="M7 3v18M5 8h4v7H5zM17 3v18M15 6h4v9h-4z" on={!area} onClick={() => setArea(!area)} />
      <span className="flex-1" />
      <span className="bg-buy text-white font-semibold rounded px-3 py-1">Paper trading</span>
      <span className="px-2">{equity ? fmt(Number(equity)) : '—'} USDT</span>
    </header>
    <div className="flex flex-col lg:flex-row flex-1 min-h-0">
      <div className="flex flex-col flex-1 min-w-0 min-h-0">
        <ProChart symbol={symbol} frame={frame} area={area} />
        <div className="flex flex-wrap gap-4 bg-deck border-t border-line px-3">{['Positions', 'Orders', 'Scanner', 'Strategies', 'Backtest'].map(t =>
          <button key={t} aria-pressed={tab === t} onClick={() => setTab(tab === t ? '' : t)} className={`py-1.5 border-b-2 ${tab === t ? 'border-go' : 'border-transparent text-mist'}`}>{t}</button>)}</div>
        {tab && <div className="h-64 shrink-0 overflow-auto p-2 space-y-2">{tab === 'Positions' ? <Positions /> : tab === 'Orders' ? <Orders />
          : tab === 'Scanner' ? <><Scanner /><div id="signals" className="space-y-2"><Signals /></div></> : tab === 'Strategies' ? <Strategies /> : <Backtesting />}</div>}
      </div>
      {ladder && <Ladder key={symbol} symbol={symbol} last={last} />}
      {watch && <aside className="lg:w-72 shrink-0 bg-deck border-l border-line overflow-y-auto">
        <h2 className="font-semibold p-2">Watchlist</h2>
        <div className="grid grid-cols-[1fr_4.5rem_3.5rem_3.5rem] gap-1 px-2 py-1 text-xs text-mist border-y border-line"><span>Symbol</span><span className="text-right">Last</span><span className="text-right">Chg</span><span className="text-right">Chg%</span></div>
        {prices.error && <p className="px-2 text-amber-300">Prices unavailable.</p>}
        {prices.data?.prices.map((p: any) => {
          const price = Number(p.price), pct = Number(p.change_percent), chg = price - price / (1 + pct / 100), tone = pct < 0 ? 'text-sell' : 'text-go'
          return <button key={p.symbol} aria-pressed={p.symbol === symbol} onClick={() => setSymbol(p.symbol)}
            className={`grid grid-cols-[1fr_4.5rem_3.5rem_3.5rem] gap-1 w-full text-left px-2 py-1.5 border-2 ${p.symbol === symbol ? 'border-buy' : 'border-transparent'}`}>
            <span><span className={`inline-block w-1.5 h-3 mr-1.5 align-middle ${pct < 0 ? 'bg-sell' : 'bg-go'}`} />{p.symbol}</span><span className="text-right">{fmt(price)}</span>
            <span className={`text-right ${tone}`}>{fmt(chg)}</span><span className={`text-right ${tone}`}>{pct.toFixed(2)}%</span></button>
        })}
        <Details symbol={symbol} frame={frame} last={last} change={Number(row?.change_percent ?? 0)} />
      </aside>}
      <nav aria-label="Panels" className="flex lg:flex-col gap-1 p-1 bg-deck border-l border-line">
        <Tool label="Watchlist and details" path="M8 6h12M8 12h12M8 18h12M4 6h0M4 12h0M4 18h0" on={watch} onClick={() => setWatch(!watch)} />
        <Tool label="Order ladder" path="M6 4v16M18 4v16M6 8h12M6 13h12M6 18h12" on={ladder} onClick={() => setLadder(!ladder)} />
        <Tool label={`Notifications${unread ? ` (${unread} unread)` : ''}`} path="M6 16V10a6 6 0 0 1 12 0v6l2 2H4zM10 21h4" on={!!unread} onClick={() => go('Notifications')} />
        <Tool label="Risk Management" path="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z" onClick={() => go('Risk Management')} />
        <Tool label="Settings" path="M4 7h10M18 7h2M4 17h4M12 17h8M16 5v4M10 15v4" onClick={() => go('Settings')} />
      </nav>
    </div>
  </div>
}
