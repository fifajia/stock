import { useState } from 'react'
import { RefreshCcw, CheckCircle2, AlertTriangle } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import type { WatchlistItem, ResyncResult } from '@/types/api'
import { splitCode, HISTORY_START, todayStr } from '@/lib/format'

/** 重新同步数据弹窗：标的固定（当前行股票），日期区间可重选。
 *  逻辑：以 (股票代码, 日期) 为主键，区间内原有数据先删后写（对齐行情源最新），
 *  区间外数据保留。安全：后端先拉取成功再单事务执行，失败回滚不产生数据空洞。 */
export default function ResyncDialog({
  item,
  onClose,
  onChanged,
}: {
  item: WatchlistItem | null
  onClose: () => void
  onChanged: () => void
}) {
  const [startDate, setStartDate] = useState(HISTORY_START)
  const [endDate, setEndDate] = useState(todayStr())
  const [running, setRunning] = useState(false)
  const [done, setDone] = useState<ResyncResult | null>(null)
  const [err, setErr] = useState('')

  if (!item) return null
  const target = item
  const { num, market } = splitCode(target.code)

  function reset() {
    setStartDate(HISTORY_START)
    setEndDate(todayStr())
    setDone(null)
    setErr('')
  }

  function close() {
    if (running) return
    reset()
    onClose()
  }

  async function doResync() {
    if (!startDate || !endDate || startDate > endDate) {
      setErr('日期区间无效：开始日期不能晚于结束日期')
      return
    }
    setRunning(true)
    setErr('')
    try {
      const r = await http.post<ResyncResult>('/watchlist/resync', {
        code: target.code,
        start_date: startDate,
        end_date: endDate,
      })
      setDone(r)
      onChanged()
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setRunning(false)
    }
  }

  return (
    <Modal open title={`重新同步 · ${item.name || item.code}`} onClose={close} width={560}>
      {done ? (
        /* 完成面板 */
        <div className="py-2 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-500">
            <CheckCircle2 className="h-6 w-6" />
          </div>
          <div className="mt-3 text-sm font-medium text-slate-800">
            {item.name || item.code} 区间重同步完成
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {done.start} ~ {done.end} 区间：写入 {done.rows} 根 K 线
            {done.first_kline_date && done.last_kline_date
              ? `（当前覆盖 ${done.first_kline_date} ~ ${done.last_kline_date}）`
              : ''}
          </p>
          <div className="mt-5 flex justify-center gap-2">
            <Button variant="outline" onClick={() => { reset(); onChanged() }}>
              继续重同步
            </Button>
            <Button onClick={close}>完成</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {/* 固定标的 */}
          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
            <label className="mb-1.5 block text-xs font-medium text-slate-500">
              标的（固定，不可修改）
            </label>
            <div className="flex items-center gap-3">
              <span className="font-mono text-sm font-medium text-slate-800">{num}</span>
              <Badge tone={market === 'SH' ? 'info' : market === 'SZ' ? 'ok' : 'idle'}>
                {market || '—'}
              </Badge>
              <span className="flex-1 text-sm text-slate-700">{item.name || '-'}</span>
              {item.first_kline_date && (
                <span className="text-xs tabular-nums text-slate-400">
                  当前已采 {item.first_kline_date} ~ {item.last_kline_date}
                </span>
              )}
            </div>
          </div>

          {/* 日期区间 */}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-500">
              重同步日期区间（可修改）
            </label>
            <div className="flex items-center gap-2">
              <input
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
              />
              <span className="text-slate-400">至</span>
              <input
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
              />
            </div>
          </div>

          {/* 逻辑说明 */}
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs leading-relaxed text-amber-700">
            <div className="font-medium">同步逻辑说明</div>
            以「股票代码 + 日期」为主键：所选区间内<b>原有数据整段删除后按行情源最新值重写</b>；
            区间外（更早 / 更晚）的已采集数据不受影响。
            <br />
            示例：已同步 2019-01 ~ 2020-12，重同步选择 2020-01 ~ 2021-12 →
            2020 全年重写为最新值，2021 年数据追加。
            <br />
            安全：先拉取成功再单事务执行，任一步失败自动回滚，不会出现数据空洞。
          </div>

          {err && (
            <p className="text-xs text-rose-500">
              <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
              {err}
            </p>
          )}

          <div className="flex justify-end">
            <Button loading={running} onClick={() => void doResync()}>
              <RefreshCcw className="h-4 w-4" /> 确认重同步
            </Button>
          </div>
        </div>
      )}
    </Modal>
  )
}
