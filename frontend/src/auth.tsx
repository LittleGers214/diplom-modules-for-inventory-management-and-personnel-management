import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, clearCsrf, login as apiLogin, onUnauthorized, setCsrf } from './api'
import type { Me } from './types'
import { hasPendingWork } from './offline'

type AuthState = {
  user: Me | null
  loading: boolean
  login: (login: string, password: string) => Promise<void>
  logout: () => Promise<void>
  refresh: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const clear = useCallback(() => { clearCsrf(); setUser(null) }, [])
  const refresh = useCallback(async () => {
    const current = await api<Me>('/me')
    const token = await api<{ csrf_token: string }>('/auth/session-csrf')
    setCsrf(token.csrf_token)
    setUser(current)
  }, [])

  useEffect(() => {
    onUnauthorized(clear)
    refresh().catch(clear).finally(() => setLoading(false))
  }, [clear, refresh])

  const value = useMemo<AuthState>(() => ({
    user,
    loading,
    login: async (name, password) => { await apiLogin(name, password); await refresh() },
    logout: async () => { if (await hasPendingWork() && !window.confirm('Есть неотправленные данные обхода. Выйти из системы? Они останутся на этом устройстве.')) return; try { await api('/auth/logout', { method: 'POST' }) } finally { clear() } },
    refresh,
  }), [clear, loading, refresh, user])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const value = useContext(AuthContext)
  if (!value) throw new Error('AuthProvider is required')
  return value
}
