import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10)
const values = (form: HTMLFormElement) => Object.fromEntries([...new FormData(form)].filter(([, v]) => v))

function Account({ id, label, broker, say }: { id: number; label: string; broker: string; say: (m: string) => void }) {
  const qc = useQueryClient()
  const key = useRef(newKey())
  const base = `/brokers/accounts/${id}`
  const balances = useQuery({ queryKey: ['balances', id], queryFn: () => api<any[]>(`${base}/balances`), retry: false })
  const orders = useQuery({ queryKey: ['broker-orders', id], queryFn: () => api<any[]>(`${base}/orders`) })
  const send = (path: string, body?: unknown, method = 'POST') => api(path, body, method)
    .then(r => { say(r?.reason ?? (r?.status ? `Order status: ${r.status}` : 'Done')); key.current = newKey() }, e => say(e.message))
    .finally(() => qc.invalidateQueries())
  return <section className="panel space-y-3">
    <h2 className="font-semibold">{label} {broker === 'binance_live' ? <span className="text-red-400">(REAL money)</span> : '(demo, Binance Testnet)'}</h2>
    <p className="text-sm text-mist">{balances.error?.message ?? (balances.data?.slice(0, 8).map(b => `${b.asset} ${Number(b.free)}`).join(', ') || 'No balances loaded.')}</p>
    <form className="flex flex-wrap gap-2" onChange={() => { key.current = newKey() }} onSubmit={e => { e.preventDefault(); (broker !== 'binance_live' || window.confirm('This order uses real money. Send it?')) && send(`${base}/orders`, { ...values(e.currentTarget), key: key.current }) }}>
      <input name="symbol" aria-label="Symbol" defaultValue="BTCUSDT" required className="field !w-32" />
      <select name="side" aria-label="Side" className="field !w-auto"><option value="buy">Buy</option><option value="sell">Sell</option></select>
      <select name="type" aria-label="Order type" className="field !w-auto"><option value="market">Market</option><option value="limit">Limit</option></select>
      <input name="quantity" aria-label="Quantity" placeholder="Quantity" type="number" step="any" required className="field !w-32" />
      <input name="price" aria-label="Limit price" placeholder="Limit price" type="number" step="any" className="field !w-32" />
      <button className="btn">{broker === 'binance_live' ? 'Send REAL order' : 'Send demo order'}</button>
    </form>
    {orders.data?.map(o => <p key={o.id} className="text-sm border-t border-line py-1">{o.side} {Number(o.quantity)} {o.symbol}, {o.type}: {o.status}{o.reason ? ` (${o.reason})` : ''}{' '}
      {(o.status === 'NEW' || o.status === 'PARTIALLY_FILLED') && <button className="link" onClick={() => send(`${base}/orders/${o.id}`, undefined, 'DELETE')}>Cancel order</button>}</p>)}
    <div className="flex gap-4">
      <button className="link" onClick={() => send(`${base}/reconcile`, undefined)}>Refresh status</button>
      <button className="link" onClick={() => window.confirm('Disconnect and erase these keys?') && send('/brokers/disconnect', { account_id: id })}>Disconnect</button>
    </div>
  </section>
}

export default function Brokers() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: () => api<{ id: number; label: string; broker: string }[]>('/brokers/accounts') })
  const types = useQuery({ queryKey: ['brokers'], queryFn: () => api<Record<string, { name: string }>>('/brokers') })
  return <>
    <p role="status">{msg}</p>
    {accounts.data?.map(a => <Account key={a.id} {...a} say={setMsg} />)}
    <form className="panel max-w-md space-y-2" onSubmit={e => {
      e.preventDefault()
      const form = e.currentTarget
      api('/brokers/connect', values(form))
        .then(() => { form.reset(); setMsg('Account connected'); qc.invalidateQueries() }, err => setMsg(err.message))
    }}>
      <h2 className="font-semibold">Connect a Binance account</h2>
      <select name="broker" aria-label="Account type" className="field">{Object.entries(types.data ?? {}).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select>
      <p className="text-mist text-sm">Real accounts can lose real money. Your funds stay at Binance. Turn withdrawals off on the API key.</p>
      {[['label', 'Name for this account', 'text'], ['api_key', 'API key', 'password'], ['api_secret', 'Secret key', 'password'], ['password', 'Your TradePilot password', 'password']].map(([name, text, type]) =>
        <label key={name} className="block text-sm text-mist">{text}<input name={name} type={type} required autoComplete="off" className="field text-ink" /></label>)}
      <button className="btn">Connect account</button>
    </form>
  </>
}
