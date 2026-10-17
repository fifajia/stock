import { useState } from 'react'
import { RefreshCw, CheckCircle2, AlertTriangle, Loader2 } from 'lucide-react'
import { http } from '@/api/client'
import { Button } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import type { SyncLatestResult } from '@/types/api'
import { splitCode } from '@/lib/format'

/** 「更新数据」弹窗：选中标的增量同步，起点 = 每只股票各自的最近更新日期。
 *  流程: 说明确认 → 运行中（单次请求）→ 结果（成功/失败明细）。
 *  数据幂等: 按 (code, trade_date) 主键 upsert，重复执行安全；单只失败不影响其余。 */
export default function SyncLatestDialog({
  open,
  count,
  codes,
  onClose,
  onChanged,
}: {
  open: boolean
  /** 参与同步的股票池标的数（传当前列表长度，0 时禁止开始） */
  count: number
  codes: string[]
  onClose: () => void
  /** 同步完成后通知父组件刷新列表 */
  onChanged: () => void
}) {
  const [phase, setPhase] = useState<'confirm' | 'running' | 'done'>('confirm')
  const [result, setResult] = useState<SyncLatestResult | null>(null)
  const [err, setErr] = useState('')

  if (!open) return null

  function reset() {
    setPhase('confirm')
    setResult(null)
    setErr('')
  }

  function close() {
    if (phase === 'running') return
    reset()
    onClose()
  }

  async function run() {
    setPhase('running')
    setErr('')
    try {
      const r = await http.post<SyncLatestResult>('/watchlist/sync-latest', { codes })
      setResult(r)
      setPhase('done')
      onChanged()
    } catch (e) {
      setErr((e as Error).message)
      setPhase('done')
    }
  }

  /* ---------- 确认说明 ---------- */
  if (phase === 'confirm') {
    return (
      <Modal open title="更新数据" onClose={close} width={600}>
        <div className="space-y-3 text-sm">
          <div className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/70 px-3.5 py-2.5">
            <span className="text-slate-500">参与更新的标的</span>
            <span className="font-semibold tabular-nums text-slate-800">{count} 只</span>
          </div>
          <div className="rounded-lg border border-indigo-100 bg-indigo-50/60 p-3.5 text-xs leading-relaxed text-indigo-900">
            <div className="mb-1 font-semibold">同步方式</div>
            系统逐股读取选中股票<b>最近更新的日期</b>（已采集到的最新日线日期），以该日期为
            起点同步到<b>当前最新</b>：起点当日 K 线一并刷新（对齐行情源收盘值），
            并补齐缺失的最新交易日。从未采集过的股票从 2019-01-01 全量同步。
          </div>
          <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3.5 text-xs leading-relaxed text-amber-800">
            <div className="mb-1 font-semibold">安全说明</div>
            幂等写入（代码 + 日期主键覆盖），重复执行不会产生重复数据；
            单只失败不影响其余标的，失败明细在结果中展示。耗时取决于标的数量与行情源响应。
          </div>
          {err && (
            <p className="text-xs text-rose-500">
              <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
              {err}
            </p>
          )}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={close}>
              取消
            </Button>
            <Button disabled={count === 0} onClick={() => void run()}>
              <RefreshCw className="h-4 w-4" /> 开始更新
            </Button>
          </div>
        </div>
      </Modal>
    )
  }

  /* ---------- 运行中 ---------- */
  if (phase === 'running') {
    return (
      <Modal open title="正在更新数据" onClose={close} width={520}>
        <div className="py-10 text-center">
          <Loader2 className="mx-auto h-8 w-8 animate-spin text-indigo-500" />
          <div className="mt-3 text-sm font-medium text-slate-700">
            正在按选中股票的最近更新日更新到今天…
          </div>
          <p className="mt-1 text-xs text-slate-400">共 {count} 只标的，完成后自动刷新列表</p>
        </div>
      </Modal>
    )
  }

  /* ---------- 结果 ---------- */
  const rowsTotal = (result?.items ?? []).reduce((a, it) => a + (it.rows ?? 0), 0)
  const failedItems = (result?.items ?? []).filter((it) => it.error)
  const hasFail = err || (result && result.failed > 0)

  return (
    <Modal open title="更新数据 · 结果" onClose={close} width={600}>
      {err || !result ? (
        <div className="py-4 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-rose-50 text-rose-500">
            <AlertTriangle className="h-6 w-6" />
          </div>
          <div className="mt-3 text-sm font-medium text-slate-800">同步请求失败</div>
          <p className="mt-1 text-xs text-slate-500">{err || '后端未返回结果'}</p>
          <div className="mt-5 flex justify-center gap-2">
            <Button variant="outline" onClick={() => void run()}>
              重试
            </Button>
            <Button onClick={close}>关闭</Button>
          </div>
        </div>
      ) : (
        <div className="py-1">
          <div className="text-center">
            <div
              className={`mx-auto flex h-12 w-12 items-center justify-center rounded-full ${
                hasFail ? 'bg-amber-50 text-amber-500' : 'bg-emerald-50 text-emerald-500'
              }`}
            >
              {hasFail ? <AlertTriangle className="h-6 w-6" /> : <CheckCircle2 className="h-6 w-6" />}
            </div>
            <div className="mt-3 text-sm font-medium text-slate-800">
              数据更新完成：共 {result.total} 只 · 成功 {result.success}
              {result.failed > 0 && <span className="text-rose-500"> · 失败 {result.failed}</span>}
            </div>
            <p className="mt-1 text-xs text-slate-500">
              合计写入 {rowsTotal} 根 K 线，各股数据已更新至 {result.end}（以各自最近更新日为起点）
            </p>
          </div>

          {failedItems.length > 0 && (
            <div className="mt-4">
              <div className="mb-1.5 text-xs font-medium text-rose-500">失败明细</div>
              <div className="max-h-44 space-y-1 overflow-y-auto rounded-lg border border-rose-100 bg-rose-50/50 p-2.5">
                {failedItems.map((it) => {
                  const { num } = splitCode(it.code)
                  return (
                    <div key={it.code} className="flex items-baseline gap-2 text-xs">
                      <span className="font-mono font-medium text-slate-700">{num}</span>
                      <span className="shrink-0 text-slate-500">{it.name || it.code}</span>
                      <span className="truncate text-rose-500" title={it.error}>
                        {it.error}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          <div className="mt-5 flex justify-center gap-2">
            {result.failed > 0 && (
              <Button variant="outline" onClick={() => void run()}>
                <RefreshCw className="h-4 w-4" /> 再次同步
              </Button>
            )}
            <Button onClick={close}>完成</Button>
          </div>
        </div>
      )}
    </Modal>
  )
}
