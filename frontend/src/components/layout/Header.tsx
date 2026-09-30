import { NAV_MAP } from '@/nav'
import { useAppStore } from '@/stores/appStore'

/** 顶部栏：当前页面标题与说明 */
export default function Header() {
  const activePage = useAppStore((s) => s.activePage)
  const nav = NAV_MAP[activePage]

  return (
    <header className="flex h-14 shrink-0 items-center border-b border-slate-200 bg-white px-6">
      <div className="flex items-baseline gap-2">
        <h2 className="text-[15px] font-semibold text-slate-800">{nav.label}</h2>
        <span className="text-xs text-slate-400">{nav.desc}</span>
      </div>
    </header>
  )
}
