import { CandlestickChart } from 'lucide-react'
import { useEffect } from 'react'
import { NAV } from '@/nav'
import { useAppStore } from '@/stores/appStore'

/** 左侧导航栏 */
export default function Sidebar() {
  const activePage = useAppStore((s) => s.activePage)
  const setActivePage = useAppStore((s) => s.setActivePage)
  const pendingCount = useAppStore((s) => s.pendingReminderCount)
  const refreshReminderCount = useAppStore((s) => s.refreshReminderCount)
  const setPendingReminderCount = useAppStore((s) => s.setPendingReminderCount)

  useEffect(() => {
    void refreshReminderCount()
    return () => {
      setPendingReminderCount(null)
    }
  }, [refreshReminderCount, setPendingReminderCount])

  return (
    <aside className="flex w-20 shrink-0 flex-col border-r border-slate-200 bg-slate-50 text-slate-600">
      {/* Logo */}
      <div className="flex h-14 shrink-0 items-center justify-center border-b border-slate-200 bg-white">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
          <CandlestickChart className="h-5 w-5" aria-hidden="true" />
        </div>
      </div>

      {/* 导航项 */}
      <nav aria-label="主导航" className="flex-1 space-y-2 px-1.5 py-4">
        {NAV.map((item) => {
          const Icon = item.icon
          const active = item.key === activePage
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => setActivePage(item.key)}
              aria-current={active ? 'page' : undefined}
              title={`${item.label}：${item.desc}${item.key === 'reminders' && pendingCount ? `，${pendingCount} 条待确认` : ''}`}
              aria-label={item.key === 'reminders' && pendingCount ? `${item.label}，${pendingCount} 条待确认` : item.label}
              className={`relative flex w-full flex-col items-center justify-center gap-1.5 rounded-lg px-1 py-3 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-50 ${
                active
                  ? 'bg-indigo-100/70 font-semibold text-indigo-700'
                  : 'text-slate-600 hover:bg-slate-200/60 hover:text-slate-900'
              }`}
            >
              <Icon aria-hidden="true" className={`h-5 w-5 shrink-0 ${active ? 'text-indigo-600' : 'text-slate-500'}`} />
              <span className="whitespace-nowrap">{item.label}</span>
              {item.key === 'reminders' && pendingCount !== null && pendingCount > 0 && <span aria-hidden="true" className="absolute -right-1 -top-1 min-w-5 rounded-full bg-rose-100 px-1.5 text-center text-xs font-semibold leading-5 text-rose-700 ring-2 ring-slate-50">{pendingCount}</span>}
            </button>
          )
        })}
      </nav>

    </aside>
  )
}
