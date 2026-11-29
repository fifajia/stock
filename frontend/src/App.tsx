import Sidebar from '@/components/layout/Sidebar'
import Header from '@/components/layout/Header'
import Analysis from '@/pages/Analysis'
import Watchlist from '@/pages/Watchlist'
import Strategies from '@/pages/Strategies'
import Placeholder from '@/pages/Placeholder'
import { NAV_MAP } from '@/nav'
import { useAppStore } from '@/stores/appStore'
import { useEffect, useState } from 'react'
import { http, HttpError } from '@/api/client'
import { useAuthStore } from '@/stores/authStore'
import type { AuthResponse } from '@/types/api'
import Login from '@/pages/Login'
import OperationReminders from '@/pages/OperationReminders'

export default function App() {
  const activePage = useAppStore((s) => s.activePage)
  const user = useAuthStore((state) => state.user)
  const [checking, setChecking] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true
    setChecking(true)
    setError('')
    http.get<AuthResponse>('/auth/me')
      .then((session) => { if (active) useAuthStore.getState().setSession(session) })
      .catch((err: unknown) => {
        if (active && !(err instanceof HttpError && err.status === 401)) setError((err as Error).message)
      })
      .finally(() => { if (active) setChecking(false) })
    return () => { active = false }
  }, [retry])

  if (checking) return <div className="flex min-h-screen items-center justify-center bg-slate-100 text-sm text-slate-500">正在验证登录状态…</div>
  if (error) return <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-slate-100 text-sm"><p role="alert">无法连接平台：{error}</p><button onClick={() => setRetry((value) => value + 1)} className="rounded-lg bg-indigo-600 px-4 py-2 text-white">重试</button></div>
  if (!user) return <Login />

  function renderPage() {
    switch (activePage) {
      case 'reminders':
        return <OperationReminders />
      case 'watchlist':
        return <Watchlist />
      case 'analysis':
        return <Analysis />
      case 'strategies':
        return <Strategies />
      default:
        return <Placeholder nav={NAV_MAP[activePage]} />
    }
  }

  return (
    <div className="flex h-screen overflow-hidden bg-slate-100 text-slate-900">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Header />
        <main className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{renderPage()}</main>
      </div>
    </div>
  )
}
