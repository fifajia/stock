import {
  Layers,
  TrendingUp,
  LayoutDashboard,
  Activity,
  GitBranch,
  Bell,
  Database,
  History,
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
    key: 'analysis',
    label: '股票分析',
    icon: TrendingUp,
    desc: '个股 K 线看盘：标的切换 / 周期 / 技术指标',
  },
  {
    key: 'strategies',
    label: '策略中心',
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
  {
    key: 'dashboard',
    label: '行情概览',
    icon: LayoutDashboard,
    desc: '自选股池、数据覆盖与最近任务一览',
  },
  {
    key: 'monitor',
    label: '实时监控',
    icon: Activity,
    desc: '接近阈值标的的两阶段实时盯盘',
    plan: [
      '活跃集：现价接近策略阈值的子集（默认 ±2%）',
      '对活跃集轮询实时行情，绘制分时图',
      '触及阈值即触发报警（平台内弹窗 + 记录）',
      '两阶段设计：离线算阈值，实时只盯子集，降低计算量',
    ],
    api: ['GET /api/monitor/active', 'GET /api/minute/{code}', 'GET /api/quote/{code}'],
  },
  {
    key: 'alerts',
    label: '报警记录',
    icon: Bell,
    desc: '阈值命中报警的查询与状态',
    plan: [
      '报警列表：股票、策略、触发价、时间',
      '报警去重（30 分钟冷却 + 唯一键双重保障）',
      '平台内弹窗提醒 + 未读计数',
    ],
    api: ['GET /api/alerts'],
  },
  {
    key: 'collect',
    label: '数据采集',
    icon: Database,
    desc: '历史 K 线拉取、断点续传与任务进度',
  },
  {
    key: 'audit',
    label: '操作日志',
    icon: History,
    desc: '关键操作的审计留痕',
    plan: [
      '记录谁、何时、执行了什么操作',
      '采集 / 策略跑批 / 监控配置等动作留痕',
      '按时间与操作类型检索',
    ],
    api: ['GET /api/audit/logs'],
  },
]

export const NAV_MAP: Record<PageKey, NavItem> = Object.fromEntries(
  NAV.map((n) => [n.key, n]),
) as Record<PageKey, NavItem>
