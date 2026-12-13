import { useState } from 'react'
import { EmployeePortrait } from './employee-profile'
import { Notifications } from './asset-history'
import { ErrorNotice } from './ui'
import { useAuth } from './auth'
import { t, type MessageKey } from './i18n'
import type { ModuleAccess } from './module-access'

export type View = 'overview' | 'asset-registry' | 'asset-transfers' | 'inventories' | 'analytics' | 'departments' | 'locations' | 'employees' | 'categories' | 'admissions' | 'rules' | 'users' | 'audit' | 'calendar' | 'events' | 'my-events' | 'results' | 'admission-records' | 'process-documents' | 'readiness'
type Workspace = 'assets' | 'processes'
type Navigation = { id: View; label: MessageKey; icon: string; permission?: string; anyPermission?: string[] }

const processViews: View[] = ['calendar', 'events', 'my-events', 'results', 'admission-records', 'process-documents', 'readiness']
const assetNavigation: Navigation[] = [
  { id: 'asset-registry', label: 'nav.assets', icon: '▤', anyPermission: ['assets.own', 'assets.read', 'assets.manage'] },
  { id: 'asset-transfers', label: 'nav.transfers', icon: '⇄', anyPermission: ['transfers.read', 'transfers.manage', 'transfers.receive'] },
  { id: 'inventories', label: 'nav.inventories', icon: '▦', anyPermission: ['inventory.observe', 'inventory.manage', 'inventory.approve'] },
  { id: 'analytics', label: 'nav.analytics', icon: '◒', permission: 'analytics.read' },
  { id: 'departments', label: 'nav.departments', icon: '◇', permission: 'directory.read' },
  { id: 'locations', label: 'nav.locations', icon: '⌖', permission: 'directory.read' },
  { id: 'employees', label: 'nav.employees', icon: '○', permission: 'directory.read' },
  { id: 'categories', label: 'nav.categories', icon: '□', permission: 'directory.read' },
  { id: 'admissions', label: 'nav.admissions', icon: '✓', permission: 'directory.read' },
  { id: 'rules', label: 'nav.rules', icon: '↔', permission: 'directory.read' },
  { id: 'users', label: 'nav.users', icon: '♙', permission: 'users.manage' },
  { id: 'audit', label: 'nav.audit', icon: '≡', permission: 'audit.read' },
]
const processNavigation: Navigation[] = [
  { id: 'readiness', label: 'nav.readiness', icon: '◉', permission: 'readiness.read' },
  { id: 'calendar', label: 'nav.calendar', icon: '▦' },
  { id: 'events', label: 'nav.events', icon: '◇' },
  { id: 'my-events', label: 'nav.myEvents', icon: '○', permission: 'events.enroll' },
  { id: 'results', label: 'nav.results', icon: '✓', permission: 'events.manage' },
  { id: 'admission-records', label: 'nav.admissionRecords', icon: '⌁' },
  { id: 'process-documents', label: 'nav.documents', icon: '▤' },
]

export function firstAssetView(permissions: string[]): View {
  if (permissions.includes('assets.read') || permissions.includes('assets.manage')) return 'asset-registry'
  if (permissions.includes('transfers.receive')) return 'asset-transfers'
  if (permissions.includes('assets.own')) return 'asset-registry'
  if (permissions.some(item => ['inventory.observe', 'inventory.manage', 'inventory.approve'].includes(item))) return 'inventories'
  return 'departments'
}

export function Shell({ view, setView, access, children }: { view: View; setView: (view: View) => void; access: ModuleAccess; children: React.ReactNode }) {
  const auth = useAuth()
  const [open, setOpen] = useState(false)
  const [logoutError, setLogoutError] = useState<unknown>()
  const [loggingOut, setLoggingOut] = useState(false)
  const logout = async () => {
    setLogoutError(undefined); setLoggingOut(true)
    try { await auth.logout() } catch (error) { setLogoutError(error) }
    finally { setLoggingOut(false) }
  }
  const isHome = view === 'overview'
  const workspace: Workspace | null = isHome ? null : processViews.includes(view) ? 'processes' : 'assets'
  const source = workspace === 'processes' ? processNavigation : assetNavigation
  const items = source.filter(item => (!item.permission || auth.user?.permissions.includes(item.permission)) && (!item.anyPermission || item.anyPermission.some(permission => auth.user?.permissions.includes(permission))))
  const openModule = (next: Workspace) => {
    setView(next === 'assets' ? firstAssetView(auth.user?.permissions ?? []) : 'calendar')
    setOpen(false)
  }
  return <div className={`app-frame ${isHome ? 'home-state' : 'module-state'}`}>
    <header className="global-header">
      <button className="header-brand" onClick={() => setView('overview')} aria-label="На главную"><span className="brand-mark">К</span><span><strong>Контур</strong><small>Информационная система</small></span></button>
      <div className="header-modules" aria-label="Модули системы">
        {access.assets && <button className={workspace === 'assets' ? 'active' : ''} onClick={() => openModule('assets')}><span>□</span><span><strong>Имущество</strong><small>Учёт и инвентаризация</small></span></button>}
        {access.processes && <button className={workspace === 'processes' ? 'active' : ''} onClick={() => openModule('processes')}><span>◷</span><span><strong>Обучение</strong><small>События и допуски</small></span></button>}
      </div>
      <div className="header-user"><EmployeePortrait portraitKey={auth.user?.portrait_key} name={auth.user?.login ?? ""} /><div><strong>{auth.user?.login}</strong><small>{scopeLabel(auth.user?.scope)}</small></div><Notifications /><button className="logout" disabled={loggingOut} onClick={() => void logout()} title={t('common.logout')} aria-label={t('common.logout')}>↗</button></div>
      {!isHome && <button className="menu-button" onClick={() => setOpen(true)} aria-label="Открыть меню">☰</button>}
    </header>
    <div className="app-body">
      {!isHome && <aside className={`module-sidebar ${open ? 'open' : ''}`}>
        <button className="sidebar-close" onClick={() => setOpen(false)}>×</button>
        <div className="module-caption"><span>{workspace === 'assets' ? '□' : '◷'}</span><div><small>Рабочий модуль</small><strong>{workspace === 'assets' ? 'Имущество' : 'Обучение и допуски'}</strong></div></div>
        <nav>{items.map(item => <button key={item.id} className={view === item.id ? 'active' : ''} onClick={() => { setView(item.id); setOpen(false) }}><span>{item.icon}</span>{t(item.label)}</button>)}</nav>
        <button className="sidebar-home" onClick={() => { setView('overview'); setOpen(false) }}>⌂ <span>Общая главная</span></button>
      </aside>}
      {open && <button className="backdrop" onClick={() => setOpen(false)} aria-label={t('common.closeMenu')} />}
      <main className={`content ${isHome ? 'home-content' : ''}`}><ErrorNotice error={logoutError}/>{children}</main>
    </div>
  </div>
}

function scopeLabel(scope?: string) { return scope === 'organization' ? t('scope.organization') : scope === 'departments' ? t('scope.departments') : t('scope.own') }
