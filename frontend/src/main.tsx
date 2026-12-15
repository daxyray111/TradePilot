import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { api, refresh, setAccess } from './api'
import Auth from './Auth'
import { Admin, Markets, Settings, type User } from './pages'
import { Dashboard, History, Portfolio } from './Trade'
import Pro from './Pro'
import Risk from './Risk'
import Signals from './Signals'
import Brokers from './Brokers'
import Backtesting, { Report } from './Analytics'
import Strategies, { useStrategies } from './Strategies'
import Notifications, { useNotifications } from './Notifications'
import Scanner from './Scanner'
import { BrokerHome, Exchange, Options, Wallet } from './Broker'
import Earnings, { OwnerEarnings } from './Sharing'
import './index.css'

const later: Record<string, number> = {  }
const groups: [string, string[]][] = [['Trade', ['Dashboard', 'Markets', 'Trading Terminal']],
  ['Broker', ['Broker', 'Options', 'Exchange']],
  ['AI and automation', ['AI Signals', 'Strategies', 'Backtesting']],
  ['Account', ['Portfolio', 'Earnings', 'Trade History', 'Risk Management', 'Broker Connections']],
  ['More', ['Notifications', 'Settings', 'Administration']]]
const icons: Record<string, string> = {
  'Dashboard': 'M3 3h8v8H3zM13 3h8v8h-8zM3 13h8v8H3zM13 13h8v8h-8z', 'Markets': 'M3 17l6-6 4 4 8-8M15 7h6v6',
  'Trading Terminal': 'M7 3v18M4 7h6v8H4zM17 3v18M14 9h6v7h-6z', 'AI Signals': 'M12 3l2 7 7 2-7 2-2 7-2-7-7-2 7-2z',
  'Strategies': 'M4 6h10M18 6h2M4 12h2M10 12h10M4 18h12M20 18h0M16 4v4M8 10v4M18 16v4', 'Backtesting': 'M4 5v5h5M4 10a8 8 0 1 1 1 7M12 8v5l3 2',
  'Broker': 'M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6', 'Options': 'M4 18l5-6 4 3 7-9M16 6h4v4', 'Exchange': 'M7 4v14M3 14l4 4 4-4M17 20V6M13 10l4-4 4 4',
  'Earnings': 'M12 3v18M17 7H9a3 3 0 0 0 0 6h6a3 3 0 0 1 0 6H6',
  'Portfolio': 'M3 8h18v12H3zM8 8V4h8v4', 'Trade History': 'M8 6h13M8 12h13M8 18h13M3 6h1M3 12h1M3 18h1',
  'Risk Management': 'M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z', 'Broker Connections': 'M9 7V3M15 7V3M6 7h12v4a6 6 0 0 1-12 0zM12 17v4',
  'Notifications': 'M6 16V10a6 6 0 0 1 12 0v6l2 2H4zM10 21h4', 'Settings': 'M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M5 19l3-3M16 8l3-3',
  'Administration': 'M12 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c1-9 15-9 16 0' }
const client = new QueryClient()
try { document.documentElement.dataset.theme = localStorage.getItem('theme2') || 'dark' } catch { /* dark by default */ }

function Mode() {
  const active = useStrategies().data?.filter(s => s.active) ?? []
  const mode = active.some(s => s.mode === 'auto') ? 'automated' : active.length ? 'AI-assisted (you approve)' : 'manual'
  return <p className="border-b border-go px-3 py-1"><strong className="text-go">Paper mode, {mode}.</strong> No real money is used and strategies stay on paper.</p>
}

function Ticker() {
  const { data, error } = useQuery({ queryKey: ['prices'], refetchInterval: 10000, queryFn: () => api('/markets/prices') })
  return <div className="flex gap-6 overflow-x-auto whitespace-nowrap bg-deck border-b border-line px-3 py-1.5">
    {error ? <span className="text-amber-300">Prices unavailable or out of date.</span> : data?.prices.map((p: any) => <span key={p.symbol}>
      <span className="text-mist">{p.symbol}</span> {Number(p.price).toLocaleString(undefined, { maximumFractionDigits: 4 })}{' '}
      <span className={Number(p.change_percent) < 0 ? 'text-red-400' : 'text-go'}>{Number(p.change_percent).toFixed(2)}%</span></span>)}
  </div>
}

function TopBar() {
  const { data } = useQuery({ queryKey: ['portfolio'], refetchInterval: 5000, queryFn: () => api('/portfolio') })
  const [theme, setTheme] = useState(() => { try { return localStorage.getItem('theme2') || 'dark' } catch { return 'dark' } })
  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem('theme2', theme) } catch { /* not saved */ } }, [theme])
  return <header className="flex items-center gap-3 bg-deck border-b border-line px-3 py-2">
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true" className="text-go"><path d="M2 20 11 2l9 18-9-5z" fill="currentColor" /></svg>
    <strong className="text-base flex-1 whitespace-nowrap">TradePilot AI</strong>
    <button className="link whitespace-nowrap" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? 'Dark mode' : 'Light mode'}</button>
    <span className="border border-line rounded px-3 py-1 whitespace-nowrap"><span className="text-mist hidden sm:inline">Paper balance </span>
      <strong>{data ? Number(data.equity).toLocaleString(undefined, { maximumFractionDigits: 2 }) : '—'} USDT</strong></span>
  </header>
}

