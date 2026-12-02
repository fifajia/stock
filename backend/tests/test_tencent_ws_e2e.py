"""端到端验证：腾讯数据源抓取日K线 → 幂等批量落库。

用法:
    cd backend
    python -m tests.test_tencent_ws_e2e sh600000 2019-01-01 2026-08-30

说明:
    - 落库用「单条批量 INSERT + row alias 语法」幂等 upsert（避免 pymysql
      executemany 对 ON DUPLICATE KEY UPDATE 的已知兼容问题）。
    - 落库后数据保留在 daily_kline 表（真实数据），供后续策略分析使用。
"""
import sys

from app.collector.datasources.tencent_ws import TencentWSDataSource
from app.db.connection import get_connection

UPSERT_SQL = """
INSERT INTO stock_daily_kline (code, trade_date, open, high, low, close, volume, source)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
AS new
ON DUPLICATE KEY UPDATE
  open = new.open, high = new.high, low = new.low,
  close = new.close, volume = new.volume, source = new.source
"""


def fetch_and_save(code: str, start: str, end: str) -> None:
    ds = TencentWSDataSource()
    df = ds.get_daily_kline(code, start, end)
    print(f"抓取 {code} {start}~{end}: {len(df)} 根 K 线")
    if df.empty:
        print("无数据，跳过落库")
        return

    rows = [
        (code, r.trade_date.strftime("%Y-%m-%d"), float(r.open), float(r.high),
         float(r.low), float(r.close), int(r.volume), str(r.source))
        for r in df.itertuples(index=False)
    ]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            batch_size = 500  # 分批，避免单条 SQL 过长
            for i in range(0, len(rows), batch_size):
                batch = rows[i : i + batch_size]
                placeholders = ",".join(["(%s, %s, %s, %s, %s, %s, %s, %s)"] * len(batch))
                cur.execute(
                    UPSERT_SQL.replace("VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", f"VALUES {placeholders}"),
                    [v for row in batch for v in row],
                )
        conn.commit()

        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) n, MIN(trade_date) mn, MAX(trade_date) mx, "
                "SUM(CASE WHEN volume < 0 THEN 1 ELSE 0 END) bad FROM stock_daily_kline WHERE code=%s",
                (code,),
            )
            row = cur.fetchone()
            print(f"落库: {row['n']} 行 | 区间 {row['mn']} ~ {row['mx']} | 非法量 {row['bad']}")
    finally:
        conn.close()


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(__doc__)
        sys.exit(1)
    fetch_and_save(sys.argv[1], sys.argv[2], sys.argv[3])
