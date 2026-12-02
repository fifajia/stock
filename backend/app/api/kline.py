"""K 线查询 REST 接口：有数据标的清单 / 单只标的日 K 数据。

前端「股票分析」页依赖：
- GET /api/kline/list    → 顶部下拉切换的标的清单（以 daily_kline 实际有数据为准）
- GET /api/kline/{code}  → 单只标的日 K 明细（按交易日升序）
周 K / 月 K 由前端对日 K 做重采样生成，接口保持只出日 K，避免重复查询与口径分叉。

约定: 代码统一归一化（sh/sz/bj 前缀），SQL 一律参数化。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.collector.datasources.tencent_ws import normalize_code
from app.db.connection import get_connection

router = APIRouter(prefix="/api/kline", tags=["kline"])

# 单次返回的最大根数（约 10 年日线 ~2500 根，留足余量）
MAX_ROWS = 8000


def _date_str(d) -> Optional[str]:
    """MySQL DATE 结果 → 'YYYY-MM-DD'，空值透传 None。"""
    return d.strftime("%Y-%m-%d") if d else None


@router.get("/list")
def list_kline_stocks() -> list[dict]:
    """返回「已有 K 线数据」的股票清单（按股票池 sort_order 优先，其次代码）。

    只统计 daily_kline 中有真实数据的标的；基础信息缺失时 name 兜底为代码。
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT k.code,
                          COALESCE(s.name, '')                       AS name,
                          COALESCE(s.market, '')                     AS market,
                          COUNT(*)                                    AS cnt,
                          MIN(k.trade_date)                           AS first_date,
                          MAX(k.trade_date)                           AS last_date
                   FROM stock_daily_kline k
                   LEFT JOIN stock_info s     ON s.code = k.code
                   GROUP BY k.code, s.name, s.market, s.sort_order
                   ORDER BY s.sort_order IS NULL, s.sort_order, k.code"""
            )
            rows = []
            for r in cur.fetchall():
                rows.append(
                    {
                        "code": r["code"],
                        "name": r["name"] or r["code"],
                        "market": r["market"],
                        "count": r["cnt"],
                        "first_date": _date_str(r["first_date"]),
                        "last_date": _date_str(r["last_date"]),
                    }
                )
            return rows
    finally:
        conn.close()


@router.get("/{code}")
def get_kline(
    code: str,
    start: Optional[str] = Query(None, description="起始日期 YYYY-MM-DD（含）"),
    end: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD（含）"),
    limit: Optional[int] = Query(
        None, ge=1, le=MAX_ROWS, description="只返回最近 N 根（缺省=全部）"
    ),
) -> dict:
    """查询单只标的日 K 数据（交易日升序）。

    返回 {code, name, market, first_date, last_date, total, count, items}，
    items 每项为 {trade_date, open, high, low, close, pre_close, volume, amount}。
    """
    try:
        code = normalize_code(code)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(e)) from e

    conn = get_connection()
    try:
        # 基础信息（无 stock 记录时返回空串，不阻断）
        name, market = "", ""
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, market FROM stock_info WHERE code=%s", (code,)
            )
            row = cur.fetchone()
            if row:
                name = row["name"] or ""
                market = row["market"] or ""

        conds, params = ["code=%s"], [code]
        if start:
            conds.append("trade_date >= %s")
            params.append(start)
        if end:
            conds.append("trade_date <= %s")
            params.append(end)
        where = " AND ".join(conds)

        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT trade_date, open, high, low, close, pre_close, volume, amount,
                           qfq_open, qfq_high, qfq_low, qfq_close
                    FROM stock_daily_kline
                    WHERE {where}
                    ORDER BY trade_date ASC""",
                tuple(params),
            )
            rows = cur.fetchall()

        qfq_by_date = {
            row["trade_date"]: {key: row["qfq_" + key] for key in ("open", "high", "low", "close")}
            for row in rows if all(row["qfq_" + key] is not None for key in ("open", "high", "low", "close"))
        }
        paired = [qfq_by_date[row["trade_date"]] for row in rows if row["trade_date"] in qfq_by_date]
        qfq_error = None if len(paired) == len(rows) else "前复权行情未完整同步，请在股票管理中更新数据"

        total = len(rows)
        # 取最近 limit 根（需保持升序）
        if limit and total > limit:
            rows = rows[-limit:]

        items = [
            {
                "trade_date": r["trade_date"].strftime("%Y-%m-%d"),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "pre_close": float(r["pre_close"]) if r["pre_close"] is not None else None,
                "volume": int(r["volume"] or 0),
                "amount": float(r["amount"] or 0),
            }
            for r in rows
        ]
        qfq_items = [
            {**item, **{key: float(qfq_by_date[row["trade_date"]][key]) for key in ("open", "high", "low", "close")}}
            for item, row in zip(items, rows) if row["trade_date"] in qfq_by_date
        ] if not qfq_error else []
        first = items[0]["trade_date"] if items else None
        last = items[-1]["trade_date"] if items else None
        return {
            "code": code,
            "name": name,
            "market": market,
            "first_date": first,
            "last_date": last,
            "total": total,
            "count": len(items),
            "qfq_items": qfq_items,
            "qfq_error": qfq_error,
            "items": items,
        }
    finally:
        conn.close()
