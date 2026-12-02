"""买卖提醒选择、前复权说明与事务内保存。"""
from __future__ import annotations

import re
from math import isfinite
from typing import Any

from app.core.auth import utcnow

TRADE_TYPES = {"warning": "warning_sell", "rebuy": "rebuy", "cycle_reset": "clear_sell"}


def trade_display_reason(reason: str, prices: dict[str, float]) -> str:
    """与策略详情共用：带日期的前期低点换成真实前复权价格。"""
    reason = re.sub(r"跌破前期低点（[\d.]+）", "跌破前期低点", reason)

    def replace(match: re.Match) -> str:
        day = match[2]
        price = prices.get(day)
        value = f"{price:.2f}" if price is not None and isfinite(price) and price > 0 else "—"
        return f"{value}-{day}"

    return re.sub(r"([\d.]+)-(\d{4}-\d{2}-\d{2})", replace, reason)


def save_latest_reminder(cursor: Any, code: str, records: list[dict[str, Any]]) -> None:
    """调用者已锁定股票行；只新增晚于已有提醒的最新一个交易点。"""
    signals = [event for event in records if event["record_type"] in TRADE_TYPES]
    if not signals:
        return
    latest = max(signals, key=lambda event: (event["trade_date"], event["record_type"] == "cycle_reset"))
    cursor.execute(
        "SELECT MAX(trade_date) AS latest_date FROM reminder_operation WHERE code = %s AND strategy_key = %s",
        (code, "extreme_value"),
    )
    latest_date = cursor.fetchone()["latest_date"]
    if latest_date is not None and latest["trade_date"] <= str(latest_date):
        return
    cursor.execute("SELECT trade_date, qfq_close AS close FROM stock_daily_kline WHERE code = %s AND qfq_close IS NOT NULL", (code,))
    prices = {str(row["trade_date"]): float(row["close"]) for row in cursor.fetchall()}
    price = prices.get(latest["trade_date"])
    if price is None or not isfinite(price) or price <= 0:
        raise ValueError(f"{code} 缺少 {latest['trade_date']} 的真实前复权价格，请补齐展示行情后重新计算")
    cursor.execute(
        "UPDATE reminder_operation SET status = %s WHERE code = %s AND status = %s",
        ("ignored", code, "pending"),
    )
    cursor.execute(
        """INSERT INTO reminder_operation
           (code, strategy_key, trade_date, reminder_type, price, reason, created_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (code, "extreme_value", latest["trade_date"], TRADE_TYPES[latest["record_type"]],
         price, trade_display_reason(latest["reason"], prices), utcnow()),
    )
