import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { http } from '@/api/client'
import { Button } from '@/components/ui/primitives'
import { EXTREME_EVENT_COLORS, TRADE_SIGNAL_MARKS } from '@/lib/kline'
import type { ExtremeEvent, ExtremeResult } from '@/types/api'
import { useAuthStore } from '@/stores/authStore'
import { useAppStore } from '@/stores/appStore'

const labels: Record<string, string> = {
  cycle_start: '周期起始点', high_start: '2.2倍确认点', cycle_high: '最终高点', cycle_reset: '75%结束低点', high: '阶段高点', low: '阶段低点',
}

type EventLocation = Pick<ExtremeEvent, 'trade_date' | 'reason'>
type EventRow = EventLocation & Pick<ExtremeEvent, 'record_type'> &
  Partial<Pick<ExtremeEvent, 'id' | 'cycle_no' | 'price' | 'is_cycle_maximum' | 'is_cycle_minimum' | 'display_reason' |
    'execution_date' | 'execution_price' | 'trade_qty' | 'position_qty_after' |
    'cash_after' | 'realized_pnl'>>

const amountFormatter = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const money = (value: number | null | undefined) => value == null ? '—' : amountFormatter.format(value)

export default function ExtremeResults({ code, result, selectedEvent, onResult, onLocate, onClose, displayPrice }: {
  code: string
  displayPrice: (day: string, price: number) => number
  result: ExtremeResult | null
  selectedEvent: Pick<ExtremeEvent, 'id' | 'cycle_no' | 'record_type'> | null
  onResult: (result: ExtremeResult | null) => void
  onLocate: (event: EventLocation) => void
  onClose?: () => void
}) {
  const canOperate = useAuthStore((state) => state.user?.role === 'operator')
  const [view, setView] = useState<'trades' | 'cycles'>('trades')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const sequence = useRef(0)
  const selectedRowRef = useRef<HTMLTableRowElement>(null)

  useEffect(() => {
    if (selectedEvent) setView(TRADE_SIGNAL_MARKS[selectedEvent.record_type] ? 'trades' : 'cycles')
  }, [selectedEvent])

  useLayoutEffect(() => {
    const row = selectedRowRef.current
    if (!row) return
    const period = row.closest('details')
    if (period) period.open = true
    row.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [result, selectedEvent, view])

  useEffect(() => {
    const request = ++sequence.current
    onResult(null)
    setError('')
    setBusy(false)
    setLoading(true)
    http.get<ExtremeResult>(`/strategies/extreme_value/results/${code}`)
      .then((data) => { if (request === sequence.current) onResult(data) })
      .catch((err: Error) => { if (request === sequence.current) setError(err.message) })
      .finally(() => { if (request === sequence.current) setLoading(false) })
    return () => { sequence.current++ }
  }, [code, onResult])

  async function calculate() {
    const request = ++sequence.current
    setBusy(true)
    setError('')
    try {
      const data = await http.post<ExtremeResult>(`/strategies/extreme_value/calculate/${code}`)
      void useAppStore.getState().refreshReminderCount()
      if (request === sequence.current) onResult(data)
    } catch (err) {
      if (request === sequence.current) setError((err as Error).message)
    } finally {
      if (request === sequence.current) setBusy(false)
    }
  }

  function dateButton(date: string | null | undefined, reason: string) {
    if (!date) return '—'
    return (
      <button
        type="button"
        className="max-w-full break-words text-left text-indigo-700 underline underline-offset-2 hover:text-indigo-900"
        aria-label={`定位到 ${date} 的日 K 线`}
        onClick={(click) => {
          click.preventDefault()
          onLocate({ trade_date: date, reason })
        }}
      >{date}</button>
    )
  }

  function eventsTable(events: EventRow[], trades = false, currentPeriod = false) {
    return (
      <div className="mt-2">
        <table className="w-full table-fixed text-left text-[12px]">
          <colgroup>
            <col className={trades ? 'w-[23%]' : 'w-[19%]'} />
            <col className={trades ? 'w-[17%]' : 'w-[14%]'} />
            {!trades && <col className="w-[12%]" />}
            <col className={trades ? 'w-[60%]' : 'w-[55%]'} />
          </colgroup>
          <thead>
            <tr>
              {(trades ? ['成交／信号日', '方向', '说明'] : ['事件日', '事件', '价格', '说明']).map((label) => (
                <th key={label} className="break-words px-1 py-2 font-bold">{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {events.map((event) => {
              const signal = TRADE_SIGNAL_MARKS[event.record_type]
              const stockValue = event.position_qty_after != null && event.execution_price != null
                ? event.position_qty_after * event.execution_price : null
              const totalAssets = stockValue != null && event.cash_after != null
                ? stockValue + event.cash_after : null
              const floatingPnl = event === lastFill && event.record_type === 'rebuy' &&
                stockValue != null && event.position_qty_after != null && lastClose != null
                ? event.position_qty_after * lastClose - stockValue : null
              const color = EXTREME_EVENT_COLORS[event.record_type]
              const selected = selectedEvent !== null &&
                selectedEvent.cycle_no === event.cycle_no && selectedEvent.id === event.id
              return (
                <tr
                  key={event.id ?? event.record_type}
                  ref={selected ? selectedRowRef : undefined}
                  aria-current={selected || undefined}
                  className={selected ? 'border-t border-indigo-200 bg-indigo-100' : 'border-t border-slate-100'}
                >
                  <td className="break-words px-1 py-2">
                    {trades && event.execution_date && <div>{dateButton(event.execution_date, '前复权开盘成交')}</div>}
                    {(!trades || !event.execution_date) ? dateButton(event.trade_date, event.display_reason ?? event.reason) :
                      <div className="mt-1 text-[11px] text-slate-500">信号 {dateButton(event.trade_date, event.reason)}</div>}
                  </td>
                  <td className="break-words px-1 py-2" style={{ color }}>
                    {signal ? (
                      <span className="inline-flex items-center gap-1 whitespace-nowrap">
                        <span aria-hidden="true" className="min-w-3 rounded px-0.5 text-center text-[10px] font-bold text-white" style={{ backgroundColor: color }}>
                          {signal.letter}
                        </span>
                        {signal.label}
                      </span>
                    ) : currentPeriod && event.record_type === 'cycle_high' ? '截至目前高点' : labels[event.record_type]}
                    {event.is_cycle_maximum && <div className="text-[11px]">周期最高</div>}
                    {event.is_cycle_minimum && <div className="text-[11px]">周期最低</div>}
                  </td>
                  {!trades && <td className="break-words px-1 py-2">
                    {event.price != null && Number.isFinite(displayPrice(event.trade_date, event.price)) ? displayPrice(event.trade_date, event.price).toFixed(2) : '—'}
                  </td>}
                  <td className="whitespace-pre-line break-words px-1 py-2 leading-relaxed">
                    {trades && event.execution_date && <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs tabular-nums">
                      {[
                        [event.record_type === 'rebuy' ? '买入股数' : '卖出股数', event.trade_qty == null ? '—' : `${event.trade_qty} 股`],
                        ['成交价', event.execution_price == null ? '—' : `¥${event.execution_price.toFixed(4)}`],
                        ['账户资产', totalAssets == null ? '—' : `¥${money(totalAssets)}`],
                        [floatingPnl == null ? '本次交易盈亏' : '浮动盈亏',
                          (floatingPnl ?? event.realized_pnl) == null ? '—' : `¥${money(floatingPnl ?? event.realized_pnl)}`],
                      ].map(([label, value]) => (
                        <div key={label}>
                          <dt className="inline text-slate-500">{label}</dt>{' '}
                          <dd className="inline font-semibold text-slate-800">{value}</dd>
                        </div>
                      ))}
                    </dl>}
                    <div className={trades ? 'mt-2' : ''}>{event.display_reason ?? event.reason}</div>
                    {signal && !event.execution_date && event.trade_date === lastDate &&
                      <div className="mt-1 text-xs text-slate-500">等待下一交易日开盘</div>}
                    {signal && !event.execution_date && event.trade_date !== lastDate && result?.trade_summary &&
                      <div className="mt-1 text-xs text-slate-500">未成交</div>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    )
  }

  const tradeEvents = (result?.records ?? []).filter((event) => TRADE_SIGNAL_MARKS[event.record_type]).reverse()
  const lastFill = tradeEvents.find((event) => event.execution_date)
  const lastDate = result?.last_date
  const lastClose = result?.last_close
  const stats = result?.trade_summary
  const returnRate = stats && stats.total_pnl != null && stats.initial_amount > 0
    ? (stats.total_pnl / stats.initial_amount * 100).toFixed(2) + '%' : null

  return (
    <section className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white px-4 py-4 text-sm shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-bold text-slate-800">极值策略</h3>
        </div>
        <div className="flex items-center gap-2"><Button variant="ghost" onClick={onClose}>关闭</Button><Button onClick={() => void calculate()} loading={busy} disabled={!canOperate || loading}>手工计算</Button></div>
      </div>
      <div className="mt-3 flex gap-2" role="group" aria-label="极值策略明细">
        <Button variant={view === 'trades' ? 'primary' : 'outline'} aria-pressed={view === 'trades'} onClick={() => setView('trades')}>交易列表</Button>
        <Button variant={view === 'cycles' ? 'primary' : 'outline'} aria-pressed={view === 'cycles'} onClick={() => setView('cycles')}>周期明细</Button>
      </div>
      {error && <div role="alert" className="mt-3 text-rose-600">{error}</div>}
      {loading && <p className="mt-3 text-slate-400">读取策略结果中…</p>}
      {result && <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        {view === 'trades' && stats && <dl className="my-3 grid grid-cols-3 gap-x-5 gap-y-3 rounded-lg bg-slate-50 p-4 text-sm">
          {[
            ['本金', `¥${money(stats.initial_amount)}`],
            ['最近总资产', stats.total_assets == null ? '—' : `¥${money(stats.total_assets)}`],
            ['总盈亏', `${stats.total_pnl == null ? '—' : `¥${money(stats.total_pnl)}`}${returnRate ? `（${returnRate}）` : ''}`],
            ['买入次数', `${stats.buy_count} 次`],
            ['卖出次数', `${stats.sell_count} 次`],
            ['胜率', stats.win_rate == null ? '—' : `${stats.win_rate.toFixed(2)}%`],
          ].map(([label, value]) => <div key={label}><dt className="text-slate-500">{label}</dt><dd className="mt-1 text-base font-semibold text-slate-800">{value}</dd></div>)}
        </dl>}
        {view === 'trades' && !result.trade_summary && result.records.some((event) =>
          event.record_type === 'rebuy' && event.trade_date < (lastDate ?? '')) &&
          <p className="my-2 text-xs text-slate-500">暂无模拟成交记录，请重新计算。</p>}
        {view === 'trades' ? (tradeEvents.length ? eventsTable(tradeEvents, true) :
          <p className="py-3 text-slate-400">暂无买卖信号。</p>) : <>
        {result.display_periods.length === 0 ? (
          <p className="py-3 text-slate-400">{result.periods.length ? '前复权行情不完整，请更新数据' : '暂无已确认周期。'}</p>
        ) : <>
          <div className="space-y-2">
            {result.display_periods.slice().sort((a, b) => b.start_date.localeCompare(a.start_date)).map((period) => {
              const startDate = period.start_date
              const endDate = period.end_date
              const startEvent = period.cycle_start
              const endEvent = period.cycle_reset
              const startReason = startEvent?.display_reason ?? startEvent?.reason ?? '周期起始点'
              const endReason = endEvent?.display_reason ?? endEvent?.reason ?? '—'
              const events: EventRow[] = period.records.filter((event) =>
                ['cycle_start', 'high_start', 'cycle_high', 'cycle_reset'].includes(event.record_type))
              const order = ['cycle_start', 'high_start', 'cycle_high', 'cycle_reset']
              events.sort((a, b) => order.indexOf(a.record_type) - order.indexOf(b.record_type))

              return <details key={period.number} open={!period.end_date} className="overflow-hidden rounded-lg border border-slate-200">
                <summary className={`cursor-pointer break-words px-2 py-2 text-xs font-bold ${period.status === 'current' ? 'bg-indigo-50 text-indigo-700' : 'bg-slate-50 text-slate-700'}`}>
                  {period.status === 'current' ? `当前周期（${period.number}）` : `第 ${period.number} 周期`} · {dateButton(startDate, startReason)}
                  {endDate && <> ～ {dateButton(endDate, endReason)}</>}
                </summary>
                <div className="overflow-hidden p-2">
                  {eventsTable(events, false, period.status === 'current')}
                </div>
              </details>
            })}
          </div>
        </>}
        </>}
      </div>}
    </section>
  )
}
