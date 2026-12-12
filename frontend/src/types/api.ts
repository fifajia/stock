// 后端 REST API 数据类型定义

export interface AuthUser {
  id: number
  username: string
  role: 'reader' | 'operator'
}

export interface AuthResponse {
  user: AuthUser
  csrf_token: string
}

/** 股票池列表项（GET /api/watchlist） */
export interface WatchlistItem {
  /** 是否存在待确认操作提醒 */
  has_pending_reminder: boolean
  code: string
  group_name: string
  sort_order: number
  remark: string
  name?: string
  market?: string
  first_kline_date?: string | null
  last_kline_date?: string | null
  /** 本地最新有效日线收盘价（前复权） */
  last_close: number | null
  /** 最新计算起点以来的最高价（前复权） */
  latest_high_price: number | null
  /** (最近高点 - 最新收盘价) / 最近高点 × 100 */
  drawdown_percent: number | null
  display_last_close: number | null
  display_high_price: number | null
  strategy_return_percent: number | null
  hold_return_percent: number | null
  basic_synced?: number
  /** 采集状态: pending / running / success / failed；无记录=未采集 */
  collect_status?: string | null
  error_msg?: string
  collect_updated_at?: string | null
}

/** 实时搜索候选（GET /api/watchlist/search） */
export interface StockCandidate {
  code: string
  name: string
  market: string
}

export interface WatchlistSearchResult {
  query: string
  candidates: StockCandidate[]
}

/** 添加股票结果（POST /api/watchlist） */
export interface WatchlistAddResult {
  code: string
  name?: string
  market?: string
  already: boolean
  status: string
  rows?: number
  first_kline_date?: string | null
  last_kline_date?: string | null
  error?: string
}

/** 区间重同步结果（POST /api/watchlist/resync） */
export interface ResyncResult {
  code: string
  start: string
  end: string
  rows: number
  first_kline_date?: string | null
  last_kline_date?: string | null
}

/** 全池「同步到最新」的单只结果项（POST /api/watchlist/sync-latest items[]） */
export interface SyncLatestItem {
  code: string
  name?: string
  /** 该股同步起点 = 其最近更新日期（last_kline_date）；从未采集则 2009-01-01 */
  start: string
  rows: number
  first_kline_date?: string | null
  last_kline_date?: string | null
  /** 存在即表示该股同步失败 */
  error?: string
}

/** 全池「同步到最新」结果（POST /api/watchlist/sync-latest） */
export interface SyncLatestResult {
  /** 同步终止日期（今天） */
  end: string
  total: number
  success: number
  failed: number
  items: SyncLatestItem[]
}

export interface DeleteWatchlistResult { codes: string[]; deleted: boolean }

/** 有 K 线数据的股票清单项（GET /api/kline/list） */
export interface KlineStock {
  code: string
  name: string
  market: string
  count: number
  first_date: string | null
  last_date: string | null
}

/** 单根日 K 行（GET /api/kline/{code} items[]） */
export interface KlineBar {
  trade_date: string
  open: number
  high: number
  low: number
  close: number
  pre_close: number | null
  volume: number
  amount: number
}

/** 单只标的日 K 明细（GET /api/kline/{code}） */
export interface KlineDetail {
  code: string
  name: string
  market: string
  first_date: string | null
  last_date: string | null
  total: number
  count: number
  /** 行情源真实前复权日线，仅用于展示 */
  qfq_items: KlineBar[]
  qfq_error: string | null
  items: KlineBar[]
}

/** 策略中心配置项（GET /api/strategies） */
export interface StrategyItem {
  strategy_key: string
  strategy_name: string
  description: string
  enabled: boolean
  params: Record<string, { value: number; default: number; min: number | null; max: number | null; description: string }>
  updated_at: string
}

export interface ExtremeEvent {
  cycle_no: number
  is_latest_extreme: number
  id: number
  trade_date: string
  record_type: string
  price: number
  close_price: number
  reason: string
  display_reason?: string
  drawdown_percent: number | null
  rebound_percent: number | null
  is_cycle_maximum: boolean
  is_cycle_minimum: boolean
  execution_date?: string | null
  execution_price?: number | null
  trade_no?: number | null
  trade_qty?: number | null
  trade_amount?: number | null
  position_qty_after?: number | null
  cash_after?: number | null
  realized_pnl?: number | null
}

export interface ExtremePeriod {
  high_active: boolean
  origin: ExtremeEvent | null
  current_drawdown_percent: number | null
  records: ExtremeEvent[]
  number: number
  status: 'current' | 'completed'
  start_date: string
  end_date: string | null
  high: ExtremeEvent | null
  cycle_start?: ExtremeEvent
  cycle_reset?: ExtremeEvent
  highs: ExtremeEvent[]
  lows: ExtremeEvent[]
  low: ExtremeEvent | null
  warnings: ExtremeEvent[]
  rebuys: ExtremeEvent[]
}

export interface ExtremeResult {
  code: string
  calculated_at: string | null
  first_date: string | null
  last_date: string | null
  last_close: number | null
  completed_count: number
  trade_summary: {
    initial_amount: number
    buy_count: number
    sell_count: number
    win_rate: number | null
    realized_pnl: number
    position_qty: number
    cash: number
    total_assets: number | null
    total_pnl: number | null
  } | null
  periods: ExtremePeriod[]
  display_periods: ExtremePeriod[]
  records: ExtremeEvent[]
}

export type ReminderStatus = 'pending' | 'completed' | 'ignored'
export type ReminderType = 'warning_sell' | 'rebuy' | 'clear_sell'

export interface OperationReminder {
  id: number
  code: string
  stock_name: string | null
  strategy_key: string
  trade_date: string
  reminder_type: ReminderType
  price: number
  reason: string
  status: ReminderStatus
  confirmed_by: number | null
  confirmed_username: string | null
  confirmed_at: string | null
  created_at: string
}

export interface OperationReminderList {
  items: OperationReminder[]
  total: number
  pending_count: number
  page: number
  page_size: number
}

export interface ReminderPendingCount {
  pending_count: number
}

export interface ReminderBatchConfirmation {
  ids: number[]
  status: Exclude<ReminderStatus, 'pending'>
}

export interface ReminderBatchConfirmationResult extends ReminderBatchConfirmation {
  updated: number
  confirmed_at: string
}
