// K 线数据工具：后端日K → klinecharts 数据结构 / 周K·月K 重采样 / 行情数值格式化
import type { KlineBar } from '@/types/api'

export const UP_COLOR = '#ef232a'
export const DOWN_COLOR = '#14b143'

export const TRADE_SIGNAL_MARKS: Readonly<Partial<Record<string, { letter: string; label: string }>>> = {
  warning: { letter: 'S', label: '卖出' },
  rebuy: { letter: 'B', label: '买入' },
}

export const EXTREME_EVENT_COLORS: Readonly<Partial<Record<string, string>>> = {
  high: UP_COLOR,
  low: DOWN_COLOR,
  initial_low: '#64748b',
  cycle_start: DOWN_COLOR,
  high_start: UP_COLOR,
  cycle_high: UP_COLOR,
  origin_low: '#64748b',
  cycle_reset: DOWN_COLOR,
  warning: DOWN_COLOR,
  rebuy: UP_COLOR,
}

export type PeriodKey = 'daily' | 'weekly' | 'monthly'

export const PERIODS: { key: PeriodKey; label: string }[] = [
  { key: 'daily', label: '日K' },
  { key: 'weekly', label: '周K' },
  { key: 'monthly', label: '月K' },
]

/** 送给 klinecharts 的单根 K 线（时间戳=本地零点，避免跨日漂移） */
export interface ChartBar {
  timestamp: number
  open: number
  high: number
  low: number
  close: number
  volume: number
  turnover: number
}

function parseLocal(date: string): number {
  const [y, m, d] = date.split('-').map(Number)
  return new Date(y, m - 1, d).getTime()
}

/** 时间戳 → 'YYYY-MM-DD'（本地时区，与 parseLocal 互逆） */
export function fmtTsDate(ts: number): string {
  const d = new Date(ts)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** 后端日K行 → 图表 K 线 */
export function toChartBars(items: KlineBar[]): ChartBar[] {
  return items.map((b) => ({
    timestamp: parseLocal(b.trade_date),
    open: b.open,
    high: b.high,
    low: b.low,
    close: b.close,
    volume: b.volume,
    turnover: b.amount || 0,
  }))
}

/**
 * 日K → 周K / 月K 重采样：
 * open=组内首根开盘、high/low=组内极值、close=组内末根收盘、
 * timestamp=组内末根日期、volume/turnover=组内求和。
 */
export function resampleBars(bars: ChartBar[], period: PeriodKey): ChartBar[] {
  if (period === 'daily' || bars.length === 0) return bars
  const groups: ChartBar[] = []
  const index = new Map<string, number>()
  for (const b of bars) {
    const d = new Date(b.timestamp)
    let key: string
    if (period === 'monthly') {
      key = `${d.getFullYear()}-${d.getMonth()}`
    } else {
      // 自然周：本周一作为分组键
      const monday = new Date(d)
      monday.setDate(d.getDate() - ((d.getDay() + 6) % 7))
      key = `${monday.getFullYear()}-${monday.getMonth()}-${monday.getDate()}`
    }
    const gi = index.get(key)
    if (gi === undefined) {
      index.set(key, groups.length)
      groups.push({ ...b })
    } else {
      const g = groups[gi]
      g.high = Math.max(g.high, b.high)
      g.low = Math.min(g.low, b.low)
      g.close = b.close
      g.timestamp = b.timestamp
      g.volume += b.volume
      g.turnover += b.turnover
    }
  }
  return groups
}

/* ---------------- 行情数值格式化 ---------------- */

/** 中文单位缩写：万 / 亿（不足万显示整数） */
export function fmtCN(n: number, digits = 2): string {
  const abs = Math.abs(n)
  if (abs >= 1e8) return `${(n / 1e8).toFixed(digits)}亿`
  if (abs >= 1e4) return `${(n / 1e4).toFixed(digits)}万`
  return String(Math.round(n))
}

/** 成交量(股) → 手 */
export function fmtHands(volume: number): string {
  return `${fmtCN(volume / 100)}手`
}

/** 价格保留两位（A股常规） */
export function fmtPrice(n: number): string {
  return n.toFixed(2)
}

/** 涨跌额文本（带 +/- 号） */
export function fmtChg(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return '—'
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}`
}

/** 涨跌幅文本（带 +/- 号与 %） */
export function fmtPct(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return '—'
  return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`
}

/** 涨跌配色类（A股习惯：红涨绿跌） */
export function signColor(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n) || n === 0) return 'text-slate-800'
  return n > 0 ? 'text-rise' : 'text-fall'
}
