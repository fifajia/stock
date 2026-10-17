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
    start_date: Optional[str] = Field(None, description="采集起始 YYYY-MM-DD（缺省=2019-01-01）")
    end_date: Optional[str] = Field(None, description="采集结束 YYYY-MM-DD（缺省=今天）")


class ResyncRequest(BaseModel):
    code: str = Field(..., description="归一化代码")
    start_date: str = Field(..., description="重同步起始 YYYY-MM-DD（含）")
    end_date: str = Field(..., description="重同步结束 YYYY-MM-DD（含）")


class SyncLatestRequest(BaseModel):
    codes: list[str] = Field(..., min_length=1)


class DeleteWatchlistRequest(BaseModel):
    code: str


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
    """删除股票池标的及其全部关联业务数据。"""
    try:
        code = normalize_code(req.code)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(e)) from e
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for sql in (
                "DELETE FROM extreme_record WHERE code=%s",
                "DELETE FROM strategy_result WHERE code=%s",
                "DELETE FROM daily_kline WHERE code=%s",
                "DELETE FROM collect_progress WHERE code=%s",
                "DELETE FROM watchlist WHERE code=%s",
                "DELETE FROM stock WHERE code=%s",
            ):
                cur.execute(sql, (code,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"code": code, "deleted": True}


@router.get("")
def list_watchlist() -> list[dict]:
    """股票池列表：代码/名称/市场 + 采集进度（K线区间、状态）。

    watchlist 为主表 LEFT JOIN stock（名称）与 collect_progress（采集进度），
    未采集/未同步基础信息的股票也能列出。按股票代码数字部分升序排列。
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT w.code, w.group_name, w.sort_order, w.remark,
                          s.name, s.market,
                          p.first_kline_date, p.last_kline_date,
                          p.basic_synced, p.status AS collect_status,
                          p.error_msg, p.updated_at AS collect_updated_at
                   FROM watchlist w
                   LEFT JOIN stock s           ON s.code = w.code
                   LEFT JOIN collect_progress p ON p.code = w.code
                   WHERE w.enabled = 1
                   ORDER BY CAST(SUBSTRING(w.code, 3) AS UNSIGNED), w.code"""
            )
            return cur.fetchall()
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

    流程: ① 加入 watchlist（已存在则标记 already）→ ② 同步基础信息（名称/市场）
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
                "INSERT IGNORE INTO watchlist (code, group_name, remark) VALUES (%s, '默认', '')",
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
