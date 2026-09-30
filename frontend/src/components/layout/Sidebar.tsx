import { CandlestickChart } from 'lucide-react'
import { NAV } from '@/nav'
import { useAppStore } from '@/stores/appStore'

/** 左侧导航栏 */
export default function Sidebar() {
  const activePage = useAppStore((s) => s.activePage)
  const setActivePage = useAppStore((s) => s.setActivePage)

  return (
    <aside className="flex w-56 shrink-0 flex-col bg-slate-900 text-slate-300">
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-5 py-4.5 pb-5 pt-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500 text-white">
          <CandlestickChart className="h-5 w-5" />
        </div>
        <div>
          <div className="text-[15px] font-semibold text-white">股票分析监控</div>
          <div className="text-[11px] text-slate-400">A-Share Monitor</div>
        </div>
      </div>

      {/* 导航项 */}
      <nav className="mt-2 flex-1 space-y-1 px-3">
        {NAV.map((item) => {
          const Icon = item.icon
          const active = item.key === activePage
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => setActivePage(item.key)}
              title={item.desc}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${
                active
                  ? 'bg-indigo-600 font-medium text-white'
                  : 'text-slate-300 hover:bg-white/10 hover:text-white'
              }`}
            >
              <Icon className={`h-4.5 w-4.5 ${active ? 'text-white' : 'text-slate-400'}`} />
              <span className="flex-1 text-left">{item.label}</span>
            </button>
          )
        })}
      </nav>

      <div className="px-5 py-4 text-[11px] leading-relaxed text-slate-500">
        数据源：腾讯自选股
        <br />
        后端：127.0.0.1:8000
      </div>
    </aside>
  )
}