function Shell({ onLogout }: { onLogout: () => void }) {
  const [page, setPage] = useState('Trading Terminal')
  const [open, setOpen] = useState(false)
  const unread = useNotifications().data?.unread
  const { data: user, error } = useQuery({ queryKey: ['me'], queryFn: () => api<User>('/users/me') })
  if (!user) return <p className="p-6">{error ? <>{error.message} <button className="link" onClick={onLogout}>Log in again</button></> : 'Loading…'}</p>
  const admin = user.roles.some(r => r === 'admin' || r === 'super_admin')
  if (page === 'Trading Terminal') return <>
    <Pro unread={unread} go={setPage} onMenu={() => setOpen(true)} />
    {open && <div className="fixed inset-0 z-40 bg-black/50" onClick={() => setOpen(false)}>
      <nav aria-label="Pages" className="w-56 h-full overflow-y-auto bg-deck p-3 border-r border-line" onClick={e => e.stopPropagation()}>
        {groups.flatMap(g => g[1]).filter(n => n !== 'Administration' || admin).map(n =>
          <button key={n} className={`block w-full text-left px-3 py-2 rounded ${n === page ? 'bg-hull text-go' : ''}`} onClick={() => { setPage(n); setOpen(false) }}>{n}</button>)}
        <button className="link px-3 py-2" onClick={onLogout}>Log out</button>
      </nav>
    </div>}
  </>
  return (
    <div className="flex flex-col min-h-screen">
      <TopBar />
      <div className="md:flex flex-1">
      <nav className="bg-deck md:w-52 shrink-0 p-2 border-r border-line">
        <div className="flex justify-between"><strong className="md:hidden">Pages</strong>
          <button className="md:hidden link" aria-expanded={open} onClick={() => setOpen(!open)}>Menu</button></div>
        <ul className={`${open ? '' : 'hidden'} md:block mt-4`}>
          {groups.map(([title, pages]) => <li key={title} className="mb-3">
            <h2 className="px-3 pb-1 text-xs text-mist opacity-70">{title}</h2>
            <ul>{pages.filter(n => n !== 'Administration' || admin).map(n => <li key={n}>
              <button onClick={() => { setPage(n); setOpen(false) }} aria-current={n === page ? 'page' : undefined}
                className={`flex items-center gap-2 w-full text-left rounded-sm px-3 py-1.5 cursor-pointer ${n === page ? 'bg-hull text-go' : 'text-mist'}`}>
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0"><path d={icons[n]} /></svg>
                {n}{n === 'Notifications' && unread ? ` (${unread})` : ''}</button></li>)}</ul></li>)}
          <li><button className="px-3 py-2 link" onClick={onLogout}>Log out</button></li>
        </ul>
      </nav>
      <div className="flex-1 min-w-0">
        <Mode />
        <Ticker />
        <main className="p-2 space-y-2">
          <h1 className="text-base font-semibold">{page}</h1>
          {page === 'Dashboard' ? <Dashboard /> : page === 'Markets' ? <Markets /> : page === 'Portfolio' ? <><Wallet go={setPage} /><Portfolio /><Report /></> : page === 'Broker' ? <BrokerHome go={setPage} /> : page === 'Options' ? <Options /> : page === 'Exchange' ? <Exchange go={setPage} /> : page === 'Earnings' ? <Earnings /> : page === 'Backtesting' ? <Backtesting />
            : page === 'Trade History' ? <History />
            : page === 'Risk Management' ? <Risk />
            : page === 'AI Signals' ? <><Scanner /><div id="signals" className="space-y-2"><Signals /></div></>
            : page === 'Notifications' ? <Notifications />
            : page === 'Strategies' ? <Strategies />
            : page === 'Broker Connections' ? <Brokers />
            : page === 'Settings' ? <Settings user={user} /> : page === 'Administration' ? <><Admin />{user.roles.includes('super_admin') && <OwnerEarnings />}</>
            : <p className="panel text-mist">{page} is built in Phase {later[page]}.</p>}
        </main>
        <footer className="border-t border-line text-mist p-3">Paper trading simulator. No real money is held or traded. Trading real markets carries a high risk of loss.</footer>
      </div>
      </div>
    </div>
  )
}

function App() {
  const [state, setState] = useState<'loading' | 'in' | 'out'>('loading')
  useEffect(() => { refresh().then(ok => setState(ok ? 'in' : 'out'), () => setState('out')) }, [])
  useEffect(() => {
    const ended = () => { setAccess(''); client.clear(); setState('out') }
    window.addEventListener('session-ended', ended)
    return () => window.removeEventListener('session-ended', ended)
  }, [])
  async function logout() {
    await api('/auth/logout', undefined, 'POST').catch(() => {})
    setAccess(''); client.clear(); setState('out')
  }
  if (state === 'loading') return <p className="p-6">Loading…</p>
  return state === 'in' ? <Shell onLogout={logout} /> : <Auth onLogin={() => setState('in')} />
}

createRoot(document.getElementById('root')!).render(<QueryClientProvider client={client}><App /></QueryClientProvider>)
