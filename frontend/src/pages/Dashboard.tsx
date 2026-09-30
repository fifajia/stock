import { useCallback, useEffect, useMemo, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { http } from '@/api/client'
import { Card, Badge, StatCard, Button, thCls, tdCls } from '@/components/ui/primitives'
import { useAppStore } from '@/stores/appStore'
import type { ProgressItem, TaskItem } from '@/types/api'
import { splitCode, fmtDateTime, statusText, statusTone } from '@/lib/format'

/** 行情概览：自选股池、数据覆盖与最近任务（按需加载 + 手动刷新，不常驻轮询） */
export default function Dashboard() {
  const setActivePage = useAppStore((s) => s.setActivePage)

  const [progress, setProgress] = useState<ProgressItem[] | null>(null)
  const [tasks, setTasks] = useState<TaskItem[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [p, t] = await Promise.all([
        http.get<ProgressItem[]>('/collect/progress'),
        http.get<TaskItem[]>('/collect/tasks?limit=5'),
      ])
      setProgress(p)
      setTasks(t)
      setErr('')
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const stat = useMemo(() => {
    const list = progress ?? []
    const latest = list
      .map((p) => p.last_kline_date)
      .filter(Boolean)
      .sort()
      .at(-1)
    return {
      total: list.length,
      ok: list.filter((p) => p.status === 'success').length,
      basic: list.filter((p) => p.basic_synced === 1).length,
      latest: latest ?? '-',
    }
  }, [progress])

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button variant="outline" onClick={() => void load()} disabled={loading} title="刷新">
          <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} /> 刷新
        </Button>
      </div>

      {err && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-5 py-3 text-sm text-rose-600">
          无法连接后端（{err}），请确认服务已启动后点「刷新」重试。
        </div>
      )}

      {/* 统计卡片 */}
      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        <StatCard label="关注标的" value={stat.total} hint="watchlist 股票池" />
        <StatCard
          label="采集正常"
          value={stat.ok}
          hint={`${stat.total ? Math.round((stat.ok / stat.total) * 100) : 0}% 标的成功`}
          accent="text-emerald-600"
        />
        <StatCard
          label="基础资料已同步"
          value={stat.basic}
          hint="名称 / 市场 / 股本"
          accent="text-indigo-600"
        />
        <StatCard label="最新交易日" value={stat.latest} hint="全池数据最新覆盖" />
      </div>

      {/* 自选股采集状态表 */}
      <Card
        title="自选股 · 采集状态"
        extra={
          <button
            type="button"
            onClick={() => setActivePage('collect')}
            className="text-xs font-medium text-indigo-600 hover:text-indigo-500"
          >
            前往数据采集 →
          </button>
        }
      >
        {!progress ? (
          <div className="py-10 text-center text-sm text-slate-400">加载中...</div>
        ) : progress.length === 0 ? (
          <div className="py-10 text-center text-sm text-slate-400">
            暂无采集数据。请到「数据采集」页启动首次全量采集。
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

      {/* 最近任务 */}
      <Card title="最近采集任务">
        {!tasks ? (
          <div className="py-6 text-center text-sm text-slate-400">加载中...</div>
        ) : tasks.length === 0 ? (
          <div className="py-6 text-center text-sm text-slate-400">暂无任务记录</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead>
                <tr className="border-b border-slate-100">
                  <th className={thCls}>任务</th>
                  <th className={thCls}>类型</th>
                  <th className={thCls}>状态</th>
                  <th className={`${thCls} text-right`}>进度</th>
                  <th className={`${thCls} text-right`}>耗时</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((t) => (
                  <tr key={t.task_id} className="border-b border-slate-50 last:border-0 hover:bg-slate-50/60">
                    <td className={`${tdCls} max-w-[200px] truncate font-mono text-xs`}>{t.task_id}</td>
                    <td className={tdCls}>
                      <span className="text-xs text-slate-500">{t.task_type}</span>
                    </td>
                    <td className={tdCls}>
                      <Badge tone={statusTone(t.status)}>{statusText(t.status)}</Badge>
                    </td>
                    <td className={`${tdCls} text-right tabular-nums`}>
                      {t.processed}/{t.total}
                    </td>
                    <td className={`${tdCls} text-right tabular-nums text-slate-400`}>
                      {t.started_at && t.finished_at
                        ? `${Math.max(0, Math.round((new Date(t.finished_at).getTime() - new Date(t.started_at).getTime()) / 1000))}s`
                        : '-'}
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
