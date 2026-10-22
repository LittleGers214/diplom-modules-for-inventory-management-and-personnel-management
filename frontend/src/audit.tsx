import { useEffect, useState } from 'react'
import { api } from './api'
import type { AuditEvent, Page } from './types'
import { Empty, ErrorNotice, PageHeader, Spinner } from './ui'

export function AuditPage() {
  const [data, setData] = useState<Page<AuditEvent>>(); const [error, setError] = useState<unknown>(); const [page, setPage] = useState(1)
  useEffect(() => { api<Page<AuditEvent>>(`/audit-events?page=${page}&page_size=20`).then(setData).catch(setError) }, [page])
  return <><PageHeader eyebrow="Контроль" title="Журнал аудита" description="Неизменяемая история действий и отказов с идентификаторами трассировки." /><ErrorNotice error={error} />
    <section className="panel table-panel">{!data && !error ? <Spinner /> : !data?.items.length ? <Empty title="Событий нет" text="События появятся после действий пользователей." /> : <div className="table-scroll"><table><thead><tr><th>Время</th><th>Действие</th><th>Объект</th><th>Результат</th><th>Trace ID</th></tr></thead><tbody>{data.items.map(row => <tr key={row.id}><td>{new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' }).format(new Date(row.created_at))}</td><td><strong>{row.action}</strong></td><td>{row.object_type}</td><td><span className={`badge ${row.result === 'success' ? 'badge-active' : 'badge-muted'}`}>{row.result}</span></td><td><code>{row.trace_id}</code></td></tr>)}</tbody></table></div>}{data && data.total > 20 && <footer className="pagination"><span>{data.total} событий</span><div><button disabled={page === 1} onClick={() => setPage(p => p - 1)}>←</button><span>{page} / {Math.ceil(data.total / 20)}</span><button disabled={page >= Math.ceil(data.total / 20)} onClick={() => setPage(p => p + 1)}>→</button></div></footer>}</section></>
}
