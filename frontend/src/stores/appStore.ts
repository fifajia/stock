import { create } from 'zustand'

/** 侧边导航页面标识（与应用菜单一一对应） */
export type PageKey =
  | 'dashboard'
  | 'analysis'
  | 'monitor'
  | 'watchlist'
  | 'strategies'
  | 'alerts'
  | 'collect'
  | 'audit'

interface AppState {
  /** 当前所在功能页（侧边栏激活项） */
  activePage: PageKey
  setActivePage: (page: PageKey) => void
  /** 当前选中的股票（K 线页 / 监控页共用） */
  currentStock: string | null
  period: string
  setStock: (code: string | null) => void
  setPeriod: (period: string) => void
}

export const useAppStore = create<AppState>((set) => ({
  activePage: 'watchlist',
  setActivePage: (page) => set({ activePage: page }),
  currentStock: null,
  period: 'daily',
  setStock: (code) => set({ currentStock: code }),
  setPeriod: (period) => set({ period }),
}))
