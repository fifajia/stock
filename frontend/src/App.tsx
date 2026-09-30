import Sidebar from '@/components/layout/Sidebar'
import Header from '@/components/layout/Header'
import Dashboard from '@/pages/Dashboard'
import Analysis from '@/pages/Analysis'
import Watchlist from '@/pages/Watchlist'
import Collect from '@/pages/Collect'
import Strategies from '@/pages/Strategies'
import Placeholder from '@/pages/Placeholder'
import { NAV_MAP } from '@/nav'
import { useAppStore } from '@/stores/appStore'

export default function App() {
  const activePage = useAppStore((s) => s.activePage)

  function renderPage() {
    switch (activePage) {
      case 'watchlist':
        return <Watchlist />
      case 'analysis':
        return <Analysis />
      case 'dashboard':
        return <Dashboard />
      case 'collect':
        return <Collect />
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
        <main className="flex-1 overflow-y-auto px-6 py-5">{renderPage()}</main>
      </div>
    </div>
  )
}
