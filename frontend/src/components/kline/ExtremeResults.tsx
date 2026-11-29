import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { http } from '@/api/client'
import { Button } from '@/components/ui/primitives'
import { EXTREME_EVENT_COLORS, TRADE_SIGNAL_MARKS } from '@/lib/kline'
import type { ExtremeEvent, ExtremeResult } from '@/types/api'
import { useAuthStore } from '@/stores/authStore'
import { useAppStore } from '@/stores/appStore'

const labels: Record<string, string> = {
  initial_low: '起始点', cycle_start: '周期起始点', cycle_reset: '终点（周期重置）', cycle_as_of: '当前', high: '高点', low: '低点',
}

type EventLocation = Pick<ExtremeEvent, 'trade_date' | 'reason'>
type EventRow = EventLocation & Pick<ExtremeEvent, 'record_type'> &
  Partial<Pick<ExtremeEvent, 'id' | 'price' | 'is_cycle_maximum' | 'is_cycle_minimum' | 'display_reason'>>

const VISIBLE_EVENT_ROWS = 8

function EventTableViewport({ rowCount, children }: { rowCount: number; children: ReactNode }) {
  const viewportRef = useRef<HTMLDivElement>(null)

  useLayoutEffect(() => {
    const viewport = viewportRef.current
    if (!viewport || rowCount <= VISIBLE_EVENT_ROWS) return
    const table = viewport.querySelector('table')
    const rows = Array.from(table?.tBodies[0]?.rows ?? []).slice(0, VISIBLE_EVENT_ROWS)
    const lastVisibleRow = rows[VISIBLE_EVENT_ROWS - 1]
    if (!table || !lastVisibleRow) return

    const updateHeight = () => {
      const height = lastVisibleRow.getBoundingClientRect().bottom - table.getBoundingClientRect().top
      if (height > 0) viewport.style.maxHeight = `${height}px`
    }

    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(table)
    for (const row of rows) observer.observe(row)
    return () => {
      observer.disconnect()
      viewport.style.maxHeight = ''
    }
  }, [rowCount])

  return <div ref={viewportRef} className="mt-2 overflow-y-auto overflow-x-hidden">{children}</div>
}

