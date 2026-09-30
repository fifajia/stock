import { useCallback, useEffect, useMemo, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { http } from '@/api/client'
import { Card, Badge, Button, thCls, tdCls } from '@/components/ui/primitives'
import type { ProgressItem, TaskItem, CollectTriggerResult } from '@/types/api'
import {
  splitCode,
  fmtDateTime,
  fmtDateTimeShort,
  statusText,
  statusTone,
} from '@/lib/format'

/** 数据采集：历史 K 线拉取（断点续传 / 幂等）与任务进度。
 *  按需加载：进页拉一次 + 手动刷新 + 触发操作后刷新；
 *  仅当存在「运行中任务」（如定时采集）时自动轮询，平时零轮询。 */
export default function Collect() {
  const [busy, setBusy] = useState<string | null>(null)
  const [actionMsg, setActionMsg] = useState('')
  const [progress, setProgress] = useState<ProgressItem[] | null>(null)
  const [tasks, setTasks] = useState<TaskItem[] | null>(null)
  const [loading, setLoading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [p, t] = await Promise.all([
        http.get<ProgressItem[]>('/collect/progress'),
        http.get<TaskItem[]>('/collect/tasks?limit=20'),
      ])
      setProgress(p)
      setTasks(t)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  // 存在运行中任务时，4 秒自动刷新直到全部结束
  const hasRunning = useMemo(
    () => (tasks ?? []).some((t) => t.status === 'running'),
    [tasks],
  )
  useEffect(() => {
    if (!hasRunning) return
    const timer = setInterval(() => void load(), 4000)
    return () => clearInterval(timer)
  }, [hasRunning, load])

  async function trigger(kind: 'incremental' | 'force' | 'basic') {
    if (kind === 'force' && !window.confirm('强制全量将重新拉取全部历史数据（覆盖断点续传锚点），确认执行？')) {
      return
    }
    setBusy(kind)
    setActionMsg('')
    try {
      let msg = ''
      if (kind === 'incremental') {
        const r = await http.post<CollectTriggerResult>('/collect/kline', {})
        msg = `已触发增量采集：任务 ${r.task_id}，${r.success}/${r.total} 只成功`
      } else if (kind === 'force') {
        const r = await http.post<CollectTriggerResult>('/collect/kline', { force: true })
        msg = `已触发全量重拉：任务 ${r.task_id}，${r.success}/${r.total} 只成功`
      } else {
        const r = await http.post<CollectTriggerResult>('/collect/basic', {})
        msg = `已触发基础信息同步：任务 ${r.task_id}，${r.success}/${r.total} 只成功`
      }
      setActionMsg(msg)
    } catch (e) {
      setActionMsg(`操作失败：${(e as Error).message}`)
    } finally {
      setBusy(null)
      void load()
    }
  }

  return (
    <div className="space-y-4">
      {/* 操作区 */}
      <Card
        title="触发采集"
        extra={
          <Button variant="outline" onClick={() => void load()} disabled={loading} title="刷新">
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} /> 刷新
          </Button>
        }
      >
        <div className="flex flex-wrap items-center gap-3">
          <Button loading={busy === 'incremental'} onClick={() => void trigger('incremental')}>
            采集全部（增量）
          </Button>
          <Button variant="danger" loading={busy === 'force'} onClick={() => void trigger('force')}>
            强制全量重拉
          </Button>
          <Button variant="outline" loading={busy === 'basic'} onClick={() => void trigger('basic')}>
            同步基础信息
          </Button>
          {actionMsg && <span className="text-sm text-slate-500">{actionMsg}</span>}
        </div>
        <p className="mt-3 text-xs leading-relaxed text-slate-400">
          增量采集基于断点续传（collect_progress 记录的最后交易日），只拉新增数据；同一数据重复写入幂等，不会产生重复行。
          默认采集 watchlist 内全部标的，交易日 18:00 定时自动增量。
        </p>
      </Card>

      {/* 采集进度表 */}
      <Card title="采集进度（断点）">
        {!progress ? (
          <div className="py-10 text-center text-sm text-slate-400">加载中...</div>
        ) : progress.length === 0 ? (
          <div className="py-10 text-center text-sm text-slate-400">
            watchlist 为空或尚未采集。请先到「股票池」添加股票，或点击上方按钮采集。
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr className="border-b border-slate-100">
                  <th className={thCls}>股票</th>
                  <th className={thCls}>K线区间</th>
                  <th className={thCls}>状态</th>
                  <th className={thCls}>基础资料</th>
                  <th className={`${thCls} text-right`}>重试</th>
                  <th className={`${thCls} text-right`}>最近更新</th>
                </tr>
              </thead>
              <tbody>
                {progress.map((p) => {
                  const { market, num } = splitCode(p.code)
                  return (
                    <tr key={p.code} className="border-b border-slate-50 last:border-0 hover:bg-slate-50/60">
                      <td className={tdCls}>
                        <Badge tone={market === 'SH' ? 'info' : 'idle'}>{market || '—'}</Badge>
                        <span className="ml-2 font-mono tabular-nums text-slate-500">{num}</span>
                        <span className="ml-2 font-medium text-slate-800">{p.name ?? p.code}</span>
                      </td>
                      <td className={`${tdCls} tabular-nums text-slate-500`}>
                        {p.first_kline_date} ~ {p.last_kline_date}
                      </td>
                      <td className={tdCls}>
                        <Badge tone={statusTone(p.status)}>{statusText(p.status)}</Badge>
                      </td>
                      <td className={tdCls}>
                        <Badge tone={p.basic_synced === 1 ? 'ok' : 'idle'}>
                          {p.basic_synced === 1 ? '已同步' : '未同步'}
                        </Badge>
                      </td>
                      <td className={`${tdCls} text-right tabular-nums`}>{p.retry_count}</td>
                      <td className={`${tdCls} text-right tabular-nums text-slate-400`}>
                        {fmtDateTime(p.updated_at)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* 任务历史 */}
      <Card title="任务历史">
        {!tasks ? (
          <div className="py-6 text-center text-sm text-slate-400">加载中...</div>
        ) : tasks.length === 0 ? (
          <div className="py-6 text-center text-sm text-slate-400">暂无任务记录</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr className="border-b border-slate-100">
                  <th className={thCls}>任务 ID</th>
                  <th className={thCls}>类型</th>
                  <th className={thCls}>状态</th>
                  <th className={`${thCls} text-right`}>进度</th>
                  <th className={thCls}>触发方式</th>
                  <th className={thCls}>开始 / 结束</th>
                  <th className={thCls}>结果</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((t) => (
                  <tr key={t.task_id} className="border-b border-slate-50 last:border-0 hover:bg-slate-50/60">
                    <td className={`${tdCls} max-w-[190px] truncate font-mono text-xs`}>{t.task_id}</td>
                    <td className={tdCls}>
                      <span className="text-xs text-slate-500">{t.task_type}</span>
                    </td>
                    <td className={tdCls}>
                      <Badge tone={statusTone(t.status)}>{statusText(t.status)}</Badge>
                    </td>
                    <td className={`${tdCls} text-right tabular-nums`}>
                      {t.processed}/{t.total}
                    </td>
                    <td className={tdCls}>
                      <span className="text-xs text-slate-500">{t.trigger_by ?? '-'}</span>
                    </td>
                    <td className={`${tdCls} tabular-nums text-xs text-slate-400`}>
                      {fmtDateTimeShort(t.started_at)} ~ {fmtDateTimeShort(t.finished_at)}
                    </td>
                    <td className={`${tdCls} max-w-[220px] truncate text-xs text-slate-500`}>
                      {t.message || '-'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
