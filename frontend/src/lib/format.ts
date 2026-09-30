// 轻量格式化工具（无第三方依赖）

/** 将 "sh600000" 拆分为市场与纯代码：{ market: 'SH', num: '600000' } */
export function splitCode(code: string): { market: string; num: string } {
  const m = code.match(/^(sh|sz|bj)?(\d{6})$/i)
  if (!m) return { market: '', num: code }
  return { market: (m[1] ?? '').toUpperCase(), num: m[2] }
}

/** 本地时区今天的 YYYY-MM-DD */
export function todayStr(): string {
  const d = new Date()
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

/** 本地时区 2019-01-01（历史数据起点约定） */
export const HISTORY_START = '2019-01-01'

/** ISO 时间 → "YYYY-MM-DD HH:mm:ss"（年月日时分秒） */
export function fmtDateTime(iso?: string): string {
  if (!iso) return '-'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

/** ISO 时间 → "MM-DD HH:mm:ss"（紧凑，用于表格起止列） */
export function fmtDateTimeShort(iso?: string): string {
  const s = fmtDateTime(iso)
  return s === '-' ? s : s.slice(5)
}

/** 任务/进度状态 → 徽标文案 */
export function statusText(status: string): string {
  switch (status) {
    case 'success':
      return '成功'
    case 'failed':
      return '失败'
    case 'running':
      return '进行中'
    default:
      return '待执行'
  }
}

/** 任务/进度状态 → 徽标色系 */
export function statusTone(status: string): 'ok' | 'err' | 'run' | 'idle' {
  switch (status) {
    case 'success':
      return 'ok'
    case 'failed':
      return 'err'
    case 'running':
      return 'run'
    default:
      return 'idle'
  }
}