export default function ExtremeResults({ code, result, selectedEvent, onResult, onLocate, onClose, displayPrice, priceLabel }: {
  code: string
  displayPrice: (day: string, price: number) => number
  priceLabel: string
  result: ExtremeResult | null
  selectedEvent: Pick<ExtremeEvent, 'id' | 'cycle_no'> | null
  onResult: (result: ExtremeResult | null) => void
  onLocate: (event: EventLocation) => void
  onClose?: () => void
}) {
  const canOperate = useAuthStore((state) => state.user?.role === 'operator')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const sequence = useRef(0)
  const selectedRowRef = useRef<HTMLTableRowElement>(null)

  useLayoutEffect(() => {
    const row = selectedRowRef.current
    if (!row) return
    const period = row.closest('details')
    if (period) period.open = true
    row.scrollIntoView({ block: 'nearest', inline: 'nearest' })
  }, [result, selectedEvent])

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

  function dateButton(date: string | null | undefined, reason: string, formatted = false) {
    if (!date) return '—'
    return (
      <button
        type="button"
        className="max-w-full break-words text-left text-indigo-700 underline underline-offset-2 hover:text-indigo-900"
        aria-label={`定位到 ${date} 的日 K 线`}
        onClick={(click) => {
          click.preventDefault()
          onLocate({ trade_date: date, reason: formatted ? reason : displayReason(reason) })
        }}
      >{date}</button>
    )
  }

  function displayReason(reason: string) {
    if (priceLabel === '后复权') return reason
    const initial = result?.records.find((event) => event.record_type === 'initial_low')
    const initialPrice = initial ? displayPrice(initial.trade_date, initial.price) : NaN
    reason = reason.replace(/初始点 [\d.]+/g, `初始点 ${Number.isFinite(initialPrice) ? initialPrice.toFixed(2) : '—'}`)
    // 无日期的历史后复权点位不作为前复权价格展示。
    reason = reason.replace(/跌破前期低点（[\d.]+）/g, '跌破前期低点')
    return reason.replace(/([\d.]+)-(\d{4}-\d{2}-\d{2})/g, (_, value, day) => {
      const price = displayPrice(day, Number(value))
      return `${Number.isFinite(price) ? price.toFixed(2) : '—'}-${day}`
    })
  }

  function eventsTable(events: EventRow[], periodNumber?: number) {
    return (
      <EventTableViewport rowCount={events.length}>
        <table className="w-full table-fixed text-left text-[12px]">
          <colgroup>
            <col className="w-[19%]" />
            <col className="w-[14%]" />
            <col className="w-[12%]" />
            <col className="w-[55%]" />
          </colgroup>
          <thead>
            <tr>
              {['日期', '事件', '价格', '说明'].map((label) => (
                <th key={label} className="break-words px-1 py-2 font-bold">{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {events.map((event) => {
              const signal = TRADE_SIGNAL_MARKS[event.record_type]
              const color = EXTREME_EVENT_COLORS[event.record_type]
              const selected = selectedEvent !== null &&
                selectedEvent.cycle_no === periodNumber && selectedEvent.id === event.id
              return (
                <tr
                  key={event.id ?? event.record_type}
                  ref={selected ? selectedRowRef : undefined}
                  aria-current={selected || undefined}
                  className={selected ? 'border-t border-indigo-200 bg-indigo-100' : 'border-t border-slate-100'}
                >
                  <td className="break-words px-1 py-2">{dateButton(event.trade_date, event.display_reason ?? event.reason, event.display_reason !== undefined)}</td>
                  <td className="break-words px-1 py-2" style={{ color }}>
                    {signal ? (
                      <span className="inline-flex items-center gap-1 whitespace-nowrap">
                        <span aria-hidden="true" className="min-w-3 rounded px-0.5 text-center text-[10px] font-bold text-white" style={{ backgroundColor: color }}>
                          {signal.letter}
                        </span>
                        {signal.label}
                      </span>
                    ) : labels[event.record_type]}
                    {event.is_cycle_maximum && <div className="text-[11px]">周期最高</div>}
                    {event.is_cycle_minimum && <div className="text-[11px]">周期最低</div>}
                  </td>
                  <td className="break-words px-1 py-2">{event.price != null && Number.isFinite(displayPrice(event.trade_date, event.price)) ? displayPrice(event.trade_date, event.price).toFixed(2) : '—'}</td>
                  <td className="whitespace-pre-line break-words px-1 py-2 leading-relaxed">{event.display_reason ?? displayReason(event.reason)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </EventTableViewport>
    )
  }

  const firstCycleStart = result?.periods.find((period) => period.number === 1)?.cycle_start
  const lastDate = result?.last_date
  const asOfEvent: EventRow | null = lastDate ? {
    trade_date: lastDate,
    record_type: 'cycle_as_of',
    price: result?.last_close ?? undefined,
    reason: '—',
  } : null

  return (
    <section className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl border border-slate-200 bg-white px-4 py-4 text-sm shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="font-bold text-slate-800">极值策略 · 周期与阶段高低点</h3>
        </div>
        <div className="flex items-center gap-2"><Button variant="ghost" onClick={onClose}>关闭</Button><Button onClick={() => void calculate()} loading={busy} disabled={!canOperate || loading}>手工计算</Button></div>
      </div>
      {error && <div role="alert" className="mt-3 text-rose-600">{error}</div>}
      {loading && <p className="mt-3 text-slate-400">读取策略结果中…</p>}
      {result && <div className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
        <p className="my-2 text-xs text-slate-500">策略使用后复权收盘价计算，百分比为后复权口径；价格展示为{priceLabel}。</p>
        <p className="my-3 text-xs text-slate-500">行情范围：{result.first_date ?? '—'} ～ {result.last_date ?? '—'} · 已完成 {result.completed_count} 个完整周期 · 上次计算：{result.calculated_at?.replace('T', ' ') ?? '尚未计算'}</p>
        {result.periods.length === 0 ? <>
          <p className="py-3 text-slate-400">暂无有效策略事件</p>
          {asOfEvent && eventsTable([asOfEvent])}
        </> : <>
          <div className="space-y-2">
            {result.periods.slice().sort((a, b) => b.start_date.localeCompare(a.start_date)).map((period) => {
              const initial = period.status === 'initial'
              const startDate = initial ? period.low?.trade_date ?? period.start_date : period.start_date
              const endDate = period.end_date ?? lastDate
              const startReason = (initial ? period.low : period.cycle_start)?.reason ?? '周期起始点'
              let endReason = (initial ? firstCycleStart : period.cycle_reset)?.reason ?? '—'
              const events: EventRow[] = [...period.records]
              if (initial && firstCycleStart) {
                events.push(firstCycleStart)
              }
              events.sort((a, b) => b.trade_date.localeCompare(a.trade_date))
              if (!period.end_date && asOfEvent) {
                const baseline = events.find((event) => event.trade_date < asOfEvent.trade_date &&
                  (event.record_type === 'high' || event.record_type === 'low' || event.record_type === 'initial_low'))
                if (baseline?.price && asOfEvent.price != null) {
                  const fromHigh = baseline.record_type === 'high'
                  const change = (asOfEvent.price / baseline.price - 1) * 100
                  endReason = `${fromHigh ? '跌幅' : '涨幅'} ${(fromHigh ? -change : change).toFixed(2)}%（${baseline.price.toFixed(2)}-${baseline.trade_date}）`
                }
                events.unshift({ ...asOfEvent, reason: endReason })
              }

              return <details key={period.number} open={!period.end_date} className="overflow-hidden rounded-lg border border-slate-200">
                <summary className={`cursor-pointer break-words px-2 py-2 text-xs font-bold ${period.status === 'current' ? 'bg-indigo-50 text-indigo-700' : 'bg-slate-50 text-slate-700'}`}>
                  {period.status === 'initial' ? '初始观察' : period.status === 'current' ? `当前周期（${period.number}）` : `第 ${period.number} 周期`} · {dateButton(startDate, startReason)} ～ {dateButton(endDate, endReason)}
                </summary>
                <div className="overflow-hidden p-2">
                  {eventsTable(events, period.number)}
                </div>
              </details>
            })}
          </div>
        </>}
      </div>}
    </section>
  )
}
