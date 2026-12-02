"""采集服务：批量拉取日线K线/基础信息，幂等落库，断点续传。

职责（对应设计文档 02 的采集主链路）:
- collect_kline:   单只股票日线采集（断点续传 + 幂等落库 + 更新 stock 采集进度）
- ensure_basic_info: 懒加载基础信息（stock 表缺失或过期才抓取）
- sync_basic_info / sync_basic_all: 强制同步基础信息
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import pandas as pd

from app.collector.datasources.base import DataSource
from app.collector.datasources.tencent_ws import TencentWSDataSource, normalize_code
from app.db.connection import get_connection

# 历史数据起点（设计约定 2019 年至今）
DEFAULT_START = "2019-01-01"
# 基础信息同步周期（天）
BASIC_SYNC_DAYS = 7
# 批量落库每批行数
BATCH_SIZE = 500


def market_now() -> datetime:
    return datetime.now(timezone(timedelta(hours=8)))


# ----------------------------------------------------------------------
# 底层 SQL（幂等批量 upsert，row alias 语法，规避 pymysql executemany 坑）
# ----------------------------------------------------------------------
def _kline_upsert_sql(n: int) -> str:
    placeholders = ",".join(["(%s, %s, %s, %s, %s, %s, %s, %s)"] * n)
    return (
        "INSERT INTO stock_daily_kline (code, trade_date, open, high, low, close, volume, source) "
        f"VALUES {placeholders} "
        "AS new ON DUPLICATE KEY UPDATE "
        "open = new.open, high = new.high, low = new.low, "
        "close = new.close, volume = new.volume, source = new.source"
    )


def save_kline(conn, code: str, df: pd.DataFrame) -> int:
    """把 K 线 DataFrame 幂等写入 daily_kline，返回写入行数。"""
    if df.empty:
        return 0
    rows = [
        (code, r.trade_date.strftime("%Y-%m-%d"), float(r.open), float(r.high),
         float(r.low), float(r.close), int(r.volume), str(r.source))
        for r in df.itertuples(index=False)
    ]
    with conn.cursor() as cur:
        for i in range(0, len(rows), BATCH_SIZE):
            batch = rows[i : i + BATCH_SIZE]
            cur.execute(_kline_upsert_sql(len(batch)), [v for row in batch for v in row])
    conn.commit()
    return len(rows)


# ----------------------------------------------------------------------
# stock 采集进度读写
# ----------------------------------------------------------------------
def get_progress(conn, code: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT last_kline_date, first_kline_date, basic_synced, collect_status AS status, "
            "retry_count, error_msg, collect_updated_at AS updated_at FROM stock_info WHERE code=%s", (code,)
        )
        return cur.fetchone()


def update_progress(
    conn, code: str, *, last_date: str | None = None, first_date: str | None = None,
    basic_synced: bool = False, status: str = "success", error: str = "",
) -> None:
    """更新采集进度（存在则更新，不存在则插入）。

    first_kline_date 取最早（LEAST）、last_kline_date 取最晚（GREATEST），
    保证增量采集不会覆盖历史进度边界。
    """
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO stock_info
                 (code, last_kline_date, first_kline_date, basic_synced, collect_status, error_msg, collect_updated_at)
               VALUES (%s, %s, %s, %s, %s, %s, NOW())
               ON DUPLICATE KEY UPDATE
                 last_kline_date = IF(VALUES(last_kline_date) IS NULL, last_kline_date,
                                      IF(last_kline_date IS NULL, VALUES(last_kline_date),
                                         GREATEST(last_kline_date, VALUES(last_kline_date)))),
                 first_kline_date = IF(VALUES(first_kline_date) IS NULL, first_kline_date,
                                       IF(first_kline_date IS NULL, VALUES(first_kline_date),
                                          LEAST(first_kline_date, VALUES(first_kline_date)))),
                 basic_synced = basic_synced OR VALUES(basic_synced),
                 collect_status = VALUES(collect_status),
                 error_msg = VALUES(error_msg),
                 retry_count = IF(VALUES(collect_status)='failed', retry_count+1, 0),
                 collect_updated_at = NOW()""",
            (code, last_date, first_date, 1 if basic_synced else 0, status, error),
        )
    conn.commit()


