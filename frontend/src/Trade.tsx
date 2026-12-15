import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'
import Chart from './Chart'

const num = (v: unknown) => v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: 8 })
const money = (v: unknown) => v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 })
const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10)
const usePortfolio = () => useQuery({ queryKey: ['portfolio'], refetchInterval: 5000, queryFn: () => api('/portfolio') })

function Table({ cols, rows, empty }: { cols: string[]; rows: React.ReactNode[][]; empty: string }) {
  return <section className="panel overflow-x-auto"><table className="w-full text-sm text-left whitespace-nowrap">
    <thead><tr>{cols.map(c => <th key={c} className="text-mist font-medium pr-4">{c}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-line">{r.map((v, j) => <td key={j} className="py-2 pr-4">{v}</td>)}</tr>)}</tbody>
  </table>{!rows.length && <p className="text-mist py-3">{empty}</p>}</section>
}

function Summary() {
  const { data: p, error } = usePortfolio()
  const items = [['Equity', p?.equity], ['Available cash', p?.cash], ['In positions', p?.invested], ['Unrealized P/L', p?.unrealized], ['Realized P/L', p?.realized], ['Net deposits', p?.net_deposits]]
  return <>
    {error && <p role="alert">{error.message}</p>}
    <dl className="panel !py-2 grid grid-cols-2 md:grid-cols-6 gap-3">{items.map(([n, v]) => <div key={n}><dt className="text-sm text-mist">{n} (paper)</dt><dd className="text-lg">{money(v)}</dd></div>)}</dl>
  </>
}

export function Positions() {
  const { data } = usePortfolio()
  return <Table cols={['Instrument', 'Quantity', 'Average cost', 'Price', 'Unrealized P/L']} empty="No open positions."
    rows={data?.positions.map((p: any) => [p.symbol, num(p.quantity), num(p.avg_cost), num(p.price), money(p.unrealized)]) ?? []} />
}

export function Orders() {
  const qc = useQueryClient()
  const { data = [] } = useQuery({ queryKey: ['orders'], refetchInterval: 5000, queryFn: () => api<any[]>('/orders') })
  const cancel = (id: number) => api(`/orders/${id}`, undefined, 'DELETE').catch(e => alert(e.message)).finally(() => qc.invalidateQueries())
  return <Table cols={['Instrument', 'Side', 'Type', 'Quantity', 'Order price', 'Filled at', 'Fee', 'P/L', 'Status']} empty="No orders yet. Place one in the Trading Terminal."
    rows={data.map(o => [o.symbol, o.side, o.type, num(o.quantity), num(o.price), num(o.fill_price), money(o.fee), money(o.realized_pnl),
      o.status === 'pending' ? <button className="link" onClick={() => cancel(o.id)}>Cancel order</button> : o.reason ? `${o.status}: ${o.reason}` : o.status])} />
}

function Watchlist({ selected, onSelect }: { selected: string; onSelect: (s: string) => void }) {
  const { data, error } = useQuery({ queryKey: ['prices'], refetchInterval: 10000, queryFn: () => api('/markets/prices') })
  return <section className="panel"><h2 className="font-semibold mb-1">Watchlist</h2>
    {error && <p className="text-amber-300">Prices unavailable or out of date.</p>}
    {data?.prices.map((p: any) => <button key={p.symbol} onClick={() => onSelect(p.symbol)} aria-pressed={p.symbol === selected}
      className={`grid grid-cols-[1fr_auto_4rem] gap-2 w-full text-left py-1.5 px-1 border-t border-line cursor-pointer ${p.symbol === selected ? 'bg-hull' : ''}`}>
      <span>{p.symbol}</span><span>{money(p.price)}</span>
      <span className={`text-right ${Number(p.change_percent) < 0 ? 'text-red-400' : 'text-go'}`}>{Number(p.change_percent).toFixed(2)}%</span></button>)}
  </section>
}

function Ticket({ symbol }: { symbol: string }) {
  const qc = useQueryClient()
  const key = useRef(newKey())
  const [type, setType] = useState('market')
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [side, setSide] = useState('buy')
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = Object.fromEntries([...new FormData(e.currentTarget)].filter(([, v]) => v))
    setBusy(true); setMsg('')
    try {
      const o = await api('/orders', { ...form, symbol, side, key: key.current })
      setMsg(`Paper order ${o.status}${o.reason ? `: ${o.reason}` : ''}`)
      key.current = newKey()
    } catch (err) { setMsg((err as Error).message) } // same key on retry, so no double order
    setBusy(false); qc.invalidateQueries()
  }
  return <form key={symbol} onSubmit={submit} onChange={() => { key.current = newKey() }} className="panel space-y-2">
    <h2 className="font-semibold">{symbol} order</h2>
    <div className="grid grid-cols-2 gap-1">{['buy', 'sell'].map(v => <button type="button" key={v} aria-pressed={side === v}
      onClick={() => { setSide(v); setMsg(''); key.current = newKey() }}
      className={`py-1.5 rounded-sm capitalize font-semibold cursor-pointer ${side !== v ? 'bg-hull text-mist' : v === 'buy' ? 'bg-go text-hull' : 'bg-red-400 text-hull'}`}>{v}</button>)}</div>
    <label className="block">Order type<select name="type" className="field" value={type} onChange={e => setType(e.target.value)}><option value="market">Market</option><option value="limit">Limit</option><option value="stop">Stop</option></select></label>
    <label className="block">Quantity (coins)<input name="quantity" type="number" step="any" min="0.00000001" required className="field" /></label>
    {type !== 'market' && <label className="block">{type === 'limit' ? 'Limit' : 'Stop'} price<input name="price" type="number" step="any" required className="field" /></label>}
    {side === 'buy' && <>
      <label className="block">Stop-loss price<input name="stop_loss" type="number" step="any" required className="field" /></label>
      <label className="block">Take-profit price<input name="take_profit" type="number" step="any" className="field" /></label>
      <button type="button" className="link" onClick={async e => {
        const f = e.currentTarget.form!
        const field = (n: string) => f.elements.namedItem(n) as HTMLInputElement
        if (!field('stop_loss').value) { setMsg('Enter a stop-loss price first'); return }
        try {
          const r = await api('/risk/position-size', { symbol, stop_loss: field('stop_loss').value })
          field('quantity').value = String(r.quantity); key.current = newKey()
          setMsg(`Largest size within your limits at about ${money(r.entry)}: ${num(r.quantity)}`)
        } catch (err) { setMsg((err as Error).message) }
      }}>Calculate largest size</button>
    </>}
    <button className={`btn w-full capitalize ${side === 'sell' ? '!bg-red-400' : ''}`} disabled={busy}>Place paper {side} order</button>
    <p role="status">{msg}</p>
  </form>
}

function Desk() {
  const [symbol, setSymbol] = useState('BTCUSDT')
  const [tab, setTab] = useState('Positions')
  return <div className="grid gap-2 xl:grid-cols-[minmax(0,1fr)_19rem] items-start">
    <div className="space-y-2 min-w-0">
      <Chart selected={symbol} onSelect={setSymbol} />
      <div className="flex gap-4 border-b border-line">{['Positions', 'Orders'].map(t => <button key={t} onClick={() => setTab(t)} aria-pressed={tab === t}
        className={`py-1.5 cursor-pointer border-b-2 ${tab === t ? 'border-go' : 'border-transparent text-mist'}`}>{t}</button>)}</div>
      {tab === 'Positions' ? <Positions /> : <Orders />}
    </div>
    <div className="space-y-2"><Watchlist selected={symbol} onSelect={setSymbol} /><Ticket symbol={symbol} /></div>
  </div>
}

export const Terminal = () => <Desk />
export const Dashboard = () => <><Summary /><Desk /></>
export const History = () => <Orders />

export function Portfolio() {
  const qc = useQueryClient()
  const [amount, setAmount] = useState('')
  const [msg, setMsg] = useState('')
  const move = (sign: string) => api('/paper/funds', { amount: sign + amount })
    .then(() => { setAmount(''); setMsg('Balance updated'); qc.invalidateQueries() }, e => setMsg(e.message))
  return <>
    <Summary /><Positions />
    <section className="panel flex flex-wrap gap-2 items-center">
      <input aria-label="Simulated amount" placeholder="Amount (USDT)" type="number" min="0.01" step="0.01" className="field !w-48" value={amount} onChange={e => setAmount(e.target.value)} />
      <button className="btn" disabled={!(Number(amount) > 0)} onClick={() => move('')}>Deposit</button>
      <button className="btn" disabled={!(Number(amount) > 0)} onClick={() => move('-')}>Withdraw</button>
      <p role="status">{msg}</p>
    </section>
  </>
}
