import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

type Account = { id: number; kind: string; label: string; currency: string; balance: number; value: number }
type Overview = { accounts: Account[]; demo_total: number; real_total: number; fully_priced: boolean; real_enabled: boolean }
type Market = { symbol: string; name: string; price: number; change_5m: number; series: number[] }

const money = (v: unknown, d = 2) => v == null ? '—' : Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d })
const coins = (v: unknown) => v == null ? '—' : Number(v).toLocaleString(undefined, { maximumFractionDigits: 8 })
const floor8 = (v: number) => Math.floor(v * 1e8) / 1e8
const compact = (v: number) => Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 2 }).format(v)
const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10)
const useOverview = () => useQuery({ queryKey: ['hub-overview'], refetchInterval: 5000, queryFn: () => api<Overview>('/broker/overview') })
const mins = (s: number) => s < 60 ? `${s}s` : `${s / 60} min`

function Spark({ data, className = 'w-20 h-7' }: { data: number[]; className?: string }) {
  if (data.length < 2) return <svg className={className} aria-hidden="true" />
  const lo = Math.min(...data), span = (Math.max(...data) - lo) || 1
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * 100},${27 - ((v - lo) / span) * 26}`).join(' ')
  const up = data[data.length - 1] >= data[0]
  return <svg viewBox="0 0 100 28" preserveAspectRatio="none" className={className} aria-hidden="true">
    <polyline points={pts} fill="none" stroke={up ? 'var(--color-go)' : '#f87171'} strokeWidth="1.5" vectorEffect="non-scaling-stroke" /></svg>
}

const Pct = ({ v }: { v: number }) => <span className={v < 0 ? 'text-red-400' : 'text-go'}>{v > 0 ? '+' : ''}{v.toFixed(2)}%</span>

// ------------------------------------------------------------------ Live account (real Binance account linked to this profile)
function LiveAccount({ enabled, go }: { enabled: boolean; go: (page: string) => void }) {
  const qc = useQueryClient()
  const [msg, setMsg] = useState('')
  const accounts = useQuery({ queryKey: ['accounts'], queryFn: () => api<{ id: number; label: string; broker: string }[]>('/brokers/accounts') })
  const live = accounts.data?.find(a => a.broker === 'binance_live')
  const bal = useQuery({ queryKey: ['balances', live?.id], enabled: !!live, retry: false, queryFn: () => api<any[]>(`/brokers/accounts/${live!.id}/balances`) })
  if (!enabled) return <section className="panel !p-5 space-y-1">
    <h2 className="font-semibold text-base">Live trading account</h2>
    <p className="text-mist">Live trading is switched off on this platform. The owner turns it on by setting <code>LIVE_TRADING=true</code> on the backend. Demo trading works fully.</p></section>
  if (live) return <section className="panel !p-5 space-y-2">
    <h2 className="font-semibold text-base">Live trading account <span className="text-red-400 text-sm">(REAL money)</span></h2>
    <p>Linked: <strong>{live.label}</strong> (Binance). Your funds stay at Binance.</p>
    <p className="text-sm text-mist">{bal.error ? (bal.error as Error).message : bal.data?.slice(0, 8).map(b => `${b.asset} ${Number(b.free)}`).join(', ') || 'No balances loaded.'}</p>
    <button className="btn" onClick={() => go('Broker Connections')}>Trade on live account</button></section>
  return <section className="panel !p-5">
    <h2 className="font-semibold text-base">Open your live trading account</h2>
    <p className="text-mist mb-2">Link your own Binance account to your TradePilot profile. Your money stays at Binance; TradePilot only places trades. In Binance, create an API key with <strong>trading allowed and withdrawals OFF</strong>.</p>
    <form className="space-y-2 max-w-md" onSubmit={e => {
      e.preventDefault()
      const form = e.currentTarget
      const v: Record<string, any> = Object.fromEntries([...new FormData(form)].filter(([, x]) => x))
      api('/brokers/connect', { ...v, broker: 'binance_live', accept_risk: v.accept_risk === 'on' })
        .then(() => { form.reset(); setMsg('Live account linked'); qc.invalidateQueries() }, err => setMsg(err.message))
    }}>
      {[['label', 'Name for this account', 'text'], ['api_key', 'Binance API key', 'password'], ['api_secret', 'Binance secret key', 'password'], ['password', 'Your TradePilot password', 'password']].map(([name, text, type]) =>
        <label key={name} className="block text-sm text-mist">{text}<input name={name} type={type} required autoComplete="off" className="field text-ink" /></label>)}
      <label className="flex gap-2 text-sm"><input type="checkbox" name="accept_risk" required /> I understand trading with real money can lose all of it.</label>
      <button className="btn">Link live account</button>
      <p role="status" className="text-sm text-red-400">{msg}</p>
    </form></section>
}

// ------------------------------------------------------------------ Broker home
export function BrokerHome({ go }: { go: (page: string) => void }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState<'real' | 'demo'>('demo')
  const [msg, setMsg] = useState('')
  const { data } = useOverview()
  const markets = useQuery({ queryKey: ['hub-opt-markets'], refetchInterval: 5000, queryFn: () => api<{ markets: Market[] }>('/broker/options/markets') })
  const demos = data?.accounts.filter(a => a.kind !== 'real') ?? []
  const explore: [string, string][] = [['Exchange', 'Exchange'], ['Options', 'Options'], ['Terminal', 'Trading Terminal'], ['Portfolio', 'Portfolio'], ['Signals', 'AI Signals'], ['Risk', 'Risk Management']]
  return <div className="space-y-3">
    <p role="status">{msg}</p>
    <section className="panel !p-5 flex flex-wrap items-center gap-4 justify-between">
      <div><p className="text-xs text-mist">Total trading value</p>
        <p className="text-2xl font-semibold">{money(mode === 'demo' ? data?.demo_total : data?.real_total)} {mode === 'demo' ? 'USD (demo)' : 'USD'}</p>
        <div className="mt-2 inline-flex rounded border border-line overflow-hidden">{(['real', 'demo'] as const).map(m => <button key={m} aria-pressed={mode === m}
          className={`px-4 py-1 capitalize ${mode === m ? 'bg-hull text-go' : 'text-mist'}`} onClick={() => setMode(m)}>{m}</button>)}</div></div>
      <div className="flex gap-2">
        <button className="btn" onClick={() => go('Portfolio')}>Deposit</button>
        <button className="btn !bg-hull !text-ink border border-line" onClick={() => go(mode === 'demo' ? 'Options' : 'Exchange')}>Trade</button></div>
    </section>
    <LiveAccount enabled={!!data?.real_enabled} go={go} />
    <section><h2 className="font-semibold mb-2">Try demo trading</h2>
      <div className="grid gap-2 sm:grid-cols-3">
        {demos.map(a => <button key={a.id} className="panel text-left" onClick={() => go(a.kind === 'demo_options' ? 'Options' : 'Exchange')}>
          <span className="text-xs border border-line rounded px-1">Demo</span>
          <span className="block mt-2 text-mist">{a.label.replace(' (demo)', '')}</span>
          <span className="block text-lg font-semibold">{money(a.value)} <span className="text-xs text-mist">{a.currency}</span></span></button>)}
        <button className="panel border-dashed text-mist text-center" onClick={() => demos[0] && api('/broker/deposit', { account_id: demos[0].id, amount: '1000' })
          .then(() => { setMsg('Added 1,000 demo funds to Options (demo)'); qc.invalidateQueries() }, e => setMsg(e.message))}>+ Add 1,000 demo funds</button>
      </div></section>
    <section><h2 className="font-semibold mb-2">Explore</h2>
      <div className="flex flex-wrap gap-2">{explore.map(([n, page]) => <button key={n} className="panel !px-4 text-center min-w-24" onClick={() => go(page)}>{n}</button>)}</div></section>
    <section><h2 className="font-semibold mb-2">Most traded markets</h2>
      <div className="grid gap-2 grid-cols-2 lg:grid-cols-5">{markets.data?.markets.map(m =>
        <button key={m.symbol} className="panel text-left" onClick={() => go('Options')}>
          <span className="block text-mist">{m.name}</span><span className="block text-lg font-semibold">{money(m.price)}</span>
          <span className="flex items-center justify-between"><Spark data={m.series} /><span><Pct v={m.change_5m} /> <span className="text-mist">(5m)</span></span></span></button>)}</div>
      <p className="text-mist text-xs mt-1">Volatility indices are simulated by this platform. Demo money only.</p></section>
    <section><h2 className="font-semibold mb-2">Highlights</h2>
      <div className="grid gap-2 sm:grid-cols-3">{[['Exchange', 'Buy and sell crypto at real Binance prices with demo money.', 'Exchange'],
        ['Options', 'Rise or fall contracts on five volatility indices, 95% payout.', 'Options'],
        ['Trading Terminal', 'Charts, limit and stop orders with stop-loss and take-profit.', 'Trading Terminal']].map(([t, d, p]) =>
        <button key={t} className="panel text-left" onClick={() => go(p)}><strong>{t}</strong><span className="block text-mist mt-1">{d}</span></button>)}</div></section>
  </div>
}

// ------------------------------------------------------------------ Wallet (top of Portfolio)
export function Wallet({ go }: { go: (page: string) => void }) {
  const qc = useQueryClient()
  const { data } = useOverview()
  const methods = useQuery({ queryKey: ['hub-methods'], queryFn: () => api<{ id: string; name: string; note: string }[]>('/broker/payment-methods') })
  const [mode, setMode] = useState<'demo' | 'real'>('demo')
  const [panel, setPanel] = useState<'' | 'deposit' | 'transfer' | 'withdraw'>('')
  const [msg, setMsg] = useState('')
  const accounts = data?.accounts.filter(a => (a.kind === 'real') === (mode === 'real')) ?? []
  const all = data?.accounts ?? []
  const act = (path: string, body: unknown, ok: string) => api(path, body).then(() => { setMsg(ok); qc.invalidateQueries() }, e => setMsg(e.message))
  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>
    if (panel === 'transfer') act('/broker/transfer', { from_id: +f.from, to_id: +f.to, amount: f.amount }, 'Transfer done')
    else act(`/broker/${panel}`, { account_id: +f.account, amount: f.amount }, panel === 'deposit' ? 'Demo funds added' : 'Done')
  }
  const pick = (name: string, list: Account[], label: string) => <label className="block text-sm text-mist">{label}
    <select name={name} className="field text-ink">{list.map(a => <option key={a.id} value={a.id}>{a.label} ({money(a.balance)} {a.currency})</option>)}</select></label>
  return <section className="panel space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex gap-4">{(['demo', 'real'] as const).map(m => <button key={m} aria-pressed={mode === m} className={`capitalize pb-1 border-b-2 ${mode === m ? 'border-go' : 'border-transparent text-mist'}`}
        onClick={() => { setMode(m); setPanel(''); setMsg('') }}>{m === 'demo' ? 'Demo wallet' : 'Real wallet'}</button>)}</div>
      <div><p className="text-xs text-mist">Estimated total value</p>
        <p className="text-2xl font-semibold">{money(mode === 'demo' ? data?.demo_total : data?.real_total)} USD</p>
        {!data?.fully_priced && <p className="text-xs text-amber-300">Some holdings could not be priced right now.</p>}</div>
      <div className="flex gap-2">{(['deposit', 'transfer', 'withdraw'] as const).map(p => <button key={p} className={`btn capitalize ${panel === p ? '' : '!bg-hull !text-ink border border-line'}`} onClick={() => { setPanel(panel === p ? '' : p); setMsg('') }}>{p}</button>)}</div>
    </div>
    {panel && <form onSubmit={submit} className="grid gap-2 sm:grid-cols-4 items-end border-t border-line pt-3">
      {panel === 'transfer' ? <>{pick('from', all, 'From')}{pick('to', all, 'To')}</> : pick('account', accounts.length ? accounts : all, 'Account')}
      <label className="block text-sm text-mist">Amount<input name="amount" type="number" min="0.01" step="0.01" required className="field text-ink" /></label>
      <button className="btn capitalize">{panel === 'deposit' ? 'Add demo funds' : panel}</button></form>}
    <p role="status">{msg}</p>
    {mode === 'real' && <div><h3 className="font-semibold">Make your first deposit</h3>
      <p className="text-mist">{data?.real_enabled ? 'Real deposits need a licensed payment provider, which is not configured.' : 'Real accounts are not enabled on this platform.'}</p>
      <div className="grid gap-2 grid-cols-2 lg:grid-cols-3 mt-2">{methods.data?.map(m => <div key={m.id} className="panel opacity-60"><strong>{m.name}</strong><span className="block text-xs text-mist">Unavailable</span></div>)}</div></div>}
    <div className="grid gap-2 md:grid-cols-3">{accounts.map(a => <div key={a.id} className="border border-line rounded p-3">
      <p className="text-mist">{a.label}</p><p className="text-lg font-semibold">{money(a.balance)} {a.currency}</p>
      {a.kind === 'demo_exchange' && <p className="text-xs text-mist">Value with crypto holdings: {money(a.value)} USDT</p>}
      <div className="flex gap-3 mt-1">{a.kind !== 'real' && <>
        <button className="link" onClick={() => go(a.kind === 'demo_options' ? 'Options' : 'Exchange')}>Trade</button>
        <button className="link" onClick={() => window.confirm('Reset this demo account to 10,000?') && act('/broker/demo/reset', { account_id: a.id }, 'Demo account reset')}>Reset to 10,000</button></>}</div></div>)}</div>
  </section>
}

// ------------------------------------------------------------------ Options
function Line({ points, marks }: { points: { time: number; price: number }[]; marks: { price: number; side: string }[] }) {
  if (points.length < 2) return <div className="h-56 grid place-items-center text-mist">Loading prices…</div>
  const prices = [...points.map(p => p.price), ...marks.map(m => m.price)]
  const lo = Math.min(...prices), hi = Math.max(...prices), span = (hi - lo) || 1
  const y = (v: number) => 10 + (1 - (v - lo) / span) * 190
  const last = points[points.length - 1]
  return <svg viewBox="0 0 600 210" className="w-full h-56" role="img" aria-label={`Latest price ${money(last.price)}`}>
    {marks.map((m, i) => <g key={i}><line x1="0" x2="600" y1={y(m.price)} y2={y(m.price)} stroke={m.side === 'rise' ? 'var(--color-go)' : '#f87171'} strokeDasharray="4 4" />
      <text x="4" y={y(m.price) - 3} fontSize="10" fill="currentColor">entry {m.side}</text></g>)}
    <polyline fill="none" stroke="var(--color-go)" strokeWidth="1.8" points={points.map((p, i) => `${(i / (points.length - 1)) * 590},${y(p.price)}`).join(' ')} />
    <circle cx="590" cy={y(last.price)} r="3.5" fill="var(--color-go)" />
    <text x="596" y="12" fontSize="10" textAnchor="end" fill="currentColor">{money(hi)}</text><text x="596" y="206" fontSize="10" textAnchor="end" fill="currentColor">{money(lo)}</text></svg>
}

export function Options() {
  const qc = useQueryClient()
  const key = useRef(newKey())
  const [symbol, setSymbol] = useState('1HZ100V')
  const [duration, setDuration] = useState(60)
  const [stake, setStake] = useState('10')
  const [msg, setMsg] = useState('')
  const [now, setNow] = useState(Math.floor(Date.now() / 1000))
  useEffect(() => { const t = setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000); return () => clearInterval(t) }, [])
  const mk = useQuery({ queryKey: ['hub-opt-markets'], refetchInterval: 5000, queryFn: () => api<{ markets: Market[]; durations: number[]; payout_rate: number }>('/broker/options/markets') })
  const series = useQuery({ queryKey: ['hub-opt-series', symbol], refetchInterval: 2000, queryFn: () => api<{ points: { time: number; price: number }[] }>(`/broker/options/series?symbol=${symbol}&seconds=120`) })
  const cons = useQuery({ queryKey: ['hub-opt-contracts'], refetchInterval: 2000, queryFn: () => api<{ balance: number; contracts: any[] }>('/broker/options/contracts') })
  const ov = useOverview()
  const account = ov.data?.accounts.find(a => a.kind === 'demo_options')
  const rate = mk.data?.payout_rate ?? 1.95
  const stakeN = Number(stake) || 0
  const price = series.data?.points.at(-1)?.price
  const open = cons.data?.contracts.filter(c => c.status === 'open' && c.symbol === symbol) ?? []
  function buy(side: 'rise' | 'fall') {
    if (!account) return
    setMsg('')
    api('/broker/options/buy', { account_id: account.id, key: key.current, symbol, side, stake, duration })
      .then(c => { setMsg(`${side === 'rise' ? 'Rise' : 'Fall'} contract opened at ${money(c.entry)}`); key.current = newKey() }, e => setMsg(e.message))
      .finally(() => qc.invalidateQueries())
  }
  return <div className="space-y-2">
    <div className="grid gap-2 grid-cols-2 lg:grid-cols-5">{mk.data?.markets.map(m => <button key={m.symbol} aria-pressed={m.symbol === symbol} onClick={() => setSymbol(m.symbol)}
      className={`panel text-left ${m.symbol === symbol ? '!border-go' : ''}`}><span className="block text-mist text-xs">{m.name}</span>
      <span className="block font-semibold">{money(m.price)}</span><span className="flex justify-between items-center"><Spark data={m.series} className="w-16 h-5" /><Pct v={m.change_5m} /></span></button>)}</div>
    <div className="grid gap-2 lg:grid-cols-[minmax(0,1fr)_19rem] items-start">
      <section className="panel"><div className="flex justify-between"><h2 className="font-semibold">{mk.data?.markets.find(m => m.symbol === symbol)?.name}</h2>
        <strong className="text-lg">{money(price)}</strong></div>
        <Line points={series.data?.points ?? []} marks={open.map(c => ({ price: c.entry, side: c.side }))} />
        <p className="text-xs text-mist">Simulated index, last two minutes. Demo money only. If you accepted the profit-sharing terms (Earnings), the owner's share is taken from winning contracts.</p></section>
      <form className="panel space-y-2" onSubmit={e => e.preventDefault()} onChange={() => { key.current = newKey() }}>
        <h2 className="font-semibold">Rise / Fall</h2>
        <p className="text-sm text-mist">Options balance: <strong className="text-ink">{money(cons.data?.balance ?? account?.balance)} USD</strong></p>
        <label className="block">Duration<select className="field" value={duration} onChange={e => setDuration(+e.target.value)}>{(mk.data?.durations ?? [60]).map(d => <option key={d} value={d}>{mins(d)}</option>)}</select></label>
        <label className="block">Stake (USD)<input className="field" type="number" min="1" max="1000" step="0.01" value={stake} onChange={e => setStake(e.target.value)} /></label>
        <p className="text-sm text-mist">Payout if you win: <strong className="text-ink">{money(stakeN * rate)}</strong> (profit {money(stakeN * (rate - 1))})</p>
        <div className="grid grid-cols-2 gap-2">
          <button type="button" className="btn !bg-go" disabled={!(stakeN >= 1)} onClick={() => buy('rise')}>Rise</button>
          <button type="button" className="btn !bg-red-400" disabled={!(stakeN >= 1)} onClick={() => buy('fall')}>Fall</button></div>
        <p role="status">{msg}</p></form>
    </div>
    <section className="panel overflow-x-auto"><h2 className="font-semibold mb-1">Your contracts</h2>
      <table className="w-full text-sm text-left whitespace-nowrap"><thead><tr>{['Market', 'Type', 'Stake', 'Entry', 'Exit', 'Time left', 'Result'].map(h => <th key={h} className="text-mist font-medium pr-4">{h}</th>)}</tr></thead>
        <tbody>{cons.data?.contracts.map(c => <tr key={c.id} className="border-t border-line">
          <td className="py-2 pr-4">{c.name}</td><td className="pr-4 capitalize">{c.side}</td><td className="pr-4">{money(c.stake)}</td><td className="pr-4">{money(c.entry)}</td>
          <td className="pr-4">{c.exit == null ? '—' : money(c.exit)}</td>
          <td className="pr-4">{c.status === 'open' ? `${Math.max(0, c.expires_at - now)}s` : '—'}</td>
          <td className={c.status === 'won' ? 'text-go' : c.status === 'lost' ? 'text-red-400' : ''}>{c.status === 'open' ? 'Open' : `${c.status === 'won' ? 'Won' : c.status === 'lost' ? 'Lost' : 'Draw'} ${c.profit > 0 ? '+' : ''}${money(c.profit)}${c.owner_share ? ` (owner share ${money(c.owner_share)})` : ''}`}</td></tr>)}</tbody></table>
      {!cons.data?.contracts.length && <p className="text-mist py-3">No contracts yet. Pick Rise or Fall above.</p>}</section>
  </div>
}

// ------------------------------------------------------------------ Exchange
type Row = { pair: string; symbol: string; base: string; quote: string; price: number; change_percent: number; quote_volume: number }

function MarketRow({ r, onPick, active }: { r: Row; onPick: (r: Row) => void; active: boolean }) {
  const s = useQuery({ queryKey: ['hub-spark', r.symbol], staleTime: 120000, queryFn: () => api<{ closes: number[] }>(`/broker/exchange/spark?symbol=${r.symbol}`) })
  return <button onClick={() => onPick(r)} className={`grid grid-cols-[1fr_5rem_5.5rem] gap-2 items-center w-full text-left py-2 px-1 border-t border-line ${active ? 'bg-hull' : ''}`}>
    <span><strong>{r.pair}</strong><span className="block text-xs text-mist">Vol {compact(r.quote_volume)}</span></span>
    <Spark data={s.data?.closes ?? []} className="w-full h-6" />
    <span className="text-right"><strong>{r.price.toLocaleString(undefined, { maximumSignificantDigits: 6 })}</strong><span className="block"><Pct v={r.change_percent} /></span></span></button>
}

export function Exchange({ go }: { go: (page: string) => void }) {
  const qc = useQueryClient()
  const key = useRef(newKey())
  const [quote, setQuote] = useState('USDT')
  const [symbol, setSymbol] = useState('BTCUSDT')
  const [side, setSide] = useState<'buy' | 'sell'>('buy')
  const [unitQuote, setUnitQuote] = useState(true)
  const [amount, setAmount] = useState('')
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState<'trending' | 'gainers' | 'losers'>('trending')
  const [more, setMore] = useState(false)
  const [msg, setMsg] = useState('')
  const all = useQuery({ queryKey: ['hub-ex-markets', ''], refetchInterval: 8000, queryFn: () => api<{ total: number; markets: Row[] }>('/broker/exchange/markets') })
  const list = useQuery({ queryKey: ['hub-ex-markets', search, sort], refetchInterval: 8000, queryFn: () => api<{ total: number; markets: Row[] }>(`/broker/exchange/markets?q=${encodeURIComponent(search)}&sort=${sort}`) })
  const bal = useQuery({ queryKey: ['hub-ex-balances'], refetchInterval: 5000, queryFn: () => api<{ asset: string; amount: number }[]>('/broker/exchange/balances') })
  const trades = useQuery({ queryKey: ['hub-ex-trades'], refetchInterval: 10000, queryFn: () => api<any[]>('/broker/exchange/trades') })
  const pairs = all.data?.markets.filter(m => m.quote === quote) ?? []
  const cur = all.data?.markets.find(m => m.symbol === symbol) ?? pairs[0]
  const have = (asset: string) => bal.data?.find(b => b.asset === asset)?.amount ?? 0
  const spendAsset = cur ? (side === 'buy' ? cur.quote : cur.base) : ''
  const unit = cur ? (unitQuote ? cur.quote : cur.base) : ''
  const n = Number(amount) || 0
  const est = cur && n ? (unitQuote ? `≈ ${coins(floor8(n / cur.price))} ${cur.base}` : `≈ ${coins(floor8(n * cur.price))} ${cur.quote}`) : ''
  const reset = (s: 'buy' | 'sell') => { setSide(s); setUnitQuote(s === 'buy'); setAmount(''); setMsg(''); key.current = newKey() }
  const pick = (r: Row) => { setQuote(r.quote); setSymbol(r.symbol); setAmount(''); setMsg(''); key.current = newKey() }
  function percent(p: number) {
    if (!cur) return
    const spend = have(spendAsset) * p
    setUnitQuote(side === 'buy'); setAmount(String(floor8(spend))); key.current = newKey()
  }
  function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!cur) return
    api('/broker/exchange/trade', { key: key.current, symbol: cur.symbol, side, amount, unit: unitQuote ? 'quote' : 'base' })
      .then(t => { setMsg(`${side === 'buy' ? 'Bought' : 'Sold'} ${coins(t.base_amount)} ${cur.base} at ${coins(t.price)} ${cur.quote}${t.owner_share ? `. Profit shared with the owner: ${coins(t.owner_share)} ${cur.quote}` : ''}`); setAmount(''); key.current = newKey() }, err => setMsg(err.message))
      .finally(() => qc.invalidateQueries())
  }
  return <div className="space-y-2">
    <section className="panel !p-5"><h2 className="text-xl font-semibold">Exchange</h2>
      <p className="text-mist">Buy, sell, and trade popular crypto pairs with instant execution. Demo money at real Binance prices; nothing real is traded.</p></section>
    <div className="grid gap-2 lg:grid-cols-2 items-start">
      <form className="panel space-y-3" onSubmit={submit}>
        <h2 className="font-semibold">Buy &amp; sell crypto</h2>
        <div className="flex gap-2 flex-wrap">{['ETH', 'BTC', 'USDC', 'USDT'].map(c => <button type="button" key={c} aria-pressed={quote === c} className={`px-3 py-1 rounded-full border ${quote === c ? 'border-go text-go' : 'border-line text-mist'}`}
          onClick={() => { setQuote(c); const first = all.data?.markets.find(m => m.quote === c); if (first) pick(first) }}>{c}</button>)}</div>
        <label className="block text-sm text-mist">Pair<select className="field text-ink" value={cur?.symbol ?? ''} onChange={e => { const r = all.data?.markets.find(m => m.symbol === e.target.value); if (r) pick(r) }}>
          {pairs.map(m => <option key={m.symbol} value={m.symbol}>{m.pair} — {m.price.toLocaleString(undefined, { maximumSignificantDigits: 6 })} ({m.change_percent.toFixed(2)}%)</option>)}</select></label>
        <div className="grid grid-cols-2 gap-1">{(['buy', 'sell'] as const).map(v => <button type="button" key={v} aria-pressed={side === v} onClick={() => reset(v)}
          className={`py-1.5 rounded-sm capitalize font-semibold ${side !== v ? 'bg-hull text-mist' : v === 'buy' ? 'bg-go text-hull' : 'bg-red-400 text-hull'}`}>{v}</button>)}</div>
        <div className="border border-line rounded">
          <div className="flex justify-between px-3 py-2 bg-hull rounded-t text-sm"><span className="text-mist">{spendAsset} spot balance (demo)</span><span>{coins(have(spendAsset))}</span></div>
          <div className="flex items-center gap-2 px-3 py-2"><input aria-label="Amount" placeholder="Amount" type="number" step="any" min="0" className="field !border-0 flex-1" value={amount} onChange={e => { setAmount(e.target.value); key.current = newKey() }} />
            <button type="button" className="rounded-full border border-line px-3 py-1" aria-label="Switch amount currency" onClick={() => { setUnitQuote(!unitQuote); setAmount('') }}>{unit} ⇄</button></div></div>
        <p className="text-xs text-mist min-h-4">{est}</p>
        <div className="grid grid-cols-4 gap-2">{[0.25, 0.5, 0.75, 1].map(p => <button type="button" key={p} className="rounded-full border border-line py-1" onClick={() => percent(p)}>{p * 100}%</button>)}</div>
        <button className={`btn w-full capitalize ${side === 'sell' ? '!bg-red-400' : ''}`} disabled={!cur || !(n > 0)}>{side} {cur?.base}</button>
        <p role="status">{msg}</p>
        <button type="button" className="w-full text-left border-t border-line pt-2 text-mist" onClick={() => go('Trading Terminal')}><strong className="block">Advanced mode</strong>Limit orders, order book, charts</button>
      </form>
      <section className="panel"><h2 className="font-semibold mb-2">Markets</h2>
        <input className="field" placeholder={`Search ${all.data?.total ?? ''} pairs`} aria-label="Search pairs" value={search} onChange={e => setSearch(e.target.value)} />
        <div className="flex gap-2 my-2">{(['trending', 'gainers', 'losers'] as const).map(s => <button key={s} aria-pressed={sort === s} onClick={() => setSort(s)}
          className={`px-3 py-1 rounded-full border capitalize ${sort === s ? 'border-go text-go' : 'border-line text-mist'}`}>{s}</button>)}</div>
        {list.error && <p role="alert" className="text-amber-300">{list.error.message}</p>}
        {list.data?.markets.slice(0, more ? 40 : 5).map(r => <MarketRow key={r.symbol} r={r} onPick={pick} active={r.symbol === cur?.symbol} />)}
        {!list.data?.markets.length && !list.error && <p className="text-mist py-3">No pairs found.</p>}
        {(list.data?.markets.length ?? 0) > 5 && <button className="link w-full pt-2" onClick={() => setMore(!more)}>{more ? 'Show fewer' : 'View more'}</button>}</section>
    </div>
    <div className="grid gap-2 lg:grid-cols-2 items-start">
      <section className="panel"><h2 className="font-semibold mb-1">Exchange balances (demo)</h2>
        {bal.data?.map(b => <p key={b.asset} className="flex justify-between border-t border-line py-1"><span>{b.asset}</span><span>{coins(b.amount)}</span></p>)}</section>
      <section className="panel overflow-x-auto"><h2 className="font-semibold mb-1">Trade history</h2>
        <table className="w-full text-sm text-left whitespace-nowrap"><tbody>{trades.data?.map(t => <tr key={t.id} className="border-t border-line">
          <td className="py-1 pr-3">{new Date(t.created_at).toLocaleString()}</td><td className="pr-3">{t.pair}</td>
          <td className={`pr-3 capitalize ${t.side === 'buy' ? 'text-go' : 'text-red-400'}`}>{t.side}</td><td className="pr-3">{coins(t.base_amount)}</td><td className="pr-3">@ {coins(t.price)}</td><td className="text-mist">{t.owner_share ? `owner share ${coins(t.owner_share)}` : ''}</td></tr>)}</tbody></table>
        {!trades.data?.length && <p className="text-mist py-2">No trades yet.</p>}</section>
    </div>
  </div>
}