# ----------------------------------------------------------------------
# 采集服务
# ----------------------------------------------------------------------
class CollectorService:
    def __init__(self, ds: DataSource | None = None) -> None:
        self.ds = ds or TencentWSDataSource()

    def _fetch_complete_kline(self, code: str, start: str, end: str, expected_dates: set | None = None) -> pd.DataFrame:
        now = market_now()
        today = now.date()
        expected = {day for day in (expected_dates or ()) if start <= day.isoformat() <= end}
        request_end = (datetime.strptime(end, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        df = self.ds.get_daily_kline(code, start, request_end)
        if not df.empty:
            days = df["trade_date"].dt.strftime("%Y-%m-%d")
            df = df.loc[(days >= start) & (days <= end)].copy()
        incoming = {row.trade_date.date() for row in df.itertuples(index=False)}
        if now.time() < time(15, 30):
            expected.discard(today)
        elif start <= today.isoformat() <= end and today not in incoming:
            quote = self.ds.get_realtime_quote([code]).get(code)
            if not quote or not quote.get("trade_date"):
                raise ValueError("无法确认当天成交日期，请稍后重新更新数据")
            if quote["trade_date"] == today.isoformat() and (quote.get("volume") or 0) > 0:
                expected.add(today)
            else:
                expected.discard(today)
        for padding in (7, 15, 30):
            if expected.issubset(incoming):
                break
            request_start = (datetime.strptime(start, "%Y-%m-%d") - timedelta(days=padding)).strftime("%Y-%m-%d")
            request_end = (datetime.strptime(end, "%Y-%m-%d") + timedelta(days=padding + 1)).strftime("%Y-%m-%d")
            retried = self.ds.get_daily_kline(code, request_start, request_end)
            if retried.empty:
                df = retried
            else:
                days = retried["trade_date"].dt.strftime("%Y-%m-%d")
                df = retried.loc[(days >= start) & (days <= end)].copy()
            incoming = {row.trade_date.date() for row in df.itertuples(index=False)}
        missing = sorted(expected - incoming)
        if missing:
            sample = ", ".join(day.isoformat() for day in missing[:3])
            raise ValueError(f"行情日期不完整，调整日期区间重试3次后仍缺少 {len(missing)} 天（{sample}）；本次未修改数据")
        return df

    # ---------------- 日线 K 线 ----------------
    def collect_kline(
        self, code: str, start: str | None = None, end: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """采集单只股票日线 K 线，返回统计信息。

        断点续传: 默认从 stock.last_kline_date 次日增量拉取；
        force=True 则从 DEFAULT_START 全量重拉。
        """
        code = normalize_code(code)
        end = end or market_now().date().isoformat()

        # 断点起点
        if force or start:
            start_date = start or DEFAULT_START
        else:
            conn0 = get_connection()
            try:
                prog = get_progress(conn0, code)
            finally:
                conn0.close()
            if prog and prog["last_kline_date"]:
                start_date = (prog["last_kline_date"] + timedelta(days=1)).strftime("%Y-%m-%d")
            else:
                start_date = DEFAULT_START

        # 拉取
        try:
            df = self._fetch_complete_kline(code, start_date, end)
        except Exception as e:  # noqa: BLE001 - 网络失败记入进度
            conn = get_connection()
            try:
                update_progress(conn, code, status="failed", error=str(e)[:500])
            finally:
                conn.close()
            raise

        # 落库 + 更新进度
        conn = get_connection()
        try:
            n = save_kline(conn, code, df)
            last_date = df["trade_date"].max().strftime("%Y-%m-%d") if not df.empty else None
            first_date = df["trade_date"].min().strftime("%Y-%m-%d") if not df.empty else None
            update_progress(conn, code, last_date=last_date, first_date=first_date, status="success")
        finally:
            conn.close()

        self.refresh_qfq(code, force=force)

        return {
            "code": code,
            "start": start_date,
            "end": end,
            "rows": n,
            "last_kline_date": last_date,
            "first_kline_date": first_date,
            "force": force,
        }

    def refresh_qfq(self, code: str, *, force: bool = False) -> int:
        """核对最近五根前复权日线；改价或历史缺口触发整段刷新。"""
        code = normalize_code(code)
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT code FROM stock_info WHERE code=%s FOR UPDATE", (code,))
                cur.execute(
                    """SELECT trade_date,
                              CASE WHEN qfq_open IS NOT NULL AND qfq_high IS NOT NULL
                                     AND qfq_low IS NOT NULL AND qfq_close IS NOT NULL
                                   THEN trade_date END AS saved_date,
                              qfq_open AS open, qfq_high AS high, qfq_low AS low, qfq_close AS close
                       FROM stock_daily_kline WHERE code=%s ORDER BY trade_date""",
                    (code,),
                )
                history = cur.fetchall()
                now = market_now()
                if now.time() < time(15, 30):
                    history = [row for row in history if row["trade_date"] != now.date()]
                if not history:
                    return 0
                overlap = [row for row in history if row["saved_date"] is not None][-5:]
                sample_start = overlap[0]["trade_date"] if overlap else history[0]["trade_date"]
                full = force or not overlap or any(
                    row["saved_date"] is None and row["trade_date"] < sample_start for row in history
                )
                end_date = history[-1]["trade_date"]
                end = end_date.isoformat()
                fields = ("open", "high", "low", "close")
                precision = Decimal("0.0001")

                def fetch(start: str) -> dict[str, tuple]:
                    request_end = (end_date + timedelta(days=1)).isoformat()
                    frame = self.ds.get_daily_kline(code, start, request_end, fq="qfq")
                    prices = {
                        row.trade_date.strftime("%Y-%m-%d"): (
                            *(Decimal(str(getattr(row, key))).quantize(precision, rounding=ROUND_HALF_UP)
                              for key in fields),
                        )
                        for row in frame.itertuples(index=False)
                        if start <= row.trade_date.date().isoformat() <= end
                    }
                    return prices

                first_date = history[0]["trade_date"]
                first = first_date.isoformat()
                expected = {str(row["trade_date"]) for row in history}
                if full:
                    prices = fetch(first)
                    expected_dates = expected
                else:
                    for offset in (0, 7, 15, 30):
                        start = max(first_date, sample_start - timedelta(days=offset)).isoformat()
                        prices = fetch(start)
                        expected_dates = {day for day in expected if day >= start}
                        if prices.keys() == expected_dates or start == first:
                            break
                    if prices.keys() == expected_dates and any(
                        prices[str(row["trade_date"])][:4] != tuple(row[key] for key in fields) for row in overlap
                    ):
                        full = True
                        prices = fetch(first)
                        expected_dates = expected
                if expected_dates != prices.keys():
                    issues = []
                    if missing := sorted(expected_dates - prices.keys()):
                        issues.append(f"缺少 {len(missing)} 天（{', '.join(missing[:3])}）")
                    if extra := sorted(prices.keys() - expected_dates):
                        issues.append(f"多出 {len(extra)} 天（{', '.join(extra[:3])}）")
                    raise ValueError(f"前复权行情日期不完整，同步失败：{'；'.join(issues)}")
                dates = prices if full else (
                    str(row["trade_date"]) for row in history if row["saved_date"] is None
                )
                rows = [(*prices[day], code, day) for day in dates]
                for i in range(0, len(rows), BATCH_SIZE):
                    batch = rows[i:i + BATCH_SIZE]
                    cur.executemany(
                        "UPDATE stock_daily_kline SET qfq_open=%s, qfq_high=%s, qfq_low=%s, qfq_close=%s "
                        "WHERE code=%s AND trade_date=%s",
                        batch,
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return len(rows)

    # ---------------- 区间重同步 ----------------
    def resync_kline(self, code: str, start: str, end: str) -> dict[str, Any]:
        """重同步指定日期区间：按 (code, trade_date) 主键，区间内数据先删后写。

        用户场景示例：已同步 2019-01~2020-12，本次选择 2020-01~2021-12 →
        2020-01~2020-12 原有数据整段删除并按行情源最新值重写，
        2021-01~2021-12 追加（区间外数据不受影响）。

        安全设计：先网络拉取成功，再在单个事务内 DELETE + INSERT，
        任一步失败则整体回滚，不会出现“删除后拉取失败导致数据空洞”。
        """
        code = normalize_code(code)
        if start > end:
            raise ValueError(f"起始日期 {start} 不能晚于结束日期 {end}")

        # 2) 单事务：删除区间原数据 + 幂等写入新数据
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT trade_date, qfq_open, qfq_high, qfq_low, qfq_close FROM stock_daily_kline "
                    "WHERE code=%s AND trade_date BETWEEN %s AND %s FOR UPDATE",
                    (code, start, end),
                )
                previous = cur.fetchall()
                expected_dates = {row["trade_date"] for row in previous}
                df = self._fetch_complete_kline(code, start, end, expected_dates)
                cur.execute(
                    "DELETE FROM stock_daily_kline WHERE code=%s AND trade_date BETWEEN %s AND %s",
                    (code, start, end),
                )
                rows = [
                    (code, r.trade_date.strftime("%Y-%m-%d"), float(r.open), float(r.high),
                     float(r.low), float(r.close), int(r.volume), str(r.source))
                    for r in df.itertuples(index=False)
                ]
                for i in range(0, len(rows), BATCH_SIZE):
                    batch = rows[i : i + BATCH_SIZE]
                    cur.execute(_kline_upsert_sql(len(batch)), [v for row in batch for v in row])
                if previous:
                    cur.executemany(
                        "UPDATE stock_daily_kline SET qfq_open=%s, qfq_high=%s, qfq_low=%s, qfq_close=%s "
                        "WHERE code=%s AND trade_date=%s",
                        [(row["qfq_open"], row["qfq_high"], row["qfq_low"], row["qfq_close"], code, row["trade_date"])
                         for row in previous],
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        self.refresh_qfq(code, force=True)

        # 3) 更新进度（重同步后以库中真实边界为准）
        last_date = df["trade_date"].max().strftime("%Y-%m-%d") if not df.empty else None
        first_date = df["trade_date"].min().strftime("%Y-%m-%d") if not df.empty else None
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT MIN(trade_date) AS a, MAX(trade_date) AS b FROM stock_daily_kline WHERE code=%s",
                    (code,),
                )
                row = cur.fetchone()
                first_actual = first_date or (row["a"].strftime("%Y-%m-%d") if row and row["a"] else None)
                last_actual = last_date or (row["b"].strftime("%Y-%m-%d") if row and row["b"] else None)
            update_progress(conn, code, last_date=last_actual, first_date=first_actual, status="success")
        finally:
            conn.close()

        return {
            "code": code,
            "start": start,
            "end": end,
            "rows": int(len(df)),
            "first_kline_date": first_actual,
            "last_kline_date": last_actual,
        }

    # ---------------- 全池同步到最新 ----------------
    def sync_latest_all(self, codes: list[str] | None = None) -> dict[str, Any]:
        """全池增量同步到最新：以每只股票「最近更新日期」为起点拉取到今天。

        起点规则: 逐股取 stock.last_kline_date（已采集到的最新日线日期），
        从该日起拉取 [last_kline_date, 今天] —— 既刷新最近一根 K 线（对齐行情源
        最新收盘值），又补齐缺失的最新交易日；从未采集过的股票从 DEFAULT_START 全量。

        写入幂等（(code, trade_date) 主键 upsert 覆盖），重复执行安全；
        单只失败不影响其余标的，返回逐只明细供前端展示。
        """
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                query = """SELECT code, name, last_kline_date FROM stock_info WHERE 1=1"""
                params = []
                if codes:
                    query += " AND code IN (" + ",".join(["%s"] * len(codes)) + ")"
                    params.extend(codes)
                query += " ORDER BY CAST(SUBSTRING(code, 3) AS UNSIGNED), code"
                cur.execute(query, params)
                rows = cur.fetchall()
        finally:
            conn.close()

        end = market_now().date().isoformat()
        items: list[dict[str, Any]] = []
        for r in rows:
            code = r["code"]
            last = r["last_kline_date"]
            start = last.strftime("%Y-%m-%d") if last else DEFAULT_START
            try:
                res = self.collect_kline(code, start=start, end=end)
                items.append(
                    {
                        "code": code,
                        "name": r["name"],
                        "start": start,
                        "rows": res["rows"],
                        "first_kline_date": res["first_kline_date"],
                        "last_kline_date": res["last_kline_date"],
                    }
                )
            except Exception as e:  # noqa: BLE001 - 单只失败不中断全池
                items.append(
                    {
                        "code": code,
                        "name": r["name"],
                        "start": start,
                        "rows": 0,
                        "error": str(e)[:200],
                    }
                )

        ok = sum(1 for it in items if not it.get("error"))
        return {
            "end": end,
            "total": len(items),
            "success": ok,
            "failed": len(items) - ok,
            "items": items,
        }

    # ---------------- 基础信息 ----------------
    def ensure_basic_info(self, code: str) -> dict | None:
        """懒加载基础信息：stock 表缺失或 basic_synced_at 超过 BASIC_SYNC_DAYS 才抓取。"""
        code = normalize_code(code)
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT basic_synced_at FROM stock_info WHERE code=%s", (code,)
                )
                row = cur.fetchone()
            if row and row["basic_synced_at"]:
                age = datetime.now() - row["basic_synced_at"]
                if age < timedelta(days=BASIC_SYNC_DAYS):
                    return None  # 已同步且未过期
        finally:
            conn.close()
        return self.sync_basic_info(code)

    def sync_basic_info(self, code: str) -> dict | None:
        """强制同步单只基础信息到 stock 表。"""
        code = normalize_code(code)
        info = self.ds.get_basic_info(code)
        if not info:
            return None
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO stock_info
                         (code, name, market, exchange, industry, listing_date,
                          total_share, float_share, status, basic_synced_at)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1, NOW())
                       ON DUPLICATE KEY UPDATE
                         name = VALUES(name), market = VALUES(market), exchange = VALUES(exchange),
                         industry = VALUES(industry), total_share = VALUES(total_share),
                         float_share = VALUES(float_share), status = 1, basic_synced_at = NOW()""",
                    (code, info["name"], info["market"], info["exchange"],
                     info["industry"], info["listing_date"],
                     info["total_share"], info["float_share"]),
                )
            conn.commit()
            update_progress(conn, code, basic_synced=True)
        finally:
            conn.close()
        return info

    def sync_basic_all(self, codes: list[str] | None = None) -> dict[str, Any]:
        """批量同步基础信息（默认 stock 全部）。"""
        conn = get_connection()
        try:
            if codes is None:
                with conn.cursor() as cur:
                    cur.execute("SELECT code FROM stock_info")
                    codes = [r["code"] for r in cur.fetchall()]
        finally:
            conn.close()

        ok, failed = 0, []
        for code in codes:
            try:
                if self.sync_basic_info(code):
                    ok += 1
            except Exception as e:  # noqa: BLE001
                failed.append({"code": code, "error": str(e)[:200]})
        return {"total": len(codes), "success": ok, "failed": failed}


# 模块级单例
collector = CollectorService()
