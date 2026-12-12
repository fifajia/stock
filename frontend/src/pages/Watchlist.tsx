import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus, Search, CheckCircle2, AlertTriangle, Download, X, Trash2 } from 'lucide-react'
import { http } from '@/api/client'
import { Card, Badge, Button, thCls, tdCls } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import SyncLatestDialog from '@/pages/SyncLatestDialog'
import { useAppStore } from '@/stores/appStore'
import { useAuthStore } from '@/stores/authStore'
import type {
  WatchlistItem,
  WatchlistSearchResult,
  WatchlistAddResult,
  StockCandidate,
  StrategyItem,
} from '@/types/api'
import { splitCode, HISTORY_START, todayStr } from '@/lib/format'

/** 股票管理：标的列表 + 新增（实时查询 → 选股 → 设置采集区间 → 入池并同步历史）
 *  数据按需加载：进入页面拉一次 + 新增或更新完成后自动刷新，不常驻轮询。
 *  列表按股票代码升序（后端排序）；顶部搜索框支持代码/中文名称过滤。 */
export default function Watchlist() {
  const canOperate = useAuthStore((state) => state.user?.role === 'operator')
  const setActivePage = useAppStore((s) => s.setActivePage)
  const setStock = useAppStore((s) => s.setStock)
  const setPeriod = useAppStore((s) => s.setPeriod)
  const [list, setList] = useState<WatchlistItem[] | null>(null)
  const [thresholds, setThresholds] = useState<{ label: string; value: number }[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(false)
  const [syncOpen, setSyncOpen] = useState(false)
  const [q, setQ] = useState('')
  const [selectedCodes, setSelectedCodes] = useState<string[]>([])
  const [deleteTargets, setDeleteTargets] = useState<WatchlistItem[]>([])
  const [deleting, setDeleting] = useState(false)
  const [deleteErr, setDeleteErr] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [stocks, strategies] = await Promise.all([
        http.get<WatchlistItem[]>('/watchlist'),
        http.get<StrategyItem[]>('/strategies'),
      ])
      setList(stocks)
      const params = strategies.find((strategy) => strategy.strategy_key === 'extreme_value')?.params
      setThresholds([
        { label: '警戒跌幅', value: params?.warning_drop_percent?.value },
        { label: '周期重置跌幅', value: params?.cycle_reset_drop_percent?.value },
      ].filter((item): item is { label: string; value: number } =>
        typeof item.value === 'number' && item.value >= 0 && item.value <= 100))
      setSelectedCodes([])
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

  function openAnalysis(code: string) {
    setStock(code)
    setPeriod('daily')
    setActivePage('analysis')
  }

  /** 搜索过滤：按代码（6位数字 / 完整前缀代码）或股票中文名称，不区分大小写 */
  const filtered = useMemo(() => {
    if (!list) return []
    const k = q.trim().toLowerCase()
    if (!k) return list
    return list.filter((w) => {
      const { num } = splitCode(w.code)
      return w.code.toLowerCase().includes(k) || num.includes(k) || (w.name ?? '').toLowerCase().includes(k)
    })
  }, [list, q])

  const allSelected = filtered.length > 0 && filtered.every((item) => selectedCodes.includes(item.code))
  const someSelected = filtered.some((item) => selectedCodes.includes(item.code))

  function toggleAllSelected() {
    const visibleCodes = filtered.map((item) => item.code)
    setSelectedCodes((current) => allSelected
      ? current.filter((code) => !visibleCodes.includes(code))
      : [...new Set([...current, ...visibleCodes])])
  }

  function toggleSelected(code: string) {
    setSelectedCodes((current) => current.includes(code) ? current.filter((item) => item !== code) : [...current, code])
  }

  function closeDelete() {
    if (deleting) return
    setDeleteTargets([])
    setDeleteErr('')
  }

  async function removeStocks() {
    if (deleteTargets.length === 0 || deleting || !canOperate) return
    setDeleting(true)
    setDeleteErr('')
    try {
      await http.delete('/watchlist', { codes: deleteTargets.map((item) => item.code) })
      void useAppStore.getState().refreshReminderCount()
      setDeleteTargets([])
      await load()
    } catch (e) {
      setDeleteErr((e as Error).message)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <div className="space-y-4">
      <Card
        title="股票管理 · 标的列表"
        extra={
          <div className="flex items-center gap-2">
            <Button
              variant="accent"
              onClick={() => setSyncOpen(true)}
              disabled={!canOperate || loading || selectedCodes.length === 0}
              title="仅更新选中的股票到最新数据"
            >
              <Download className="h-4 w-4" /> 更新数据（{selectedCodes.length}）
            </Button>
            <Button
              variant="danger"
              disabled={!canOperate || loading || deleting || selectedCodes.length === 0}
              onClick={() => { setDeleteErr(''); setDeleteTargets((list ?? []).filter((item) => selectedCodes.includes(item.code))) }}
              title="永久删除选中的股票及全部关联数据"
            >
              <Trash2 className="h-4 w-4" /> 删除（{selectedCodes.length}）
            </Button>
            <Button disabled={!canOperate} onClick={() => setOpen(true)}>
              <Plus className="h-4 w-4" /> 新增
            </Button>
          </div>
        }
      >
        {err && (
          <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-600">
            操作失败：{err}
          </div>
        )}
        {!list ? (
          <div className="py-12 text-center text-sm text-slate-400">加载中...</div>
        ) : list.length === 0 ? (
          <div className="py-12 text-center text-sm text-slate-400">
            股票管理为空。点击右上角「新增」添加第一只股票。
          </div>
        ) : (
          <>
            {/* 搜索工具栏 */}
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <div className="relative w-full sm:w-72">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="搜索股票代码 / 中文名称，如 600519 或 贵州茅台"
                  className="w-full rounded-lg border border-slate-300 bg-white py-2 pl-9 pr-8 text-sm outline-none placeholder:text-slate-400 focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
                />
                {q && (
                  <button
                    type="button"
                    onClick={() => setQ('')}
                    aria-label="清空搜索"
                    className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>
              <span className="ml-auto text-xs tabular-nums text-slate-400">
                显示 {filtered.length} / {list.length} 只
              </span>
            </div>

            {filtered.length === 0 ? (
              <div className="py-10 text-center text-sm text-slate-400">
                无匹配「{q.trim()}」的标的，请调整关键词
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse">
                  <thead>
                    <tr className="border-b border-slate-100">
                      <th className={thCls}>
                        <label className="inline-flex items-center gap-2">
                          <input
                            type="checkbox"
                            aria-label="全选当前列表"
                            title="全选或取消选择当前搜索结果"
                            disabled={!canOperate}
                            checked={allSelected}
                            ref={(element) => { if (element) element.indeterminate = someSelected && !allSelected }}
                            onChange={toggleAllSelected}
                            className="h-4 w-4 accent-indigo-600"
                          />
                          全选
                        </label>
                        <span className="ml-3">股票</span>
                      </th>
                      <th className={thCls}>回撤幅度</th>
                      <th className={thCls}>收益对比</th>
                      <th className={thCls}>状态</th>
                      <th className={thCls}>数据日期</th>
                      <th className={`${thCls} text-right`}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((w) => {
                      const { num } = splitCode(w.code)
                      const drawdown = w.drawdown_percent
                      const atHigh = w.last_close != null && w.latest_high_price != null
                        && w.last_close >= w.latest_high_price
                      const drawdownWidth = Math.min(100, Math.max(0, drawdown ?? 0))
                      const drawdownColor = drawdownWidth < 25 ? 'bg-green-200'
                        : drawdownWidth < 50 ? 'bg-green-300'
                        : drawdownWidth < 75 ? 'bg-green-400' : 'bg-green-500'
                      return (
                        <tr
                          key={w.code}
                          className="border-b border-slate-50 last:border-0 hover:bg-slate-50/60"
                        >
                          <td className={tdCls}>
                            <input type="checkbox" disabled={!canOperate} checked={selectedCodes.includes(w.code)} onChange={() => toggleSelected(w.code)} className="mr-2 h-4 w-4 accent-indigo-600" />
                            <Badge tone={w.market === 'SH' ? 'info' : w.market === 'SZ' ? 'ok' : 'idle'}>
                              {w.market || '—'}
                            </Badge>
                            <span className="ml-2 font-mono tabular-nums text-slate-500">{num}</span>
                            <span className="font-medium text-slate-800">{w.name || '-'}</span>
                            {w.remark && w.remark !== (w.name ?? '') && (
                              <span className="ml-2 text-xs text-slate-400">{w.remark}</span>
                            )}
                          </td>
                          <td className={`${tdCls} whitespace-nowrap tabular-nums`} title="区间回撤＝（累计最高价－最新收盘）÷（累计最高价－起点低价）；后附价格为真实前复权最新收盘/周期最高价">
                            {w.drawdown_percent != null && w.last_close != null && w.latest_high_price != null ? (
                              <span className={`relative inline-flex h-8 w-[200px] items-center overflow-hidden rounded-md ${atHigh ? 'bg-red-200 text-red-800' : 'bg-slate-100 text-green-950'}`}>
                                {!atHigh && (
                                  <>
                                    <span aria-hidden="true" className={`absolute inset-y-0 left-0 ${drawdownColor}`} style={{ width: `${drawdownWidth}%` }} />
                                    {thresholds.map((threshold) => (
                                      <span key={threshold.label} title={`${threshold.label} ${threshold.value}%`} aria-label={`${threshold.label} ${threshold.value}%`} className="absolute inset-y-0 border-l border-dashed border-slate-600/70" style={{ left: `${threshold.value}%` }} />
                                    ))}
                                  </>
                                )}
                                <span className="relative w-16 shrink-0 pl-2 font-medium">{atHigh ? '--' : `${w.drawdown_percent.toFixed(2)}%`}</span>
                                <span className="relative pr-2 text-xs">
                                  {w.display_last_close?.toFixed(2) ?? '—'}/{w.display_high_price?.toFixed(2) ?? '—'}
                                </span>
                              </span>
                            ) : <span className="inline-flex h-8 w-[200px] items-center rounded-md bg-slate-100 px-2 text-slate-400">—</span>}
                          </td>
                          <td className={`${tdCls} whitespace-nowrap tabular-nums`}>
                            <div>策略 {w.strategy_return_percent == null ? '—' : `${w.strategy_return_percent.toFixed(2)}%`}</div>
                            <div className="text-slate-500">持有 {w.hold_return_percent == null ? '—' : `${w.hold_return_percent.toFixed(2)}%`}</div>
                          </td>
                          <td className={tdCls}>
                            {w.has_pending_reminder ? (
                              <button type="button" className="rounded text-amber-700 underline underline-offset-2 hover:text-amber-900" onClick={() => {
                                useAppStore.getState().setReminderStock(w.code)
                                setActivePage('reminders')
                              }}>提醒</button>
                            ) : <span className="text-slate-400">正常</span>}
                          </td>
                          <td className={`${tdCls} tabular-nums text-slate-500`}>
                            {w.last_kline_date || '未采集'}
                          </td>

                          <td className={`${tdCls} text-right`}>
                            <div className="flex justify-end gap-2">
                              <Button
                                variant="outline"
                                onClick={() => openAnalysis(w.code)}
                                title="查看该股票的日 K 线分析"
                              >
                                详情
                              </Button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </Card>

      <Modal open={deleteTargets.length > 0} title="删除股票" onClose={closeDelete} width={460}>
        <div className="space-y-4">
          <p className="text-sm text-slate-700">
            确定永久删除所选的 {deleteTargets.length} 只股票吗？
          </p>
          <ul className="max-h-40 space-y-1 overflow-y-auto text-sm text-slate-600">
            {deleteTargets.map((item) => <li key={item.code}>{item.name || item.code}（{item.code}）</li>)}
          </ul>
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm leading-relaxed text-rose-600">
            <AlertTriangle className="mr-1.5 inline h-4 w-4" />
            将清除所选标的的全部 K 线、策略结果、极值记录、采集进度和基础信息，此操作不可撤销。
          </div>
          {deleteErr && <p role="alert" className="text-sm text-rose-600">删除失败：{deleteErr}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="outline" disabled={deleting} onClick={closeDelete}>取消</Button>
            <Button variant="danger" loading={deleting} disabled={!canOperate} onClick={() => void removeStocks()}>
              {deleting ? '删除中...' : '确认删除'}
            </Button>
          </div>
        </div>
      </Modal>
      <AddDialog open={open} onClose={() => setOpen(false)} onChanged={() => void load()} />
      <SyncLatestDialog
        open={syncOpen}
        codes={selectedCodes}
        onClose={() => setSyncOpen(false)}
        onChanged={() => void load()}
      />
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* 新增股票弹窗：查询 → 选股 → 采集区间 → 确认（先入池再同步历史）       */
/* ------------------------------------------------------------------ */
function AddDialog({
  open,
  onClose,
  onChanged,
}: {
  open: boolean
  onClose: () => void
  /** 数据发生变更（新增成功）后通知父组件刷新列表 */
  onChanged: () => void
}) {
  const [input, setInput] = useState('')
  const [searching, setSearching] = useState(false)
  const [searchErr, setSearchErr] = useState('')
  const [candidates, setCandidates] = useState<StockCandidate[]>([])
  const [selected, setSelected] = useState<StockCandidate | null>(null)
  const [startDate, setStartDate] = useState(HISTORY_START)
  const [endDate, setEndDate] = useState(todayStr())
  const [adding, setAdding] = useState(false)
  const [calculating, setCalculating] = useState(false)
  const [strategyError, setStrategyError] = useState('')
  const [done, setDone] = useState<WatchlistAddResult | null>(null)

  function reset() {
    setInput('')
    setSearchErr('')
    setCandidates([])
    setSelected(null)
    setDone(null)
    setStrategyError('')
  }

  async function doSearch() {
    if (adding || searching) return
    const code = input.trim()
    if (!/^\d{6}$/.test(code)) {
      setSearchErr('请输入 6 位数字股票/指数代码')
      return
    }
    setSearching(true)
    setSearchErr('')
    setCandidates([])
    setSelected(null)
    setDone(null)
    try {
      const r = await http.get<WatchlistSearchResult>(`/watchlist/search?code=${code}`)
      setCandidates(r.candidates)
      if (r.candidates.length === 1) setSelected(r.candidates[0])
    } catch (e) {
      setSearchErr((e as Error).message)
    } finally {
      setSearching(false)
    }
  }

  async function doAdd() {
    if (!selected || adding) return
    setAdding(true)
    setDone(null)
    setStrategyError('')
    try {
      const r = await http.post<WatchlistAddResult>('/watchlist', {
        code: selected.code,
        start_date: startDate,
        end_date: endDate,
      })
      if (r.status === 'success') {
        setCalculating(true)
        try {
          await http.post(`/strategies/extreme_value/calculate/${r.code}`)
          void useAppStore.getState().refreshReminderCount()
        } catch (e) {
          setStrategyError((e as Error).message)
        } finally {
          setCalculating(false)
        }
      }
      setDone(r)
    } catch (e) {
      setDone({
        code: selected.code,
        already: false,
        status: 'failed',
        error: (e as Error).message,
      })
    } finally {
      setAdding(false)
      onChanged()
    }
  }

  function close() {
    if (adding) return
    reset()
    onClose()
  }

  const disabledAdd = !selected || adding

  return (
    <Modal open={open} title="新增股票" onClose={close} width={560}>
      {done ? (
        <DonePane r={done} strategyError={strategyError} onAgain={reset} onClose={close} />
      ) : (
        <div className="space-y-4">
          {/* ① 输入并查询 */}
          <div>
            <label className="mb-1.5 block text-xs font-medium text-slate-500">
              1. 输入股票代码并实时查询
            </label>
            <div className="flex gap-2">
              <input
                value={input}
                disabled={adding}
                onChange={(e) => setInput(e.target.value.replace(/\D/g, '').slice(0, 6))}
                onKeyDown={(e) => e.key === 'Enter' && void doSearch()}
                placeholder="例如 600519 / 601318 / 000001"
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
              />
              <Button loading={searching} disabled={adding} onClick={() => void doSearch()}>
                <Search className="h-4 w-4" /> 查询
              </Button>
            </div>
            {searchErr && (
              <p className="mt-2 text-xs text-rose-500">
                <AlertTriangle className="mr-1 inline h-3.5 w-3.5" />
                {searchErr}
              </p>
            )}
          </div>

          {/* ② 候选选择 */}
          {candidates.length > 0 && (
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-500">
                2. 选择匹配的标的（{candidates.length} 个候选）
              </label>
              <div className="space-y-2">
                {candidates.map((c) => {
                  const { num } = splitCode(c.code)
                  const active = selected?.code === c.code
                  return (
                    <button
                      key={c.code}
                      type="button"
                      disabled={adding}
                      onClick={() => setSelected(c)}
                      className={`flex w-full items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors ${
                        active
                          ? 'border-indigo-500 bg-indigo-50/60 ring-2 ring-indigo-100'
                          : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      <span
                        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                          active ? 'border-indigo-500' : 'border-slate-300'
                        }`}
                      >
                        {active && <span className="h-2 w-2 rounded-full bg-indigo-500" />}
                      </span>
                      <span className="font-mono text-sm font-medium text-slate-800">{num}</span>
                      <Badge tone={c.market === 'SH' ? 'info' : 'ok'}>{c.market}</Badge>
                      <span className="flex-1 text-sm text-slate-600">{c.name}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {/* ③ 采集区间 + 确认 */}
          {selected && (
            <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5">
              <label className="mb-2 block text-xs font-medium text-slate-500">
                3. 采集数据范围（默认 2009-01-01 至今天）
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="date"
                  value={startDate}
                  disabled={adding}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
                />
                <span className="text-slate-400">至</span>
                <input
                  type="date"
                  value={endDate}
                  disabled={adding}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-indigo-500"
                />
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-400">
                确认后将先把「{selected.name}」加入股票管理，同步该区间历史 K 线，再自动计算极值策略。
              </p>
              <div className="mt-3 flex justify-end">
                <Button loading={adding} disabled={disabledAdd} onClick={() => void doAdd()}>
                  {adding ? calculating ? 'K 线同步完成，正在计算策略…' : '正在添加并同步 K 线…' : '确认添加并更新数据'}
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}

/** 添加完成的结果面板 */
function DonePane({
  r,
  strategyError,
  onAgain,
  onClose,
}: {
  r: WatchlistAddResult
  strategyError: string
  onAgain: () => void
  onClose: () => void
}) {
  const ok = r.status === 'success' && !strategyError
  return (
    <div className="py-2 text-center">
      <div
        className={`mx-auto flex h-12 w-12 items-center justify-center rounded-full ${
          ok ? 'bg-emerald-50 text-emerald-500' : 'bg-rose-50 text-rose-500'
        }`}
      >
        {ok ? <CheckCircle2 className="h-6 w-6" /> : <AlertTriangle className="h-6 w-6" />}
      </div>
      <div className="mt-3 text-sm font-medium text-slate-800">
        {r.name || r.code} 已加入股票管理{r.already ? '（原本已存在）' : ''}
      </div>
      <p className="mt-1 text-xs text-slate-500">
        {r.status === 'success'
          ? `历史数据同步完成：${r.rows} 根 K 线（${r.first_kline_date} ~ ${r.last_kline_date}）`
          : `历史数据同步失败：${r.error ?? '未知错误'}（股票保留在池内，可稍后重试）`}
      </p>
      {r.status === 'success' ? (
        <p role={strategyError ? 'alert' : undefined} className={`mt-2 text-xs ${strategyError ? 'text-rose-600' : 'text-emerald-600'}`}>
          {strategyError ? `极值策略计算失败：${strategyError}（K 线已保留，可通过“更新数据”重试）` : '极值策略计算完成'}
        </p>
      ) : <p className="mt-2 text-xs text-slate-400">极值策略计算已跳过</p>}
      <div className="mt-5 flex justify-center gap-2">
        <Button variant="outline" onClick={onAgain}>
          继续新增
        </Button>
        <Button onClick={onClose}>完成</Button>
      </div>
    </div>
  )
}
