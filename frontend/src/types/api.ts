// 后端 REST API 数据类型定义

/** 采集进度项（GET /api/collect/progress 返回项） */
export interface ProgressItem {
  code: string
  name?: string
  first_kline_date: string
  last_kline_date: string
  basic_synced: number // 0 | 1
  status: string // success | failed | running | pending
  retry_count: number
  error_msg: string
  updated_at: string
}

/** 任务记录项（GET /api/collect/tasks 返回项） */
export interface TaskItem {
  task_id: string
  task_type: string
  status: string // success | failed | running | pending
  total: number
  processed: number
  params?: string
  message?: string
  trigger_by?: string
  started_at?: string
  finished_at?: string
}

/** POST /api/collect/kline 的触发结果 */
export interface CollectTriggerResult {
  task_id: string
  total: number
  success: number
  failed: number
}

/** 股票池列表项（GET /api/watchlist） */
export interface WatchlistItem {
  code: string
  group_name: string
  sort_order: number
  remark: string
  name?: string
  market?: string
  first_kline_date?: string | null
  last_kline_date?: string | null
  basic_synced?: number
  /** 采集状态: pending / running / success / failed；无记录=未采集 */
  collect_status?: string | null
  error_msg?: string
  collect_updated_at?: string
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
  /** 该股同步起点 = 其最近更新日期（last_kline_date）；从未采集则 2019-01-01 */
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
  /** 后复权总因子 K = 最新交易日 hfq收盘÷不复权收盘；前复权视图按 OHLC÷K 近似换算（指数=1） */
  factor: number
  items: KlineBar[]
}

/** 策略中心配置项（GET /api/strategies） */
export interface StrategyItem {
  strategy_key: string
  display_name: string
  description: string
  enabled: boolean
  config: Record<string, unknown>
  updated_at: string
  documentation: string
  editor_template: string
  fields: Array<{ key: string; label: string; type: string; required?: boolean; description?: string }>
}
