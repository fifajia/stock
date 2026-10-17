// 股票分析：标准 K 线看盘页（布局参照腾讯自选股等行情软件）。
// 顶部 = 标的搜索切换（已获取数据的股票）+ 周期(日K/周K/月K) + 均线/副图指标；
// 中部 = 行情摘要条（十字光标联动，红涨绿跌）；下方 = 全宽 K 线图。
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, RefreshCw } from 'lucide-react'
import { http } from '@/api/client'
import { Badge, Button } from '@/components/ui/primitives'
import KLineChart from '@/components/kline/KLineChart'
import StockSelect, { type StockOption } from '@/components/kline/StockSelect'
import { useAppStore } from '@/stores/appStore'
import type { KlineDetail, KlineStock } from '@/types/api'
import { splitCode } from '@/lib/format'
import {
  PERIODS,
  resampleBars,
  toChartBars,
  fmtTsDate,
  fmtCN,
  fmtHands,
  fmtPrice,
  fmtChg,
  fmtPct,
  signColor,
  type ChartBar,
  type PeriodKey,
} from '@/lib/kline'

const MA_OPTS = [5, 10, 20, 60]
const SUB_OPTS = ['VOL', 'MACD', 'KDJ', 'RSI'] as const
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

  /* ---- 有数据的标的清单 ---- */
  const [stocks, setStocks] = useState<StockOption[] | null>(null)
  const [listErr, setListErr] = useState('')
  const [code, setCode] = useState<string | null>(null)
  /* ---- 当前标的状态 ---- */
  const [period, setPeriod] = useState<PeriodKey>('daily')
  /** 查看口径：后复权(默认存储口径) / 前复权（hfq÷K 近似换算，非行情软件 qfqday 精确值） */
  const [adj, setAdj] = useState<'hfq' | 'qfq'>('hfq')
  const [mas, setMas] = useState<number[]>([5, 10, 20, 60])
  const [sub, setSub] = useState<SubKey>('VOL')
  const [daily, setDaily] = useState<KlineDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailErr, setDetailErr] = useState('')
  /* ---- 十字光标联动（null=未悬停） ---- */
  const [hoverTs, setHoverTs] = useState<number | null>(null)
  const loadSeq = useRef(0)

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
    setHoverTs(null)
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

  /* ---- 派生数据 ---- */
  /** 存储口径 = 后复权(hfq) 日K */
  const hfqBars = useMemo(() => (daily ? toChartBars(daily.items) : []), [daily])

  /** 按查看口径换算：前复权 ≈ hfq ÷ K（K=stock.adj_factor；指数 K=1 等同） */
  const viewBars = useMemo(() => {
    if (adj !== 'qfq') return hfqBars
    const k = daily?.factor ?? 1
    if (!(k > 0) || k === 1) return hfqBars
    return hfqBars.map((b) => ({
      ...b,
      open: b.open / k,
      high: b.high / k,
      low: b.low / k,
      close: b.close / k,
    }))
  }, [hfqBars, adj, daily])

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

  const hoverQuote = useMemo<Quote | null>(() => {
    if (hoverTs == null) return null
    const i = displayBars.findIndex((b) => b.timestamp === hoverTs)
    return i < 0 ? null : quoteOf(displayBars, i)
  }, [displayBars, hoverTs, quoteOf])

  const q = hoverQuote ?? dailyQuote
  const meta = daily
  const currentStock = stocks?.find((s) => s.code === code)

  /* ---- 交互 ---- */
  const pickStock = useCallback(
    (c: string) => {
      setCode(c)
      setStock(c)
    },
    [setStock],
  )

  const toggleMa = (v: number) =>
    setMas((prev) =>
      prev.includes(v) ? prev.filter((x) => x !== v) : [...prev, v].sort((a, b) => a - b),
    )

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
    <div className="grid h-full min-h-[640px] grid-rows-[auto_auto_minmax(0,1fr)_auto] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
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

        {/* 查看口径 */}
        <Seg label="口径">
          <SegBtn active={adj === 'hfq'} onClick={() => setAdj('hfq')}>
            后复权
          </SegBtn>
          <SegBtn active={adj === 'qfq'} onClick={() => setAdj('qfq')} title="前复权为 hfq÷K 近似换算">
            前复权
          </SegBtn>
        </Seg>

        <div className="flex-1" />

        {/* 均线 */}
        <Seg label="均线">
          {MA_OPTS.map((v) => (
            <Chip key={v} active={mas.includes(v)} onClick={() => toggleMa(v)}>
              MA{v}
            </Chip>
          ))}
        </Seg>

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
          <Badge tone={adj === 'hfq' ? 'idle' : 'ok'}>
            {adj === 'hfq' ? '后复权' : '前复权·近似'}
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

        <div className="hidden h-8 w-px bg-slate-100 xl:block" />

        {/* OHLC */}
        {q ? (
          <div className="flex items-center gap-5">
            <Field
              label={hoverTs != null ? '日期' : '交易日'}
              value={fmtTsDate(q.bar.timestamp)}
              accent
            />
            <Field label="开盘" value={fmtPrice(q.bar.open)} tone={signColor(q.chg)} />
            <Field
              label="最高"
              value={fmtPrice(q.bar.high)}
              tone={q.bar.high > q.bar.open ? 'text-rise' : 'text-slate-700'}
            />
            <Field
              label="最低"
              value={fmtPrice(q.bar.low)}
              tone={q.bar.low < q.bar.open ? 'text-fall' : 'text-slate-700'}
            />
            <Field label="昨收" value={q.prevClose == null ? '—' : fmtPrice(q.prevClose)} />
          </div>
        ) : (
          <span className="text-slate-300">暂无数据</span>
        )}

        <div className="flex-1" />

        {/* 量额 */}
        {q ? (
          <div className="flex items-center gap-5">
            <Field label="成交量" value={fmtHands(q.bar.volume)} />
            <Field label="成交额" value={q.bar.turnover > 0 ? `¥${fmtCN(q.bar.turnover)}` : '—'} />
          </div>
        ) : null}
      </div>

      {/* ===== ③ K 线图 ===== */}
      <div className="min-h-0 px-3 pb-2 pt-2">
        {detailErr ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-rose-500">
            <AlertTriangle className="h-5 w-5" />
            <span>K 线加载失败：{detailErr}</span>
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
            data={displayBars}
            mas={mas}
            sub={sub}
            onCrosshair={(bar) => setHoverTs(bar ? bar.timestamp : null)}
          />
        )}
      </div>

      {/* ===== ④ 页脚信息 ===== */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-slate-100 px-5 py-2 text-[11px] text-slate-400">
        <span>
          数据区间：{meta?.first_date ?? '—'} ~ {meta?.last_date ?? '—'}（{meta?.total ?? 0} 个交易日）
        </span>
        <span className="text-slate-300">·</span>
        <span>
          数据存储：本地 MySQL ·{' '}
          {adj === 'hfq'
            ? '后复权(HFQ) 日线'
            : '前复权视图（hfq÷K 近似换算，历史数值与行情软件可能有偏差）'}
        </span>
        <span className="flex-1" />
        <span>滚轮缩放 · 拖动平移 · 双击复原 · 十字光标读取行情</span>
      </div>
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

function Field({
  label,
  value,
  tone = '',
  accent = false,
}: {
  label: string
  value: string
  tone?: string
  accent?: boolean
}) {
  return (
    <div className="flex flex-col">
      <span className={`text-[11px] ${accent ? 'font-medium text-indigo-500' : 'text-slate-400'}`}>
        {label}
      </span>
      <span className={`text-[13px] font-medium tabular-nums ${tone || 'text-slate-700'}`}>
        {value}
      </span>
    </div>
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
