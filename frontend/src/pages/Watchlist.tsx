import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus, Search, RefreshCw, CheckCircle2, AlertTriangle, RotateCcw, Download, X, Trash2 } from 'lucide-react'
import { http } from '@/api/client'
import { Card, Badge, Button, thCls, tdCls } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import ResyncDialog from '@/pages/ResyncDialog'
import SyncLatestDialog from '@/pages/SyncLatestDialog'
import { useAppStore } from '@/stores/appStore'
import type {
  WatchlistItem,
  WatchlistSearchResult,
  WatchlistAddResult,
  StockCandidate,
} from '@/types/api'
import { splitCode, fmtDateTime, HISTORY_START, todayStr } from '@/lib/format'

/** 股票管理：标的列表 + 新增（实时查询 → 选股 → 设置采集区间 → 入池并同步历史）
 *  数据按需加载：进入页面拉一次 + 手动刷新 + 新增完成后自动刷新，不常驻轮询。
 *  列表按股票代码升序（后端排序）；顶部搜索框支持代码/中文名称过滤。 */
export default function Watchlist() {
  const setActivePage = useAppStore((s) => s.setActivePage)
  const setStock = useAppStore((s) => s.setStock)
  const setPeriod = useAppStore((s) => s.setPeriod)
  const [list, setList] = useState<WatchlistItem[] | null>(null)
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState('')
  const [open, setOpen] = useState(false)
  const [resyncTarget, setResyncTarget] = useState<WatchlistItem | null>(null)
  const [syncOpen, setSyncOpen] = useState(false)
  const [q, setQ] = useState('')
  const [selectedCodes, setSelectedCodes] = useState<string[]>([])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      setList(await http.get<WatchlistItem[]>('/watchlist'))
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

  function toggleSelected(code: string) {
    setSelectedCodes((current) => current.includes(code) ? current.filter((item) => item !== code) : [...current, code])
  }

  async function removeStock(item: WatchlistItem) {
    if (!window.confirm('确定删除「' + (item.name || item.code) + '」及其全部关联数据吗？')) return
    try {
      await http.delete('/watchlist', { code: item.code })
      await load()
    } catch (e) {
      setErr((e as Error).message)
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
              disabled={loading || selectedCodes.length === 0}
              title="仅更新选中的股票到最新数据"
            >
              <Download className="h-4 w-4" /> 更新数据（{selectedCodes.length}）
            </Button>
            <Button
              variant="outline"
              onClick={() => void load()}
              disabled={loading}
              title="刷新列表"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} /> 刷新
            </Button>
            <Button onClick={() => setOpen(true)}>
              <Plus className="h-4 w-4" /> 新增
            </Button>
          </div>
        }
      >
        {err && (
          <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-600">
            加载失败：{err}（可点右上角「刷新」重试）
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
                      <th className={thCls}>股票</th>
                      <th className={thCls}>数据区间</th>
                      <th className={thCls}>状态</th>
                      <th className={`${thCls} text-right`}>最近更新</th>
                      <th className={`${thCls} text-right`}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((w) => {
                      const { num } = splitCode(w.code)
                      const status = w.collect_status ?? null
                      return (
                        <tr
                          key={w.code}
                          className="border-b border-slate-50 last:border-0 hover:bg-slate-50/60"
                        >
                          <td className={tdCls}>
                            <input type="checkbox" checked={selectedCodes.includes(w.code)} onChange={() => toggleSelected(w.code)} className="mr-2 h-4 w-4 accent-indigo-600" />
                            <Badge tone={w.market === 'SH' ? 'info' : w.market === 'SZ' ? 'ok' : 'idle'}>
                              {w.market || '—'}
                            </Badge>
                            <span className="ml-2 font-mono tabular-nums text-slate-500">{num}</span>
                            <span className="font-medium text-slate-800">{w.name || '-'}</span>
                            {w.remark && w.remark !== (w.name ?? '') && (
                              <span className="ml-2 text-xs text-slate-400">{w.remark}</span>
                            )}
                          </td>
                          <td className={`${tdCls} tabular-nums text-slate-500`}>
                            {w.first_kline_date && w.last_kline_date
                              ? `${w.first_kline_date} ~ ${w.last_kline_date}`
                              : '未采集'}
                          </td>
                          <td className={tdCls}>
                            <CollectStatusBadge status={status} error={w.error_msg} />
                          </td>
                          <td className={`${tdCls} text-right tabular-nums text-slate-400`}>
                            {w.collect_updated_at ? fmtDateTime(w.collect_updated_at) : '-'}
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
                              <Button
                                variant="outline"
                                onClick={() => setResyncTarget(w)}
                                title="重新同步所选日期区间（区间内先删后写）"
                              >
                                <RotateCcw className="h-3.5 w-3.5" /> 重新同步
                              </Button>
                              <Button variant="danger" onClick={() => void removeStock(w)} title="删除股票及关联数据">
                                <Trash2 className="h-3.5 w-3.5" /> 删除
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

      <AddDialog open={open} onClose={() => setOpen(false)} onChanged={() => void load()} />
      <ResyncDialog
        item={resyncTarget}
        onClose={() => setResyncTarget(null)}
        onChanged={() => void load()}
      />
      <SyncLatestDialog
        open={syncOpen}
        count={selectedCodes.length}
        codes={selectedCodes}
        onClose={() => setSyncOpen(false)}
        onChanged={() => void load()}
      />
    </div>
  )
}

/** 采集状态徽标：null/undefined=未采集，pending/running=采集中，success=正常，failed=失败 */
function CollectStatusBadge({ status, error }: { status: string | null; error?: string }) {
  if (!status || status === 'pending') {
    return (
      <Badge tone="idle" >
        未采集
      </Badge>
    )
  }
  if (status === 'running') return <Badge tone="run">采集中</Badge>
  if (status === 'success') return <Badge tone="ok">正常</Badge>
  return (
    <Badge tone="err">
      <span title={error}>失败</span>
    </Badge>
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
  const [done, setDone] = useState<WatchlistAddResult | null>(null)

  function reset() {
    setInput('')
    setSearchErr('')
    setCandidates([])
    setSelected(null)
    setDone(null)
  }

  async function doSearch() {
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
    if (!selected) return
    setAdding(true)
    setDone(null)
    try {
      const r = await http.post<WatchlistAddResult>('/watchlist', {
        code: selected.code,
        start_date: startDate,
        end_date: endDate,
      })
      setDone(r)
      onChanged()
    } catch (e) {
      setDone({
        code: selected.code,
        already: false,
        status: 'failed',
        error: (e as Error).message,
      })
    } finally {
      setAdding(false)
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
        <DonePane r={done} onAgain={reset} onClose={close} />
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
                onChange={(e) => setInput(e.target.value.replace(/\D/g, '').slice(0, 6))}
                onKeyDown={(e) => e.key === 'Enter' && void doSearch()}
                placeholder="例如 600519 / 601318 / 000001"
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-100"
              />
              <Button loading={searching} onClick={() => void doSearch()}>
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
                3. 采集数据范围（默认 2019-01-01 至今天）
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
              <p className="mt-2 text-xs leading-relaxed text-slate-400">
                确认后将先把「{selected.name}」加入股票管理，再同步该区间历史 K 线（断点续传、幂等写入）。
              </p>
              <div className="mt-3 flex justify-end">
                <Button loading={adding} disabled={disabledAdd} onClick={() => void doAdd()}>
                  确认添加并同步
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
  onAgain,
  onClose,
}: {
  r: WatchlistAddResult
  onAgain: () => void
  onClose: () => void
}) {
  const ok = r.status === 'success'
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
        {ok
          ? `历史数据同步完成：${r.rows} 根 K 线（${r.first_kline_date} ~ ${r.last_kline_date}）`
          : `历史数据同步失败：${r.error ?? '未知错误'}（股票保留在池内，可稍后重试）`}
      </p>
      <div className="mt-5 flex justify-center gap-2">
        <Button variant="outline" onClick={onAgain}>
          继续新增
        </Button>
        <Button onClick={onClose}>完成</Button>
      </div>
    </div>
  )
}
