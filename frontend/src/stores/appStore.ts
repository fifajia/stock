import { create } from 'zustand'
import { http } from '@/api/client'
import type { ReminderPendingCount } from '@/types/api'

let reminderCountRequest = 0

/** 侧边导航页面标识（与应用菜单一一对应） */
export type PageKey =
  | 'analysis'
  | 'watchlist'
  | 'strategies'
  | 'reminders'

interface AppState {
  /** 当前所在功能页（侧边栏激活项） */
  activePage: PageKey
  setActivePage: (page: PageKey) => void
  /** 当前选中的股票（K 线页 / 监控页共用） */
  currentStock: string | null
  period: string
  setStock: (code: string | null) => void
  setPeriod: (period: string) => void
  analysisFocus: { code: string; trade_date: string; record_type: string; reason: string } | null
  setAnalysisFocus: (focus: AppState['analysisFocus']) => void
  reminderStock: string | null
  setReminderStock: (code: string | null) => void
  pendingReminderCount: number | null
  setPendingReminderCount: (count: number | null) => void
  refreshReminderCount: () => Promise<void>
}

export const useAppStore = create<AppState>((set) => ({
  activePage: 'watchlist',
  setActivePage: (page) => set({ activePage: page }),
  currentStock: null,
  period: 'daily',
  setStock: (code) => set({ currentStock: code }),
  setPeriod: (period) => set({ period }),
  analysisFocus: null,
  setAnalysisFocus: (analysisFocus) => set({ analysisFocus }),
  reminderStock: null,
  setReminderStock: (reminderStock) => set({ reminderStock }),
  pendingReminderCount: null,
  setPendingReminderCount: (pendingReminderCount) => {
    reminderCountRequest++
    set({ pendingReminderCount })
  },
  refreshReminderCount: async () => {
    const request = ++reminderCountRequest
    try {
      const result = await http.get<ReminderPendingCount>('/operation-reminders/pending-count')
      if (request === reminderCountRequest) set({ pendingReminderCount: result.pending_count })
    } catch {
      // 查询失败不影响已完成的业务操作，下次刷新或提醒变更后再更新。
    }
  },
}))
