import { useState } from 'react'
import { AuditPage } from './audit'
import { AssetsPage } from './assets'
import { AssetTransfersPage } from './transfers'
import { AnalyticsPage } from './analytics'
import { useAuth } from './auth'
import { configs, DirectoryPage } from './directory'
import { LoginPage, PasswordChange } from './login'
import { moduleAccess } from './module-access'
import { InventoriesPage } from './inventory'
import { Overview } from './overview'
import { AdmissionsPage, EventsPage, ProcessDocumentsPage, ResultsPage } from './processes'
import { Shell, type View } from './shell'
import { Spinner } from './ui'
import { UsersPage } from './users'

export default function App() {
  const auth = useAuth(); const [view, setView] = useState<View>('overview')
  if (auth.loading) return <main className="splash"><span className="brand-mark">К</span><Spinner label="Открываем рабочую область" /></main>
  if (!auth.user) return <LoginPage />
  if (auth.user.must_change_password) return <PasswordChange />
  const access = moduleAccess(auth.user)
  const content = view === 'overview' ? <Overview setView={setView} access={access} />
    : view === 'asset-registry' ? <AssetsPage />
    : view === 'asset-transfers' ? <AssetTransfersPage />
    : view === 'inventories' ? <InventoriesPage />
    : view === 'analytics' ? <AnalyticsPage />
    : view === 'users' ? <UsersPage />
      : view === 'audit' ? <AuditPage />
        : view === 'calendar' ? <EventsPage calendar />
          : view === 'events' ? <EventsPage />
            : view === 'my-events' ? <EventsPage mine />
              : view === 'results' ? <ResultsPage />
                : view === 'admission-records' ? <AdmissionsPage />
                  : view === 'process-documents' ? <ProcessDocumentsPage />
                    : <DirectoryPage config={configs[view]!} />
  return <Shell view={view} setView={setView} access={access}>{content}</Shell>
}
