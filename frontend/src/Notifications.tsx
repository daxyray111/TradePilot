import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

export const useNotifications = () => useQuery({ queryKey: ['notifications'], refetchInterval: 10000,
  queryFn: () => api<{ unread: number; items: any[] }>('/notifications') })

export default function Notifications() {
  const qc = useQueryClient()
  const { data, error } = useNotifications()
  return <section className="panel">
    {error && <p>{error.message}</p>}
    {!!data?.unread && <button className="link" onClick={() => api('/notifications/read', undefined, 'POST')
      .then(() => qc.invalidateQueries({ queryKey: ['notifications'] }))}>Mark all as read</button>}
    {data && !data.items.length && <p className="text-mist">Nothing yet. Order fills, risk rejections and security changes appear here.</p>}
    {data?.items.map(n => <p key={n.id} className={`border-t border-line py-2 ${n.read ? 'text-mist' : 'font-semibold'}`}>
      {n.message} <span className="text-mist text-sm">{new Date(n.created_at).toLocaleString()}</span></p>)}
  </section>
}
