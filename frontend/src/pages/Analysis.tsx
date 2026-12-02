// 股票分析：标准 K 线看盘页（布局参照腾讯自选股等行情软件）。
// 顶部 = 标的搜索切换（已获取数据的股票）+ 周期(日K/周K/月K) + 均线/副图指标；
// 左侧显示行情摘要与 K 线；右侧可展开策略详情。
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button } from '@/components/ui/primitives'
import KLineChart from '@/components/kline/KLineChart'
import ExtremeResults from '@/components/kline/ExtremeResults'
import StockSelect, { type StockOption } from '@/components/kline/StockSelect'
import { useAppStore } from '@/stores/appStore'
import type { ExtremeEvent, ExtremeResult, KlineDetail, KlineStock, StrategyItem } from '@/types/api'
import { splitCode } from '@/lib/format'
import {
  PERIODS,
  resampleBars,
  toChartBars,
  fmtPrice,
  fmtChg,
  fmtPct,
  signColor,
  type ChartBar,
  type PeriodKey,
} from '@/lib/kline'

const MA_OPTS = [5, 10, 20]
const SUB_OPTS = ['VOL', 'MACD', 'KDJ', 'RSI'] as const
const MIN_STRATEGY_WIDTH = 25
const MAX_STRATEGY_WIDTH = 55
type SubKey = (typeof SUB_OPTS)[number] | null

interface Quote {
  bar: ChartBar
  prevClose: number | null
  chg: number | null
  pct: number | null
}

