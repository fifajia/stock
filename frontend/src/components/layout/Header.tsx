import { NAV_MAP } from '@/nav'
import { useAppStore } from '@/stores/appStore'
import { useAuthStore } from '@/stores/authStore'
import { http } from '@/api/client'
import { useState } from 'react'
import { Button } from '@/components/ui/primitives'

/** 顶部栏：当前页面标题与说明 */
export default function Header() {
  const activePage = useAppStore((s) => s.activePage)
  const nav = NAV_MAP[activePage]
  const user = useAuthStore((state) => state.user)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function logout() {
    setBusy(true)
    setError('')
    try {
      await http.post('/auth/logout')
      useAuthStore.getState().clearSession()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <header className="flex h-14 shrink-0 items-center border-b border-slate-200 bg-white px-6">
      <div className="flex items-baseline gap-2">
        <h2 className="text-[15px] font-semibold text-slate-800">{nav.label}</h2>
        <span className="text-xs text-slate-400">{nav.desc}</span>
      </div>
      <div className="ml-auto flex items-center gap-3 text-xs text-slate-500">
        {error && <span role="alert" className="text-rose-600">{error}</span>}
        <span>{user?.username} · {user?.role === 'operator' ? '可操作' : '只读'}</span>
        <Button variant="outline" onClick={() => void logout()} loading={busy}>退出登录</Button>
      </div>
    </header>
  )
}
