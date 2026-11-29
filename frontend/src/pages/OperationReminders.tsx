import { useCallback, useEffect, useRef, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button, Card } from '@/components/ui/primitives'
import Modal from '@/components/ui/modal'
import { useAppStore } from '@/stores/appStore'
import { useAuthStore } from '@/stores/authStore'
import type { OperationReminder, OperationReminderList, ReminderBatchConfirmation, ReminderBatchConfirmationResult, ReminderStatus, ReminderType } from '@/types/api'

const STATUS_LABELS: Record<ReminderStatus, string> = { pending: '待确认', completed: '已处理', ignored: '忽略' }
const TYPE_LABELS: Record<ReminderType, string> = { warning_sell: '警戒卖出', rebuy: '再次买入', clear_sell: '清仓' }
const inputClass = 'rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm'
const formatTime = (value: string | null) => value ? new Date(value).toLocaleString('zh-CN', { hour12: false }) : '—'

export default function OperationReminders() {
  const canOperate = useAuthStore((state) => state.user?.role === 'operator')
  const [status, setStatus] = useState<ReminderStatus | ''>('pending')
  const [type, setType] = useState<ReminderType | ''>('')
  const [codeInput, setCodeInput] = useState(() => useAppStore.getState().reminderStock ?? '')
  const [code, setCode] = useState(() => useAppStore.getState().reminderStock ?? '')
  useEffect(() => { useAppStore.getState().setReminderStock(null) }, [])
  const [page, setPage] = useState(1)
  const [data, setData] = useState<OperationReminderList | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [confirmationIds, setConfirmationIds] = useState<number[]>([])
  const [confirmationStatus, setConfirmationStatus] = useState<'completed' | 'ignored'>('completed')
  const [confirmationError, setConfirmationError] = useState('')
  const [error, setError] = useState('')
  const sequence = useRef(0)
  const selectAllRef = useRef<HTMLInputElement>(null)
  const pendingCount = useAppStore((state) => state.pendingReminderCount)
  const setPendingReminderCount = useAppStore((state) => state.setPendingReminderCount)
  const eligibleIds = !loading && canOperate ? data?.items.filter((item) => item.status === 'pending').map((item) => item.id) ?? [] : []
  const selectedCount = eligibleIds.filter((id) => selectedIds.includes(id)).length

  useEffect(() => {
    if (selectAllRef.current) selectAllRef.current.indeterminate = selectedCount > 0 && selectedCount < eligibleIds.length
  }, [selectedCount, eligibleIds.length])

  const load = useCallback(async () => {
    const request = ++sequence.current
    setLoading(true)
    setSelectedIds([])
    setError('')
    const query = new URLSearchParams({ page: String(page), page_size: '20' })
    if (status) query.set('status', status)
    if (type) query.set('reminder_type', type)
    if (code) query.set('code', code)
    try {
      const result = await http.get<OperationReminderList>(`/operation-reminders?${query}`)
      if (request === sequence.current) {
        setPendingReminderCount(result.pending_count)
        if (page > 1 && result.items.length === 0 && result.total <= (page - 1) * result.page_size) {
          setPage(Math.max(1, Math.ceil(result.total / result.page_size)))
        } else setData(result)
      }
      return request === sequence.current
    } catch (err) {
      if (request === sequence.current) {
        setData(null)
        setError((err as Error).message)
      }
      return false
    } finally {
      if (request === sequence.current) setLoading(false)
    }
  }, [page, status, type, code, setPendingReminderCount])

  useEffect(() => {
    void load()
    return () => { sequence.current++ }
  }, [load])

  function openConfirmation(ids: number[]) {
    setConfirmationIds(ids)
    setConfirmationStatus('completed')
    setConfirmationError('')
  }

  function closeConfirmation() {
    if (!busy) setConfirmationIds([])
  }

  async function confirm() {
    if (busy || !canOperate || confirmationIds.length === 0) return
    setBusy(true)
    setConfirmationError('')
    try {
      const body: ReminderBatchConfirmation = { ids: confirmationIds, status: confirmationStatus }
      await http.patch<ReminderBatchConfirmationResult>('/operation-reminders/status', body)
      setConfirmationIds([])
      if (!await load()) void useAppStore.getState().refreshReminderCount()
    } catch (err) {
      setConfirmationError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function locate(item: OperationReminder) {
    const store = useAppStore.getState()
    store.setStock(item.code)
    store.setAnalysisFocus({ code: item.code, trade_date: item.trade_date,
      record_type: ({ warning_sell: 'warning', rebuy: 'rebuy', clear_sell: 'cycle_reset' })[item.reminder_type],
      reason: `历史提醒 · ${TYPE_LABELS[item.reminder_type]} · 前复权 ${item.price.toFixed(2)} · ${item.reason}` })
    store.setActivePage('analysis')
  }

  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-lg font-semibold text-slate-800">操作提醒 <span className="ml-2 text-sm font-normal text-amber-600">待确认 {pendingCount ?? '—'}</span></h1>
        <p className="mt-1 text-sm text-slate-500">价格为信号当日的真实前复权收盘价。点击日期查看日 K 线，历史提醒按生成时内容保留。</p>
      </div>
      <Button variant="outline" onClick={() => void load()} disabled={loading || busy}><RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />刷新</Button>
    </div>
    <Card>
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm">状态<select aria-label="提醒状态" className={inputClass} value={status} disabled={busy} onChange={(event) => { setStatus(event.target.value as ReminderStatus | ''); setPage(1) }}>
          <option value="">全部</option>{Object.entries(STATUS_LABELS).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
        </select></label>
        <label className="flex items-center gap-2 text-sm">类型<select aria-label="提醒类型" className={inputClass} value={type} disabled={busy} onChange={(event) => { setType(event.target.value as ReminderType | ''); setPage(1) }}>
          <option value="">全部</option>{Object.entries(TYPE_LABELS).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
        </select></label>
        <form className="flex items-center gap-2" onSubmit={(event) => { event.preventDefault(); setCode(codeInput.trim()); setPage(1) }}>
          <input aria-label="股票代码" placeholder="股票代码，如 600000" className={inputClass} value={codeInput} disabled={busy} onChange={(event) => setCodeInput(event.target.value)} />
          <button type="submit" disabled={busy} className={`${inputClass} text-indigo-700 disabled:opacity-50`}>查询</button>
        </form>
        {canOperate && <div className="ml-auto flex items-center gap-3 text-sm text-slate-500"><span>已选 {selectedCount} 条</span><Button disabled={busy || loading || selectedCount === 0} onClick={() => openConfirmation(eligibleIds.filter((id) => selectedIds.includes(id)))}>批量确认</Button></div>}
      </div>
    </Card>
    {error && <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 px-5 py-3 text-sm text-rose-600">{error}</div>}
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
      <table className="w-full text-left text-sm">
        <thead className="whitespace-nowrap bg-slate-50 text-slate-500"><tr><th className="px-4 py-3"><input ref={selectAllRef} type="checkbox" aria-label="全选当前页待确认提醒" disabled={busy || eligibleIds.length === 0} checked={eligibleIds.length > 0 && selectedCount === eligibleIds.length} onChange={(event) => setSelectedIds(event.target.checked ? eligibleIds : [])} /></th>{['股票', '信号日期', '操作', '前复权价格', '触发原因', '状态', '确认人', '确认时间', '生成时间', '处理'].map((label) => <th key={label} className="px-4 py-3 font-medium">{label}</th>)}</tr></thead>
        <tbody>
          {loading ? <tr><td colSpan={11} className="py-12 text-center text-slate-400">加载中…</td></tr> : !data?.items.length ? <tr><td colSpan={11} className="py-12 text-center text-slate-400">暂无符合条件的操作提醒</td></tr> : data.items.map((item) => <tr key={item.id} className={selectedIds.includes(item.id) ? 'border-t border-indigo-100 bg-indigo-50' : 'border-t border-slate-100'}>
            <td className="px-4 py-3"><input type="checkbox" aria-label={`选择 ${item.stock_name || item.code} ${item.trade_date} 的提醒`} disabled={busy || !canOperate || item.status !== 'pending'} checked={selectedIds.includes(item.id)} onChange={(event) => setSelectedIds((current) => event.target.checked ? [...current, item.id] : current.filter((id) => id !== item.id))} /></td>
            <td className="whitespace-nowrap px-4 py-3"><div className="font-medium">{item.stock_name || item.code}</div><div className="text-xs text-slate-400">{item.code}</div></td>
            <td className="whitespace-nowrap px-4 py-3"><button className="text-indigo-700 underline underline-offset-2" onClick={() => locate(item)}>{item.trade_date}</button></td>
            <td className={`whitespace-nowrap px-4 py-3 font-medium ${item.reminder_type === 'rebuy' ? 'text-rise' : 'text-fall'}`}>{item.reminder_type === 'rebuy' ? 'B' : 'S'} · {TYPE_LABELS[item.reminder_type]}</td>
            <td className="px-4 py-3 tabular-nums">{item.price.toFixed(2)}</td>
            <td className="min-w-[220px] px-4 py-3">{item.reason}</td>
            <td className="whitespace-nowrap px-4 py-3"><Badge tone={item.status === 'completed' ? 'ok' : item.status === 'pending' ? 'info' : 'idle'}>{STATUS_LABELS[item.status]}</Badge></td>
            <td className="px-4 py-3">{item.confirmed_username ?? '—'}</td>
            <td className="whitespace-nowrap px-4 py-3 text-xs">{formatTime(item.confirmed_at)}</td>
            <td className="whitespace-nowrap px-4 py-3 text-xs">{formatTime(item.created_at)}</td>
            <td className="whitespace-nowrap px-4 py-3">{item.status === 'pending' && canOperate ? <Button onClick={() => openConfirmation([item.id])} disabled={busy}>确认</Button> : <span className="text-slate-400">{item.status === 'pending' ? '只读' : '已处理'}</span>}</td>
          </tr>)}
        </tbody>
      </table>
    </div>
    <div className="flex items-center justify-end gap-3 text-sm text-slate-500">
      <span>共 {data?.total ?? 0} 条 · 第 {page} / {pages} 页</span>
      <Button variant="outline" disabled={loading || busy || page <= 1} onClick={() => setPage((value) => value - 1)}>上一页</Button>
      <Button variant="outline" disabled={loading || busy || page >= pages} onClick={() => setPage((value) => value + 1)}>下一页</Button>
    </div>
    <Modal open={confirmationIds.length > 0} title="确认操作提醒" onClose={closeConfirmation} width={420}>
      <form onSubmit={(event) => { event.preventDefault(); void confirm() }}>
        <p className="text-sm text-slate-600">将所选 {confirmationIds.length} 条提醒标记为：</p>
        <fieldset disabled={busy} className="mt-4 flex gap-6 text-sm">
          <legend className="sr-only">确认结果</legend>
          <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="confirmationStatus" value="completed" checked={confirmationStatus === 'completed'} onChange={() => setConfirmationStatus('completed')} />已处理</label>
          <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="confirmationStatus" value="ignored" checked={confirmationStatus === 'ignored'} onChange={() => setConfirmationStatus('ignored')} />忽略</label>
        </fieldset>
        {confirmationError && <p role="alert" className="mt-3 text-sm text-rose-600">{confirmationError}</p>}
        <div className="mt-6 flex justify-end gap-2"><Button variant="outline" disabled={busy} onClick={closeConfirmation}>取消</Button><Button loading={busy} disabled={!canOperate} onClick={() => void confirm()}>确认{STATUS_LABELS[confirmationStatus]}</Button></div>
      </form>
    </Modal>
  </div>
}
