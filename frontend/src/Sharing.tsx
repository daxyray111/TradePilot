import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

const money = (v: unknown) => Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 })
const when = (v: string) => new Date(v.endsWith('Z') ? v : v + 'Z').toLocaleString()
const label = (r: any) => `${({ options: 'Options contract', exchange: 'Exchange trade' } as Record<string, string>)[r.source] ?? 'Order'} ${r.ref_id ?? r.order_id}`
const cols = [['gross', 'Gross profit'], ['expenses', 'Fees'], ['net', 'Net profit'], ['eligible', 'Shareable'], ['trader_share', 'Trader share'], ['owner_share', 'Owner share']]

function Table({ first, rows }: { first: (r: any) => string; rows: any[] }) {
  return <section className="panel overflow-x-auto"><table className="w-full text-left whitespace-nowrap">
    <thead><tr className="text-mist"><th className="pr-4">Record</th>{cols.map(c => <th key={c[0]} className="pr-4 font-medium">{c[1]}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i} className="border-t border-line"><td className="py-2 pr-4">{first(r)}</td>{cols.map(c => <td key={c[0]} className="pr-4">{money(r[c[0]])}</td>)}</tr>)}</tbody>
  </table>{!rows.length && <p className="text-mist py-2">No records yet.</p>}</section>
}

export default function Earnings() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const [agree, setAgree] = useState(false)
  const { data: d, error } = useQuery({ queryKey: ['sharing'], refetchInterval: 10000, queryFn: () => api('/sharing') })
  if (!d) return <p className="panel">{error?.message ?? 'Loading…'}</p>
  const pct = Number(d.terms.trader_pct)
  const set = (accept: boolean) => api('/sharing/consent', { terms_id: d.terms.id, accept })
    .then(() => setMsg(accept ? 'Terms accepted' : 'Sharing stopped'), e => setMsg(e.message)).finally(() => qc.invalidateQueries())
  return <>
    <section className="panel space-y-2">
      <h2 className="font-semibold">Profit-sharing terms (version {d.terms.id}, demo account)</h2>
      <p>You keep {pct}% and the platform owner receives {100 - pct}% of net realized profit, after trading fees. Earlier losses, from any product, are recovered first. Swapping one crypto for another realizes nothing until you cash out to a stablecoin. Open positions are never shared. Losses stay entirely yours. Profit is not guaranteed.</p>
      {d.accepted ? <button className="link" onClick={() => set(false)}>Stop sharing on future sales</button> : <>
        <label className="flex gap-2"><input type="checkbox" checked={agree} onChange={e => setAgree(e.target.checked)} />I authorize the owner’s {100 - pct}% to be deducted from my demo balance when I realize a profit: selling in the terminal, winning an Options contract, or selling crypto into USDT/USDC on the Exchange.</label>
        <button className="btn" disabled={!agree} onClick={() => set(true)}>Accept terms</button></>}
      <p role="status">{msg}</p>
    </section>
    <p className="panel">Your earnings: <strong>{money(d.totals.trader_share)} USDT</strong>. Paid to owner: {money(d.totals.owner_share)} USDT.</p>
    <Table rows={d.rows} first={r => `${label(r)}, ${when(r.created_at)}`} />
    <section className="panel"><h2 className="font-semibold">Withdrawals</h2>
      {d.withdrawals.map((w: any, i: number) => <p key={i} className="border-t border-line py-1">{money(w.amount)} USDT, {when(w.created_at)}</p>)}
      {!d.withdrawals.length && <p className="text-mist">None yet. Withdraw demo funds on Portfolio.</p>}</section>
  </>
}

export function OwnerEarnings() {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const { data: d, error } = useQuery({ queryKey: ['sharing-admin'], queryFn: () => api('/sharing/admin') })
  if (!d) return <p className="panel">{error?.message ?? 'Loading…'}</p>
  return <>
    <form className="panel flex flex-wrap gap-2 items-center" onSubmit={e => {
      e.preventDefault()
      const trader_pct = new FormData(e.currentTarget).get('pct')
      if (!window.confirm(`Publish new terms: trader keeps ${trader_pct}%? Every trader must accept again.`)) return
      api('/sharing/terms', { trader_pct }, 'PUT').then(() => setMsg('New terms published'), x => setMsg(x.message)).finally(() => qc.invalidateQueries())
    }}>
      <strong>Platform earnings (demo): {money(d.totals.owner_share)} USDT</strong>
      <label>Trader share % <input key={d.trader_pct} name="pct" type="number" min="0" max="100" step="0.01" required defaultValue={Number(d.trader_pct)} className="field !w-24" /></label>
      <button className="btn">Publish terms</button><span role="status">{msg}</span>
    </form>
    <button className="link" onClick={() => api('/sharing/admin/verify').then(v => setMsg(v.ok ? `All ${v.rows_checked} records reconcile` : `${v.problems.length} records do not add up`), x => setMsg(x.message))}>Verify all records</button>
    <h2 className="font-semibold">By trader</h2><Table rows={d.traders} first={r => r.email} />
    <h2 className="font-semibold">All distributions</h2><Table rows={d.rows} first={r => `${r.email}, ${label(r).toLowerCase()}`} />
  </>
}
