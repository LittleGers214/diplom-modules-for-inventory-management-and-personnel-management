import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import type { Page } from './types'
import { ErrorNotice } from './ui'

type Notification = { id: string; message: string; created_at: string; read_at: string | null }
type RouteEntry = { id: string; title: string; detail: string; occurred_at: string }
const time = (value: string) => new Date(value).toLocaleString('ru-RU')

export function Notifications() {
  const [open, setOpen] = useState(false)
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Page<Notification> & { unread_count: number }>()
  const [error, setError] = useState<unknown>()
  const load = useCallback(() => api<Page<Notification> & { unread_count: number }>(`/notifications?page=${page}&page_size=20`).then(setData).catch(setError), [page])
  useEffect(() => { void load(); const timer = window.setInterval(load, 30000); window.addEventListener('notifications-changed', load); return () => { clearInterval(timer); window.removeEventListener('notifications-changed', load) } }, [load])
  const read = async (id: string) => { try { await api(`/notifications/${id}/read`, { method: 'POST', body: '{}' }); await load() } catch (reason) { setError(reason) } }
  return <><button className="text-button notification-trigger" onClick={() => { setOpen(true); void load() }} aria-label="Уведомления" title="Уведомления">♧ {data?.unread_count ?? 0}</button>{open && <div className="modal-layer" role="dialog" aria-modal="true"><button className="modal-backdrop" onClick={() => setOpen(false)} aria-label="Закрыть" /><section className="modal panel"><header><h2>Уведомления</h2><button className="icon-button" onClick={() => setOpen(false)}>×</button></header><ErrorNotice error={error} />{data?.items.map(item => <article className="route-entry" key={item.id}><p>{item.message}</p><small>{time(item.created_at)}</small>{!item.read_at && <button className="text-button" onClick={() => void read(item.id)}>Прочитано</button>}</article>)}{!data?.total && <p>Уведомлений пока нет</p>}<footer><button disabled={page === 1} onClick={() => setPage(p => p - 1)}>←</button><span>{page}</span><button disabled={!data || page * 20 >= data.total} onClick={() => setPage(p => p + 1)}>→</button></footer></section></div>}</>
}

export function AssetRoute({ assetId }: { assetId: string }) {
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Page<RouteEntry>>()
  const [error, setError] = useState<unknown>()
  useEffect(() => { api<Page<RouteEntry>>(`/assets/${assetId}/route?page=${page}`).then(setData).catch(setError) }, [assetId, page])
  return <section><h3>Маршрут оборудования</h3><ErrorNotice error={error} />{data?.items.map((entry, index) => <article className="route-entry" key={`${entry.id}-${index}`}><strong>{entry.title}</strong><small>{time(entry.occurred_at)}</small><p>{entry.detail}</p></article>)}{data && data.total > 20 && <footer><button disabled={page === 1} onClick={() => setPage(p => p - 1)}>←</button><span>{page}</span><button disabled={page * 20 >= data.total} onClick={() => setPage(p => p + 1)}>→</button></footer>}</section>
}
