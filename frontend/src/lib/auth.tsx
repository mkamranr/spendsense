import { useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import type { User } from '../types'
import { api, refreshSession, session } from './api'

interface AuthState {
  user: User | null
  status: 'loading' | 'authenticated' | 'anonymous'
  login: (email: string, password: string) => Promise<void>
  register: (data: { email: string; password: string; full_name: string; default_currency: string }) => Promise<void>
  logout: () => Promise<void>
  setUser: (u: User) => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const [user, setUser] = useState<User | null>(null)
  const [status, setStatus] = useState<AuthState['status']>('loading')

  const loadMe = useCallback(async () => {
    const me = await api<User>('/auth/me')
    setUser(me)
    setStatus('authenticated')
  }, [])

  const reset = useCallback(() => {
    session.set(null)
    setUser(null)
    setStatus('anonymous')
    qc.clear()
  }, [qc])

  useEffect(() => {
    session.onLost(reset)
    refreshSession().then((ok) => (ok ? loadMe().catch(reset) : reset()))
  }, [loadMe, reset])

  const login = useCallback(
    async (email: string, password: string) => {
      const t = await api<{ access_token: string }>('/auth/login', { method: 'POST', json: { email, password } })
      session.set(t.access_token)
      await loadMe()
    },
    [loadMe],
  )

  const register = useCallback<AuthState['register']>(
    async (data) => {
      const t = await api<{ access_token: string }>('/auth/register', {
        method: 'POST',
        json: { ...data, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
      })
      session.set(t.access_token)
      await loadMe()
    },
    [loadMe],
  )

  const logout = useCallback(async () => {
    await api('/auth/logout', { method: 'POST' }).catch(() => undefined)
    reset()
  }, [reset])

  return (
    <AuthContext.Provider value={{ user, status, login, register, logout, setUser }}>{children}</AuthContext.Provider>
  )
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
