import { useEffect, useState } from 'react'
import { api } from './api'
import { ErrorNotice } from './ui'
import { firstAssetView } from './shell'
import { useAuth } from './auth'
import type { ModuleAccess } from './module-access'
import type { View } from './shell'
import type { EventRecord, Inventory, Page, ReadinessDashboard } from './types'

const date = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' })

export function Overview({ setView, access }: { setView: (view: View) => void; access: ModuleAccess }) {
  const { user } = useAuth()
  const [error, setError] = useState<unknown>()
  const [events, setEvents] = useState<EventRecord[]>([])
  const [inventories, setInventories] = useState<Inventory[]>([])
  const [readiness, setReadiness] = useState<ReadinessDashboard>()
  useEffect(() => {
    setError(undefined)
    if (access.processes) api<Page<EventRecord>>('/events?page_size=6').then(page => setEvents(page.items)).catch(setError)
    if (user?.permissions.includes('readiness.read')) api<ReadinessDashboard>('/readiness-dashboard').then(setReadiness).catch(setError)
    if (access.assets && user?.permissions.some(item => ['inventory.observe', 'inventory.manage', 'inventory.approve', 'analytics.read'].includes(item))) api<Page<Inventory>>('/inventories?page_size=6').then(page => setInventories(page.items)).catch(setError)
  }, [access.assets, access.processes, user?.permissions])
  const assetView = firstAssetView(user?.permissions ?? [])
  const featured = events.find(item => item.status === 'published')
  return <div className="news-home">
    <ErrorNotice error={error}/>
    <section className="news-welcome"><div><span className="eyebrow">Главная страница</span><h1>Добро пожаловать, {user?.login}</h1><p>Новости организации, ближайшие мероприятия и важные рабочие объявления.</p></div><time>{new Intl.DateTimeFormat('ru-RU', { dateStyle: 'full' }).format(new Date())}</time></section>
    <section className="news-layout">
      <article className="lead-news">
        <div className="lead-news-art"><span>К</span></div>
        <div><span className="news-label">Главная новость</span><h2>{featured ? featured.title : 'Единая система готова к работе'}</h2><p>{featured?.description || 'Учёт имущества, инвентаризация, обучение и допуски теперь доступны в одном защищённом пространстве.'}</p>{featured ? <button className="text-button" onClick={() => setView('calendar')}>Посмотреть мероприятие →</button> : <small>Информационный центр организации</small>}</div>
      </article>
      <aside className="news-aside"><header><span className="eyebrow">Ближайшее</span><strong>{events.length + inventories.length}</strong></header>{events.slice(0, 2).map(item => <button key={item.id} onClick={() => setView('calendar')}><span className="news-date">{date.format(new Date(item.starts_at))}</span><span><strong>{item.title}</strong><small>{item.venue}</small></span></button>)}{inventories.slice(0, 2).map(item => <button key={item.id} onClick={() => setView('inventories')}><span className="news-date">{date.format(new Date(item.starts_on))}</span><span><strong>{item.title}</strong><small>Инвентаризация · {item.status}</small></span></button>)}{!events.length && !inventories.length && <p>Новых событий и проверок пока нет.</p>}</aside>
    </section>
    {readiness && <section className="news-section"><header><div><span className="eyebrow">Контур готовности</span><h2>Риски выполнения работ</h2></div><button className="text-button" onClick={() => setView('readiness')}>Открыть матрицу →</button></header><div className="news-grid"><article className="news-card"><span>Требуют решения</span><h3>{readiness.blocked} сотрудников не готовы</h3><p>Отсутствует обязательный допуск, результат или оборудование.</p></article><article className="news-card accent"><span>Срок действия</span><h3>{readiness.warning} допусков требуют внимания</h3><p>Допуски истекают в пределах настроенного срока предупреждения.</p></article><article className="news-card"><span>Маршрут построен</span><h3>{readiness.planned} обучений запланировано</h3><p>Сотрудники уже записаны на мероприятия, закрывающие требования.</p></article></div></section>}
    <section className="news-section"><header><div><span className="eyebrow">Информационная лента</span><h2>Новости и объявления</h2></div><span>Обновляется для вашей роли</span></header><div className="news-grid"><article className="news-card accent"><span>20 октября</span><h3>Рабочие модули разделены</h3><p>Вы видите только те направления и команды, которые разрешены вашей ролью.</p></article><article className="news-card"><span>Объявление</span><h3>Проверяйте ближайшие события</h3><p>Запись на занятия и экзамены доступна в модуле обучения.</p></article><article className="news-card"><span>Напоминание</span><h3>Подготовка к инвентаризации</h3><p>Перед обходом загрузите офлайн-пакет на мобильное устройство.</p></article></div></section>
    <section className="home-modules"><header><div><span className="eyebrow">Рабочие области</span><h2>Доступные вам модули</h2></div></header><div>{access.assets && <button onClick={() => setView(assetView)}><span>□</span><div><strong>Имущество</strong><small>Учёт, штрихкоды и инвентаризация</small></div><b>→</b></button>}{access.processes && <button onClick={() => setView('calendar')}><span>◷</span><div><strong>Обучение и допуски</strong><small>Курсы, занятия, экзамены и результаты</small></div><b>→</b></button>}</div></section>
  </div>
}
