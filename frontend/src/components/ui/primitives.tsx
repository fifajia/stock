import type { ReactNode } from 'react'
import { Loader2 } from 'lucide-react'

/** 白色卡片容器 */
export function Card({
  children,
  className = '',
  title,
  extra,
}: {
  children: ReactNode
  className?: string
  title?: string
  extra?: ReactNode
}) {
  return (
    <div className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {(title || extra) && (
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          {title && <h3 className="text-sm font-semibold text-slate-800">{title}</h3>}
          {extra}
        </div>
      )}
      <div className="px-5 py-4">{children}</div>
    </div>
  )
}

type BadgeTone = 'ok' | 'err' | 'run' | 'idle' | 'info'

const badgeTones: Record<BadgeTone, string> = {
  ok: 'bg-emerald-50 text-emerald-600 ring-emerald-600/20',
  err: 'bg-rose-50 text-rose-600 ring-rose-600/20',
  run: 'bg-sky-50 text-sky-600 ring-sky-600/20',
  idle: 'bg-slate-100 text-slate-500 ring-slate-500/20',
  info: 'bg-indigo-50 text-indigo-600 ring-indigo-600/20',
}

/** 状态小徽标 */
export function Badge({
  tone = 'idle',
  children,
}: {
  tone?: BadgeTone
  children: ReactNode
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${badgeTones[tone]}`}
    >
      {children}
    </span>
  )
}

type BtnVariant = 'primary' | 'outline' | 'ghost' | 'danger' | 'accent'

const btnVariants: Record<BtnVariant, string> = {
  primary: 'bg-indigo-600 text-white hover:bg-indigo-500 disabled:bg-indigo-300',
  outline: 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 disabled:text-slate-400',
  accent: 'border border-indigo-200 bg-white text-indigo-700 hover:bg-indigo-50 hover:border-indigo-300 disabled:text-indigo-300',
  ghost: 'text-slate-600 hover:bg-slate-100 disabled:text-slate-300',
  danger: 'bg-rose-600 text-white hover:bg-rose-500 disabled:bg-rose-300',
}

/** 按钮 */
export function Button({
  variant = 'primary',
  onClick,
  disabled,
  loading = false,
  title,
  className = '',
  children,
}: {
  variant?: BtnVariant
  onClick?: () => void
  disabled?: boolean
  loading?: boolean
  title?: string
  className?: string
  children: ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled || loading}
      title={title}
      className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed ${btnVariants[variant]} ${className}`}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" />}
      {children}
    </button>
  )
}

/** 顶部统计数字卡片 */
export function StatCard({
  label,
  value,
  hint,
  accent = 'text-slate-900',
}: {
  label: string
  value: string | number
  hint?: string
  accent?: string
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="text-sm text-slate-500">{label}</div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${accent}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-400">{hint}</div>}
    </div>
  )
}

/** 表格样式辅助类（统一表头/表体视觉） */
export const thCls = 'px-4 py-2.5 text-left text-xs font-medium text-slate-500 whitespace-nowrap'
export const tdCls = 'px-4 py-2.5 text-sm text-slate-700 whitespace-nowrap'
