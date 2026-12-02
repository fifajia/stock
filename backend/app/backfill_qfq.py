"""全量刷新已有股票的前复权展示行情：python -m app.backfill_qfq。"""
from app.collector.service import collector
from app.db.connection import get_connection


def main():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT code FROM stock_daily_kline ORDER BY code")
            codes = [row["code"] for row in cur.fetchall()]
        conn.commit()
    finally:
        conn.close()
    failures = []
    for code in codes:
        try:
            print(code, collector.refresh_qfq(code, force=True), flush=True)
        except Exception as exc:
            failures.append(code)
            print(code, "FAILED", str(exc), flush=True)
    if failures:
        raise SystemExit("前复权刷新失败: " + ", ".join(failures))


if __name__ == "__main__":
    main()