export default function Analysis() {
  const setActivePage = useAppStore((s) => s.setActivePage)
  const sharedStock = useAppStore((s) => s.currentStock)
  const setStock = useAppStore((s) => s.setStock)
  const analysisFocus = useAppStore((s) => s.analysisFocus)
  const setAnalysisFocus = useAppStore((s) => s.setAnalysisFocus)

  /* ---- 有数据的标的清单 ---- */
  const [stocks, setStocks] = useState<StockOption[] | null>(null)
  const [listErr, setListErr] = useState('')
  const [code, setCode] = useState<string | null>(null)
  /* ---- 当前标的状态 ---- */
  const [period, setPeriod] = useState<PeriodKey>('daily')
  /** 策略使用后复权；默认展示行情源真实前复权。 */
  const [mas, setMas] = useState<number[]>([5, 10, 20])
  const [sub, setSub] = useState<SubKey>('VOL')
  const [daily, setDaily] = useState<KlineDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailErr, setDetailErr] = useState('')
  const loadSeq = useRef(0)
  const [warningDropPercent, setWarningDropPercent] = useState<number>()
  const [extreme, setExtreme] = useState<ExtremeResult | null>(null)
  const [focusEvent, setFocusEvent] = useState<{ trade_date: string; reason: string } | null>(null)
  const [selectedEvent, setSelectedEvent] = useState<Pick<ExtremeEvent, 'id' | 'cycle_no'> | null>(null)
  const chartSection = useRef<HTMLDivElement>(null)
  const [showExtreme, setShowExtreme] = useState(true)
  const [showStrategyPanel, setShowStrategyPanel] = useState(true)
  const [strategyWidth, setStrategyWidth] = useState(30)
  const analysisLayout = useRef<HTMLDivElement>(null)
  const resizeStart = useRef({ x: 0, width: 0, layoutWidth: 0 })
  const strategyResult = extreme?.code === code ? extreme : null

  useEffect(() => {
    if (!analysisFocus || analysisFocus.code !== code) return
    setFocusEvent({ trade_date: analysisFocus.trade_date, reason: analysisFocus.reason })
    setPeriod('daily')
    setShowExtreme(true)
    setShowStrategyPanel(true)
  }, [analysisFocus, code])

  /* ① 拉标的清单（一次性） */
  useEffect(() => {
    let alive = true
    http
      .get<KlineStock[]>('/kline/list')
      .then((rows) => {
        if (!alive) return
        const opts = rows.map((r) => ({ code: r.code, name: r.name, market: r.market }))
        // 代码稳定排序，便于查找
        opts.sort((a, b) => a.code.localeCompare(b.code))
        setStocks(opts)
        setListErr('')
        const want = sharedStock && opts.some((o) => o.code === sharedStock) ? sharedStock : null
        const initCode = want ?? opts[0]?.code ?? null
        setCode(initCode)
        if (initCode) setStock(initCode)
      })
      .catch((e) => {
        if (alive) setListErr((e as Error).message)
      })
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  /* ② 拉单只标的日K（供切换与失败重试复用） */
  const loadDetail = useCallback(async (c: string) => {
    const seq = ++loadSeq.current
    setDetailLoading(true)
    setDetailErr('')
    try {
      const d = await http.get<KlineDetail>(`/kline/${c}`)
      if (seq !== loadSeq.current) return
      setDaily(d)
    } catch (e) {
      if (seq !== loadSeq.current) return
      setDaily(null)
      setDetailErr((e as Error).message)
    } finally {
      if (seq === loadSeq.current) setDetailLoading(false)
    }
  }, [])

  useEffect(() => {
    if (code) void loadDetail(code)
  }, [code, loadDetail])

  useEffect(() => {
    let active = true
    http.get<StrategyItem[]>('/strategies')
      .then((items) => {
        if (active) setWarningDropPercent(items.find((item) => item.strategy_key === 'extreme_value')
          ?.params.warning_drop_percent?.value)
      })
      .catch(() => { if (active) setWarningDropPercent(undefined) })
    return () => { active = false }
  }, [])

  /* ---- 派生数据 ---- */
  const viewBars = useMemo(() => toChartBars(daily?.qfq_items ?? []), [daily])
  const displayPrice = useCallback((day: string, _price: number): number =>
    daily?.qfq_items.find((bar) => bar.trade_date === day)?.close ?? NaN, [daily])

  const displayBars = useMemo(
    () => resampleBars(viewBars, period),
    [viewBars, period],
  )

  const quoteOf = useCallback((bars: ChartBar[], idx: number): Quote | null => {
    const cur = bars[idx]
    if (!cur) return null
    const prevClose = idx > 0 ? bars[idx - 1].close : null
    let chg: number | null = null
    let pct: number | null = null
    if (prevClose != null) {
      chg = cur.close - prevClose
      if (prevClose !== 0) pct = (chg / prevClose) * 100
    }
    return { bar: cur, prevClose, chg, pct }
  }, [])

  const dailyQuote = useMemo<Quote | null>(
    () => (viewBars.length > 0 ? quoteOf(viewBars, viewBars.length - 1) : null),
    [viewBars, quoteOf],
  )

  const q = dailyQuote
  const meta = daily
  const currentStock = stocks?.find((s) => s.code === code)

  /* ---- 交互 ---- */
  const pickStock = useCallback(
    (c: string) => {
      setFocusEvent(null)
      setSelectedEvent(null)
      setCode(c)
      setStock(c)
    },
    [setStock],
  )

  const selectStrategyEvent = useCallback(({ id, cycle_no }: ExtremeEvent) => {
    setSelectedEvent({ id, cycle_no })
    setShowStrategyPanel(true)
  }, [])

  useEffect(() => {
    if (!analysisFocus || analysisFocus.code !== code || !strategyResult) return
    const event = strategyResult.records.find((record) =>
      record.trade_date === analysisFocus.trade_date && record.record_type === analysisFocus.record_type)
    if (event) selectStrategyEvent(event)
    setAnalysisFocus(null)
  }, [analysisFocus, code, strategyResult, selectStrategyEvent, setAnalysisFocus])

  const updateStrategyResult = useCallback((result: ExtremeResult | null) => {
    setSelectedEvent(null)
    setExtreme(result)
  }, [])

  const toggleMa = (v: number) =>
    setMas((prev) =>
      prev.includes(v) ? prev.filter((x) => x !== v) : [...prev, v].sort((a, b) => a - b),
    )

  const resizeStrategy = (width: number) => {
    setStrategyWidth(Math.min(MAX_STRATEGY_WIDTH, Math.max(MIN_STRATEGY_WIDTH, width)))
  }

  /* ---------- 渲染 ---------- */
  if (listErr) {
    return (
      <Callout tone="err" title="无法加载标的列表">
        {listErr}。请确认后端已启动后刷新重试。
        <div className="mt-3">
          <Button variant="outline" onClick={() => window.location.reload()}>
            <RefreshCw className="h-4 w-4" /> 刷新页面
          </Button>
        </div>
      </Callout>
    )
  }

  if (!stocks) {
    return <div className="py-24 text-center text-sm text-slate-400">加载中...</div>
  }

  if (stocks.length === 0) {
    return (
      <Callout tone="warn" title="暂无可分析的股票">
        当前还没有已获取 K 线数据的标的。请先到「股票管理」添加股票并同步历史数据。
        <div className="mt-3">
          <Button onClick={() => setActivePage('watchlist')}>前往股票管理</Button>
        </div>
      </Callout>
    )
  }

  const upDownBg = (n: number | null) =>
    n == null || !Number.isFinite(n)
      ? 'bg-slate-100 text-slate-500'
      : n >= 0
        ? 'bg-rise-weak text-rise'
        : 'bg-fall-weak text-fall'

  return (
    <div ref={analysisLayout} className="flex min-w-0 flex-col gap-3 lg:flex-row lg:gap-0">
      <section aria-label="K 线分析" className="min-w-0 flex-1 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      {/* ===== ① 顶部工具条：标的切换 / 周期 / 指标 ===== */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-slate-100 px-4 py-2.5">
        <StockSelect
          stocks={stocks}
          value={code}
          onChange={pickStock}
          hint={`${stocks.length} 只已采集`}
        />

        <div className="hidden h-6 w-px bg-slate-100 sm:block" />

        {/* 周期 */}
        <Seg label="周期">
          {PERIODS.map((p) => (
            <SegBtn key={p.key} active={period === p.key} onClick={() => setPeriod(p.key)}>
              {p.label}
            </SegBtn>
          ))}
        </Seg>

        <div role="group" aria-label="K 线设置" className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <span className="text-xs text-slate-500">前复权</span>

          <Seg label="均线">
            {MA_OPTS.map((v) => (
              <Chip key={v} active={mas.includes(v)} onClick={() => toggleMa(v)}>
                M{v}
              </Chip>
            ))}
          </Seg>
        </div>

        {/* 副图指标 */}
        <Seg label="副图">
          {SUB_OPTS.map((s) => (
            <Chip
              key={s}
              active={sub === s}
              onClick={() => setSub((prev) => (prev === s ? null : s))}
            >
              {s}
            </Chip>
          ))}
        </Seg>

        {detailLoading && (
          <RefreshCw
            className="h-3.5 w-3.5 animate-spin text-slate-400"
            aria-label="数据加载中"
          />
        )}
        <div className="ml-auto flex shrink-0 items-center gap-3 whitespace-nowrap">
          <label className="flex items-center gap-1.5 text-xs text-slate-500">
            <input type="checkbox" checked={showExtreme} onChange={(event) => setShowExtreme(event.target.checked)} />
            极值策略区间
          </label>
          <Button variant="outline" aria-expanded={showStrategyPanel} onClick={() => setShowStrategyPanel((value) => !value)}>
            {showStrategyPanel ? '隐藏策略' : '策略详情'}
          </Button>
        </div>
      </div>

      {/* ===== ② 行情摘要条（十字光标联动） ===== */}
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-slate-100 px-5 py-3">
        {/* 名称 + 代码 + 市场 */}
        <div className="flex min-w-[150px] items-baseline gap-2">
          <span className="max-w-[160px] truncate text-lg font-semibold text-slate-900">
            {currentStock?.name ?? meta?.name ?? '—'}
          </span>
          <span className="font-mono text-xs text-slate-400">
            {code ? splitCode(code).num : ''}
          </span>
          {(currentStock?.market || meta?.market) && (
            <Badge tone={marketTone((currentStock?.market || meta?.market) ?? '')}>
              {currentStock?.market || meta?.market}
            </Badge>
          )}
          <Badge tone="ok">
            前复权
          </Badge>
        </div>

        {/* 最新价 + 涨跌 */}
        {q ? (
          <div className="flex items-baseline gap-2.5">
            <span className={`text-2xl font-semibold tabular-nums ${signColor(q.chg)}`}>
              {fmtPrice(q.bar.close)}
            </span>
            <span
              className={`rounded-md px-1.5 py-0.5 text-xs font-medium tabular-nums ${upDownBg(q.chg)}`}
            >
              {fmtChg(q.chg)} {fmtPct(q.pct)}
            </span>
          </div>
        ) : (
          <span className="text-slate-300">—</span>
        )}

      </div>

      {/* ===== ③ K 线图 ===== */}
      <div ref={chartSection} className="h-[calc(100vh-260px)] min-h-[520px] scroll-mt-4 px-3 pb-2 pt-2" onClick={() => {
        if (viewBars.length > 0 && !detailErr && !daily?.qfq_error) setShowStrategyPanel(true)
      }}>
        {detailErr || daily?.qfq_error ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-rose-500">
            <AlertTriangle className="h-5 w-5" />
            <span>K 线加载失败：{detailErr || daily?.qfq_error}</span>
            <Button variant="outline" onClick={() => code && void loadDetail(code)}>
              <RefreshCw className="h-4 w-4" /> 重试
            </Button>
          </div>
        ) : viewBars.length === 0 ? (
          <div className="flex h-full items-center justify-center text-sm text-slate-400">
            加载中...
          </div>
        ) : (
          <KLineChart
            dailyBars={viewBars}
            data={displayBars}
            mas={mas}
            sub={sub}
            extreme={showExtreme ? strategyResult : null}
            warningDropPercent={warningDropPercent}
            displayPrice={displayPrice}
            priceLabel="前复权"
            focusEvent={focusEvent}
            onEventClick={selectStrategyEvent}
          />
        )}
      </div>

      </section>
      {code && (
        <>
          {showStrategyPanel && <div
            role="separator"
            tabIndex={0}
            aria-label="调整策略区域宽度"
            aria-orientation="vertical"
            aria-controls="analysis-strategy"
            aria-valuemin={MIN_STRATEGY_WIDTH}
            aria-valuemax={MAX_STRATEGY_WIDTH}
            aria-valuenow={Math.round(strategyWidth)}
            aria-valuetext={`${Math.round(strategyWidth)}%`}
            className="group hidden w-3 shrink-0 cursor-col-resize touch-none select-none items-center justify-center focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500 lg:flex"
            onPointerDown={(event) => {
              const layoutWidth = analysisLayout.current?.clientWidth
              if (!layoutWidth || !event.isPrimary || event.button !== 0) return
              resizeStart.current = { x: event.clientX, width: strategyWidth, layoutWidth }
              event.currentTarget.setPointerCapture(event.pointerId)
            }}
            onPointerMove={(event) => {
              if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
              const { x, width, layoutWidth } = resizeStart.current
              resizeStrategy(width + (x - event.clientX) * 100 / layoutWidth)
            }}
            onKeyDown={(event) => {
              if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
              event.preventDefault()
              resizeStrategy(strategyWidth + (event.key === 'ArrowLeft' ? 2 : -2))
            }}
          >
            <span className="h-10 w-1 rounded-full bg-slate-300 group-hover:bg-indigo-500 group-active:bg-indigo-500" />
          </div>}
          <aside hidden={!showStrategyPanel} id="analysis-strategy" aria-label="策略详情" className="min-w-0 shrink-0 lg:relative" style={{ flexBasis: `${strategyWidth}%` }}>
            <div className="lg:absolute lg:inset-0">
              <ExtremeResults
                displayPrice={displayPrice}
                priceLabel="前复权"
                code={code}
                result={strategyResult}
                onResult={updateStrategyResult}
                selectedEvent={showStrategyPanel ? selectedEvent : null}
                onClose={() => setShowStrategyPanel(false)}
                onLocate={(event) => {
                  setPeriod('daily')
                  setShowExtreme(true)
                  setFocusEvent({ trade_date: event.trade_date, reason: event.reason })
                  chartSection.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }}
              />
            </div>
          </aside>
        </>
      )}
    </div>
  )
}

