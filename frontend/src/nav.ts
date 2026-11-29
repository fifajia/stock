import {
  Layers,
  TrendingUp,
  GitBranch,
  BellRing,
  type LucideIcon,
} from 'lucide-react'
import type { PageKey } from '@/stores/appStore'

export interface NavItem {
  key: PageKey
  label: string
  icon: LucideIcon
  desc: string
  /** 模块规划要点（用于占位页展示） */
  plan?: string[]
  /** 模块依赖的后端接口 */
  api?: string[]
}

/** 左侧导航配置：顺序即显示顺序 */
export const NAV: NavItem[] = [
  {
    key: 'watchlist',
    label: '股票池',
    icon: Layers,
    desc: '关注标的的维护与历史数据同步',
  },
  {
    key: 'reminders',
    label: '操作提醒',
    icon: BellRing,
    desc: '买卖信号确认与处理记录',
  },
  {
    key: 'analysis',
    label: '股票分析',
    icon: TrendingUp,
    desc: '个股 K 线看盘：标的切换 / 周期 / 技术指标',
  },
  {
    key: 'strategies',
    label: '策略管理',
    icon: GitBranch,
    desc: '策略插件开关、参数与计算结果',
    plan: [
      '插件式策略：止盈 / 止损 / 追高 / 抄底',
      '策略启用开关与参数配置（JSON）',
      '一键全池跑批，结果与阈值落库',
      '查看每只股票 × 每个策略的最新信号与阈值',
    ],
    api: ['GET /api/strategies', 'POST /api/strategy/run', 'GET /api/strategy/result'],
  },
]

export const NAV_MAP: Record<PageKey, NavItem> = Object.fromEntries(
  NAV.map((n) => [n.key, n]),
) as Record<PageKey, NavItem>
