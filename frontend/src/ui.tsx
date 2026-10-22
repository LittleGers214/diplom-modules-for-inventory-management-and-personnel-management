import { useEffect, useState } from 'react'
import { ApiError } from './api'

export function ErrorNotice({ error, onClose }: { error: unknown; onClose?: () => void }) {
  if (!error) return null
  const apiError = error instanceof ApiError ? error : null
  return <div className="notice notice-error" role="alert">
    <div><strong>{apiError?.body.message ?? 'Не удалось выполнить действие'}</strong>
      {apiError?.body.trace_id && <small>Код обращения: {apiError.body.trace_id}</small>}
    </div>
    {onClose && <button className="icon-button" onClick={onClose} aria-label="Закрыть">×</button>}
  </div>
}

export function StatusBadge({ active }: { active: boolean }) {
  return <span className={`badge ${active ? 'badge-active' : 'badge-muted'}`}>{active ? 'Активно' : 'В архиве'}</span>
}

export function Spinner({ label = 'Загрузка данных' }: { label?: string }) {
  return <div className="loading" role="status"><span className="spinner" />{label}</div>
}

export function Empty({ title, text }: { title: string; text: string }) {
  return <div className="empty"><span>○</span><h3>{title}</h3><p>{text}</p></div>
}

export function useDebounced<T>(value: T, delay = 300) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => { const id = window.setTimeout(() => setDebounced(value), delay); return () => clearTimeout(id) }, [delay, value])
  return debounced
}

export function PageHeader({ eyebrow, title, description, action }: {
  eyebrow: string; title: string; description: string; action?: React.ReactNode
}) {
  return <header className="page-header"><div><span className="eyebrow">{eyebrow}</span><h1>{title}</h1><p>{description}</p></div>{action}</header>
}