/* ---------------- 小组件 ---------------- */

const marketTone = (m: string) => (m === 'SH' ? 'info' : m === 'SZ' ? 'ok' : 'idle')

function Seg({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[11px] text-slate-400">{label}</span>
      <div className="flex items-center gap-1">{children}</div>
    </div>
  )
}

function SegBtn({
  active,
  onClick,
  title,
  children,
}: {
  active: boolean
  onClick: () => void
  title?: string
  children: ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={title}
      className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
        active
          ? 'bg-indigo-600 text-white'
          : 'text-slate-500 hover:bg-slate-100 hover:text-slate-700'
      }`}
    >
      {children}
    </button>
  )
}

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-full px-2.5 py-1 text-xs font-medium transition-colors ${
        active
          ? 'bg-indigo-50 text-indigo-600 ring-1 ring-inset ring-indigo-500/30'
          : 'text-slate-400 ring-1 ring-inset ring-transparent hover:text-slate-600'
      }`}
    >
      {children}
    </button>
  )
}

function Callout({
  tone,
  title,
  children,
}: {
  tone: 'err' | 'warn'
  title: string
  children: ReactNode
}) {
  const cls =
    tone === 'err'
      ? 'border-rose-200 bg-rose-50 text-rose-600'
      : 'border-amber-200 bg-amber-50 text-amber-700'
  return (
    <div className={`rounded-xl border px-5 py-8 text-center text-sm ${cls}`}>
      <div className="mb-1.5 text-base font-semibold">{title}</div>
      <div className="mx-auto max-w-md text-[13px] leading-relaxed opacity-90">{children}</div>
    </div>
  )
}
