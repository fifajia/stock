import { useState, type FormEvent } from 'react'
import { CandlestickChart } from 'lucide-react'
import { http } from '@/api/client'
import { useAuthStore } from '@/stores/authStore'
import type { AuthResponse } from '@/types/api'

export default function Login() {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const setSession = useAuthStore((state) => state.setSession)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const session = await http.post<AuthResponse>('/auth/login', { username: username.trim(), password })
      setPassword('')
      setSession(session)
    } catch (err) {
      setError((err as Error).message)
      setPassword('')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-100 px-4 text-slate-900">
      <form onSubmit={(event) => void submit(event)} className="w-full max-w-sm space-y-5 rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <div className="flex items-center gap-3">
          <CandlestickChart className="h-9 w-9 text-indigo-600" />
          <div><h1 className="text-lg font-semibold">股票分析监控</h1><p className="mt-1 text-xs text-slate-500">请使用分配的账号登录</p></div>
        </div>
        <label className="block text-sm font-medium">用户名
          <input name="username" autoComplete="username" required minLength={3} maxLength={64} value={username} onChange={(event) => setUsername(event.target.value)} className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-indigo-500" />
        </label>
        <label className="block text-sm font-medium">密码
          <input name="password" type="password" autoComplete="current-password" required minLength={8} maxLength={20} value={password} onChange={(event) => setPassword(event.target.value)} className="mt-2 w-full rounded-lg border border-slate-300 px-3 py-2 outline-none focus:border-indigo-500" />
        </label>
        {error && <p role="alert" className="text-sm text-rose-600">{error}</p>}
        <button type="submit" disabled={busy} className="w-full rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:cursor-not-allowed disabled:bg-indigo-300">{busy ? '登录中…' : '登录'}</button>
        <p className="text-xs text-slate-400">账号由维护人员创建。如需重置密码，请联系维护人员。</p>
      </form>
    </main>
  )
}
