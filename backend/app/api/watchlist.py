"""股票池相关 REST 接口：列表 / 实时搜索候选 / 添加（入池 + 同步历史数据）。

约定: 入参经 pydantic 校验，SQL 一律参数化；代码统一归一化（sh/sz/bj 前缀）。
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.collector.datasources.tencent_ws import normalize_code, tencent_ws
from app.collector.service import DEFAULT_START, collector
from app.db.connection import get_connection

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


# ----------------------------------------------------------------------
# 候选代码推断：输入 6 位数字，可能对应多个市场（如 000001 = 上证指数 / 平安银行）
# ----------------------------------------------------------------------
def candidate_codes(num: str) -> list[str]:
    """由 6 位数字代码推断可能的带前缀候选代码（最多 2 个）。"""
    num = num.strip()
    if not (num.isdigit() and len(num) == 6):
        raise ValueError("请输入 6 位数字代码")
    cands: list[str] = []
    # 指数候选
    if num.startswith("399"):
        return [f"sz{num}"]  # 深证系列指数
    if num.startswith("000"):
        cands.append(f"sh{num}")  # 上证系列指数（sh000001 等）
    # 股票候选：按首位推断市场
    if num[0] in "48":
        cands.append(f"bj{num}")
    elif num[0] == "9":
        cands.append(f"sh{num}")  # 沪市 B 股等
    elif num[0] in "56":
        cands.append(f"sh{num}")
    elif num[0] in "0123":
        cands.append(f"sz{num}")
        if num == "000001":
            cands.append("sh000001")  # 上证指数（与平安银行同码）
    return list(dict.fromkeys(cands))


class WatchlistAddRequest(BaseModel):
    code: str = Field(..., description="归一化代码（如 sh600000 / sz000001）")
    start_date: Optional[str] = Field(None, description="采集起始 YYYY-MM-DD（缺省=2009-01-01）")
    end_date: Optional[str] = Field(None, description="采集结束 YYYY-MM-DD（缺省=今天）")


class ResyncRequest(BaseModel):
    code: str = Field(..., description="归一化代码")
    start_date: str = Field(..., description="重同步起始 YYYY-MM-DD（含）")
    end_date: str = Field(..., description="重同步结束 YYYY-MM-DD（含）")


class SyncLatestRequest(BaseModel):
    codes: list[str] = Field(..., min_length=1)


class DeleteWatchlistRequest(BaseModel):
    codes: list[str] = Field(..., min_length=1)


@router.post("/resync")
def resync_watchlist(req: ResyncRequest) -> dict:
    """重同步指定区间：区间内按主键先删后写，区间外数据保留。

    例: 已同步 2019-01~2020-12，重同步 2020-01~2021-12 →
    2020-01~2020-12 整段重写（对齐行情源最新），2021 年数据追加。
    安全: 先拉取成功再单事务删除+写入，失败整体回滚。
    """
    try:
        return collector.resync_kline(req.code, req.start_date, req.end_date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"重同步失败: {e}") from e


@router.post("/sync-latest")
def sync_latest(req: SyncLatestRequest) -> dict:
    """全池同步到最新：逐股以「最近更新日期」(last_kline_date) 为起点，
    增量拉取到今天并幂等写入；从未采集的股票全量同步。

    与 /collect/kline 全池增量的区别: 起点不是统一的 last+1 天，而是每只股票
    自己的最近更新日期（同日起拉，顺带刷新最近一根对齐收盘值）。
    """
    try:
        return collector.sync_latest_all(req.codes)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"同步到最新失败: {e}") from e


@router.delete("")
def delete_watchlist(req: DeleteWatchlistRequest) -> dict:
    """在同一事务中批量删除股票池标的及其全部关联业务数据。"""
    try:
        codes = list(dict.fromkeys(normalize_code(code) for code in req.codes))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(e)) from e
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for sql in (
                "DELETE FROM reminder_operation WHERE code=%s",
                "DELETE FROM strategy_extreme_record WHERE code=%s",
                "DELETE FROM stock_daily_kline WHERE code=%s",
                "DELETE FROM stock_info WHERE code=%s",
            ):
                for code in codes:
                    cur.execute(sql, (code,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"codes": codes, "deleted": True}


@router.get("")
def list_watchlist() -> list[dict]:
    """股票池列表：代码/名称/市场、K线区间及有无待确认提醒。

    stock 为股票、关注和采集进度主表。按股票代码数字部分升序排列。
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT s.code, s.group_name, s.sort_order, s.remark,
                          s.name, s.market,
                          s.first_kline_date, s.last_kline_date,
                          s.basic_synced, s.collect_status,
                          s.error_msg, s.collect_updated_at,
                          k.qfq_close AS last_close, c.price AS cycle_origin_price,
                          EXISTS (SELECT 1 FROM strategy_extreme_record a WHERE a.code = s.code
                                  AND a.cycle_no = c.cycle_no AND a.record_type = 'high_start'
                                  AND a.trade_date >= c.trade_date
                                  AND NOT EXISTS (SELECT 1 FROM strategy_extreme_record z
                                      WHERE z.code = s.code AND z.cycle_no = c.cycle_no
                                        AND z.record_type = 'cycle_reset')) AS high_active,
                          (SELECT MAX(d.qfq_high) FROM stock_daily_kline d
                           WHERE d.code = s.code AND d.trade_date >= c.trade_date) AS latest_high_price,
                          k.qfq_close AS display_last_close,
                          first_fill.trade_amount AS initial_amount,
                          first_fill.trade_qty AS initial_qty,
                          last_fill.cash_after AS strategy_cash,
                          last_fill.position_qty_after AS strategy_position,
                           (SELECT MAX(d.qfq_high) FROM stock_daily_kline d
                           WHERE d.code = s.code AND d.trade_date >= c.trade_date) AS display_high_price,
                          EXISTS (SELECT 1 FROM reminder_operation r
                                  WHERE r.code = s.code AND r.status = %s) AS has_pending_reminder
                   FROM stock_info s
                   LEFT JOIN stock_daily_kline k ON k.code = s.code
                     AND k.trade_date = (
                       SELECT MAX(d.trade_date) FROM stock_daily_kline d
                       WHERE d.code = s.code AND d.qfq_close IS NOT NULL
                     )
                   LEFT JOIN strategy_extreme_record first_fill ON first_fill.id = (
                     SELECT e.id FROM strategy_extreme_record e
                     WHERE e.code = s.code AND e.trade_no = 1
                     ORDER BY e.id LIMIT 1
                   )
                   LEFT JOIN strategy_extreme_record last_fill ON last_fill.id = (
                     SELECT e.id FROM strategy_extreme_record e
                     WHERE e.code = s.code AND e.trade_no IS NOT NULL
                     ORDER BY e.trade_no DESC, e.id DESC LIMIT 1
                   )
                   LEFT JOIN strategy_extreme_record c ON c.id = (
                     SELECT e.id FROM strategy_extreme_record e
                     WHERE e.code = s.code AND e.record_type IN (%s, %s)
                       AND e.trade_date <= k.trade_date
                     ORDER BY e.cycle_no DESC, e.trade_date DESC, e.id DESC LIMIT 1
                   )
                   ORDER BY CAST(SUBSTRING(s.code, 3) AS UNSIGNED), s.code""",
                ("pending", "cycle_start", "origin_low"),
            )
            rows = cur.fetchall()
            for row in rows:
                row["has_pending_reminder"] = bool(row["has_pending_reminder"])
                close, high = row["last_close"], row["latest_high_price"]
                origin = row.pop("cycle_origin_price")
                active = bool(row.pop("high_active"))
                if not active:
                    high = None
                    row["display_high_price"] = None
                row["drawdown_percent"] = (
                    float((high - close) / (high - origin) * 100)
                    if close is not None and high is not None and origin is not None and high > origin else None
                )
                for key in ("display_last_close", "display_high_price"):
                    row[key] = float(row[key]) if row[key] is not None else None
                row["last_close"] = float(close) if close is not None else None
                row["latest_high_price"] = float(high) if high is not None else None
                principal = row.pop("initial_amount")
                initial_qty = row.pop("initial_qty")
                cash = row.pop("strategy_cash")
                position = row.pop("strategy_position")
                can_value = close is not None and principal is not None and principal > 0
                row["hold_return_percent"] = (
                    float((initial_qty * close - principal) / principal * 100)
                    if can_value and initial_qty is not None else None
                )
                row["strategy_return_percent"] = (
                    float((cash + position * close - principal) / principal * 100)
                    if can_value and cash is not None and position is not None else None
                )
            return rows
    finally:
        conn.close()


@router.get("/search")
def search_stock(code: str) -> dict:
    """按 6 位数字实时搜索腾讯行情，返回候选（代码/名称/市场）。

    例: code=000001 -> [sh000001 上证指数, sz000001 平安银行]。
    """
    try:
        cands = candidate_codes(code)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    quotes = tencent_ws.get_realtime_quote(cands)
    candidates = [
        {
            "code": c,
            "name": quotes[c]["name"],
            "market": "SH" if c.startswith("sh") else "SZ" if c.startswith("sz") else "BJ",
        }
        for c in cands
        if quotes.get(c) and quotes[c].get("name")
    ]
    if not candidates:
        raise HTTPException(status_code=404, detail=f"未在腾讯行情中找到代码 {code}，请确认输入是否正确")
    return {"query": code, "candidates": candidates}


@router.post("")
def add_watchlist(req: WatchlistAddRequest) -> dict:
    """添加股票到股票池并同步历史数据。

    流程: ① 加入 stock（已存在则标记 already）→ ② 同步基础信息（名称/市场）
          → ③ 拉取 [start_date, end_date] 日线落库（幂等 upsert）。
    采集失败不阻断入池：返回 status='failed' + error，前端提示但列表保留该股票。
    """
    try:
        code = normalize_code(req.code)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(e)) from e

    start = req.start_date or DEFAULT_START
    end = req.end_date or datetime.now().strftime("%Y-%m-%d")

    # ① 入池（幂等）：rowcount=0 说明重复被忽略（原本已存在）
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT IGNORE INTO stock_info (code, group_name, remark) VALUES (%s, '默认', '')",
                (code,),
            )
            already = cur.rowcount == 0
        conn.commit()
    finally:
        conn.close()

    # ② 同步基础信息（失败不阻断主流程）
    name, market = "", ""
    try:
        info = collector.sync_basic_info(code)
        if info:
            name = info.get("name", "")
            market = info.get("market", "")
    except Exception:  # noqa: BLE001
        pass

    # ③ 采集历史 K 线（幂等，失败返回错误信息但不抛 500）
    result = {"code": code, "name": name, "market": market, "already": already}
    try:
        r = collector.collect_kline(code, start=start, end=end)
        result.update(
            {
                "status": "success",
                "rows": r["rows"],
                "first_kline_date": r["first_kline_date"],
                "last_kline_date": r["last_kline_date"],
            }
        )
    except Exception as e:  # noqa: BLE001 - 采集失败仍保留池内记录
        result.update({"status": "failed", "rows": 0, "error": str(e)[:300]})
    return result
